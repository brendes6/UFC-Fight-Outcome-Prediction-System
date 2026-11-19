"""Train and register a four-network pit-v3 candidate.

Backtest models use separate fitting, early-stop, and scored event blocks. The
release artifact is refit on newer history; the backtest describes the recipe,
not the refitted artifact's future accuracy.
"""

import json
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import torch
from sklearn.preprocessing import StandardScaler

import mlflow_registry as registry
from model_util import (
    clean_up_data, export_nn_to_onnx, load_data, scaler_to_metadata, train_model,
)
from feature_contract import FEATURE_VERSION, FINAL_FEATURES


SEEDS = (7, 42, 43, 44)


def prepare_frame(data):
    frame = clean_up_data(data)
    frame = frame[frame["categorical_outcome"].notna()].copy()
    frame["event_date"] = pd.to_datetime(frame["event_date"], format="mixed")
    frame = frame.sort_values(["event_date", "FightTag"], kind="mergesort")
    X = frame[FINAL_FEATURES].to_numpy(dtype=np.float64)
    if not np.isfinite(X).all():
        raise ValueError("pit-v3 contains nonfinite training features")
    y = frame["categorical_outcome"].astype(int).to_numpy()
    if not np.isin(y, np.arange(6)).all():
        raise ValueError("unsupported six-class outcome label")
    return frame.reset_index(drop=True), X, y


def event_split(frame, fit_fraction, stop_fraction):
    dates = np.sort(frame["event_date"].unique())
    if len(dates) < 20 or fit_fraction + stop_fraction >= 1:
        raise ValueError("invalid event split")
    fit_end = dates[int(len(dates) * fit_fraction)]
    stop_end = dates[int(len(dates) * (fit_fraction + stop_fraction))]
    event_date = frame["event_date"].to_numpy()
    fit = np.flatnonzero(event_date < fit_end)
    stop = np.flatnonzero((event_date >= fit_end) & (event_date < stop_end))
    scored = np.flatnonzero(event_date >= stop_end)
    if not all(len(part) for part in (fit, stop, scored)):
        raise ValueError("event split has an empty block")
    return fit, stop, scored


def release_split(frame, fit_fraction=0.90):
    dates = np.sort(frame["event_date"].unique())
    cutoff = dates[int(len(dates) * fit_fraction)]
    event_date = frame["event_date"].to_numpy()
    return np.flatnonzero(event_date < cutoff), np.flatnonzero(event_date >= cutoff)


def train_models(X, y, fit, stop):
    scaler = StandardScaler().fit(X[fit])
    X_fit, X_stop = scaler.transform(X[fit]), scaler.transform(X[stop])
    models = []
    for seed in SEEDS:
        print(f"Training NN seed {seed}", flush=True)
        nn, nn_loss = train_model(
            X_fit, y[fit], X_stop, y[stop], seed=seed, verbose=False,
        )
        models.append((seed, nn, nn_loss))
    return scaler, models


def average_probs(models, X_scaled):
    result = np.zeros((len(X_scaled), 6), dtype=np.float64)
    for _, nn, _ in models:
        nn.eval()
        device = next(nn.parameters()).device
        with torch.no_grad():
            logits = nn(torch.as_tensor(X_scaled, dtype=torch.float32, device=device))
            result += torch.softmax(logits, dim=1).cpu().numpy() / len(models)
    return result


def metrics(p, y):
    red = p[:, :3].sum(axis=1)
    return {
        "winner_accuracy": float(np.mean((red >= 0.5) == (y < 3))),
        "outcome_accuracy": float(np.mean(p.argmax(axis=1) == y)),
        "outcome_log_loss": float(-np.mean(np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1)))),
        "decision_pick_rate": float(np.mean(p.argmax(axis=1) % 3 == 2)),
        "mean_decision_probability": float(np.mean(p[:, 2] + p[:, 5])),
        "actual_decision_rate": float(np.mean(y % 3 == 2)),
    }


def write_bundle(output, version, scaler, models, source_date):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    specs = []
    for seed, nn, _ in models:
        name = f"nn_seed{seed}.onnx"
        export_nn_to_onnx(nn, str(output / name))
        specs.append({
            "file": name, "kind": "nn", "seed": seed,
            "weight": 1.0 / len(models),
        })
    scaler_meta = scaler_to_metadata(scaler)
    (output / "scaler_params.json").write_text(json.dumps(scaler_meta, indent=2) + "\n")
    manifest = {
        "version": version,
        "feature_version": FEATURE_VERSION,
        "saved_order": FINAL_FEATURES,
        "source_latest_event_date": str(source_date.date()),
        "models": specs,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest, scaler_meta


def onnx_bundle_probs(output, manifest, scaler_meta, raw):
    import onnxruntime as ort

    order = manifest["saved_order"]
    means = np.array([scaler_meta["means"][name] for name in order], dtype=np.float64)
    stds = np.array([scaler_meta["stds"][name] for name in order], dtype=np.float64)
    scaled = ((np.asarray(raw, dtype=np.float64) - means) / stds).astype(np.float32)
    result = np.zeros((len(scaled), 6), dtype=np.float32)
    for spec in manifest["models"]:
        session = ort.InferenceSession(str(Path(output) / spec["file"]), providers=["CPUExecutionProvider"])
        outputs = session.run(None, {session.get_inputs()[0].name: scaled})
        logits = np.asarray(outputs[0], dtype=np.float32)
        logits -= logits.max(axis=1, keepdims=True)
        p = np.exp(logits)
        p /= p.sum(axis=1, keepdims=True)
        result += float(spec["weight"]) * p
    return result


def main():
    registry.configure_tracking("ufc-predictor")
    frame, X, y = prepare_frame(load_data())
    fit, stop, scored = event_split(frame, 0.70, 0.15)
    with mlflow.start_run(run_name=f"pit-v3-{frame.event_date.max().date()}") as run:
        mlflow.log_params({
            "feature_version": FEATURE_VERSION,
            "feature_count": len(FINAL_FEATURES),
            "seeds": ",".join(map(str, SEEDS)),
            "ensemble": "equal_weight_four_nn",
            "augmentation": "none",
            "fit_rows": len(fit), "stop_rows": len(stop), "scored_rows": len(scored),
            "scored_from": str(frame.iloc[scored].event_date.min().date()),
        })
        evaluation_scaler, evaluation_models = train_models(X, y, fit, stop)
        p = average_probs(evaluation_models, evaluation_scaler.transform(X[scored]).astype(np.float32))
        eligible = ((frame.iloc[scored]["RedExperience"] > 0)
                    & (frame.iloc[scored]["BlueExperience"] > 0)).to_numpy()
        for population, mask in (("all", np.ones(len(scored), dtype=bool)),
                                 ("eligible", eligible)):
            values = metrics(p[mask], y[scored][mask])
            mlflow.log_metrics({f"backtest_{population}_{key}": value
                                for key, value in values.items()})
            print(f"Backtest {population}: {values}", flush=True)

        # Refit on newer history. The backtest above is not a direct score of
        # these release artifacts.
        final_fit, final_stop = release_split(frame)
        release_scaler, release_models = train_models(X, y, final_fit, final_stop)
        output = Path("bundles") / run.info.run_id
        manifest, scaler_meta = write_bundle(
            output, run.info.run_id, release_scaler, release_models,
            frame.event_date.max(),
        )
        sample = X[-min(64, len(X)):]
        native = average_probs(release_models, release_scaler.transform(sample).astype(np.float32))
        onnx = onnx_bundle_probs(output, manifest, scaler_meta, sample)
        export_diff = float(np.max(np.abs(native - onnx)))
        mlflow.log_metric("onnx_native_max_abs_diff", export_diff)
        if export_diff > 1e-3:
            raise RuntimeError(f"ONNX conversion changed probabilities by {export_diff:.6f}")

        eligible_metrics = metrics(p[eligible], y[scored][eligible])
        accuracy = {
            "winner": eligible_metrics["winner_accuracy"],
            "outcome": eligible_metrics["outcome_accuracy"],
        }
        version = registry.log_and_register(
            run.info.run_id, output, manifest, accuracy,
            input_example=pd.DataFrame(sample[:2], columns=FINAL_FEATURES),
        )
        loaded = mlflow.pyfunc.load_model(f"runs:/{run.info.run_id}/{registry.ARTIFACT_PATH}")
        registry_diff = float(np.max(np.abs(
            np.asarray(loaded.predict(pd.DataFrame(sample, columns=FINAL_FEATURES))) - onnx
        )))
        mlflow.log_metric("registry_onnx_max_abs_diff", registry_diff)
        if registry_diff > 1e-5:
            raise RuntimeError(f"registered bundle parity failed: {registry_diff:.6f}")

        mlflow.set_tag("registered_version", version.version)
        print(f"Registered candidate {version.version}; files in {output}")
        print(f"Candidate {run.info.run_id} parity max |delta|: {registry_diff:.2e}")


if __name__ == "__main__":
    main()

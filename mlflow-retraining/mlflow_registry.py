"""
MLFlow model registry integration for the retraining pipeline.

This module registers MLflow candidates and uploads the selected serving files
to GCS when requested. Registration alone does not change serving.
"""

import json
import os
import re
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient
from feature_contract import FEATURE_VERSION, FINAL_FEATURES

REGISTERED_MODEL = os.environ.get("MLFLOW_REGISTERED_MODEL", "ufc-fight-predictor")
ARTIFACT_PATH = "ensemble"
MODEL_CODE_PATH = os.path.join(os.path.dirname(__file__), "ensemble_model.py")

SERVING_BUCKET = os.environ.get("SERVING_BUCKET", "ufc-proj-models")
SERVING_PREFIX = os.environ.get("SERVING_PREFIX", "production/nn4")


# Tracking setup
def configure_tracking(experiment_name: str):
    """Point MLflow at the persistent store and ensure the experiment exists.

    Reads MLFLOW_TRACKING_URI (Postgres in prod; falls back to a local
    SQLite file for offline dev) and MLFLOW_ARTIFACT_ROOT (a gs:// path
    in prod). The artifact root is bound to the experiment on first creation.
    """
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db")
    artifact_root = os.environ.get("MLFLOW_ARTIFACT_ROOT")
    mlflow.set_tracking_uri(tracking_uri)

    exp = mlflow.get_experiment_by_name(experiment_name)
    if exp is None:
        mlflow.create_experiment(experiment_name, artifact_location=artifact_root)
    mlflow.set_experiment(experiment_name)
    return tracking_uri


# Registration and optional publication
def log_and_register(run_id, bundle_dir, manifest, accuracy, input_example=None):
    """Log the ensemble as a pyfunc model and register a new model version.

    Returns the created ModelVersion. Recipe backtest scores are tagged
    separately from the performance of the later refitted serving artifact.
    """
    bundle_dir = Path(bundle_dir)
    artifacts = {
        "manifest": str(bundle_dir / "manifest.json"),
        "scaler": str(bundle_dir / "scaler_params.json"),
    }
    for index, spec in enumerate(manifest["models"]):
        artifacts[f"model_{index}"] = str(bundle_dir / spec["file"])
    mlflow.pyfunc.log_model(
        artifact_path=ARTIFACT_PATH,
        python_model=MODEL_CODE_PATH,
        artifacts=artifacts,
        input_example=input_example,
        pip_requirements=["onnxruntime==1.27.0", "numpy"],
    )

    model_uri = f"runs:/{run_id}/{ARTIFACT_PATH}"
    version = mlflow.register_model(model_uri, REGISTERED_MODEL)

    client = MlflowClient()
    client.set_model_version_tag(REGISTERED_MODEL, version.version,
                                 "recipe_backtest_winner_accuracy", f"{accuracy['winner']:.6f}")
    client.set_model_version_tag(REGISTERED_MODEL, version.version,
                                 "recipe_backtest_outcome_accuracy", f"{accuracy['outcome']:.6f}")
    client.set_model_version_tag(REGISTERED_MODEL, version.version,
                                 "feature_version", FEATURE_VERSION)
    client.set_model_version_tag(REGISTERED_MODEL, version.version,
                                 "bundle_version", manifest["version"])
    return version


def publish_models(bundle_dir, manifest):
    """Publish a complete candidate under a unique run-specific prefix."""
    from google.cloud import storage

    bundle_dir = Path(bundle_dir)
    version = manifest.get("version", "")
    if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", version):
        raise ValueError("invalid bundle version")
    expected = [f"nn_seed{seed}.onnx" for seed in (7, 42, 43, 44)]
    models = manifest.get("models", [])
    if (manifest.get("feature_version") != FEATURE_VERSION
            or manifest.get("saved_order") != FINAL_FEATURES
            or [model.get("file") for model in models] != expected
            or any(model.get("kind") != "nn" or model.get("weight") != 0.25 for model in models)):
        raise ValueError("invalid four-network serving contract")
    for name in expected + ["scaler_params.json"]:
        if not (bundle_dir / name).is_file():
            raise ValueError(f"missing bundle file: {name}")
    with (bundle_dir / "scaler_params.json").open() as f:
        scaler = json.load(f)
    if (scaler.get("feature_version") != FEATURE_VERSION
            or scaler.get("saved_order") != FINAL_FEATURES):
        raise ValueError("bundle/scaler feature contracts differ")
    prefix = f"{SERVING_PREFIX.rstrip('/')}/{version}"
    bucket = storage.Client().bucket(SERVING_BUCKET)
    for spec in manifest["models"]:
        bucket.blob(f"{prefix}/{spec['file']}").upload_from_filename(
            str(bundle_dir / spec["file"]), if_generation_match=0,
        )
    bucket.blob(f"{prefix}/scaler_params.json").upload_from_filename(
        str(bundle_dir / "scaler_params.json"), if_generation_match=0,
    )
    bucket.blob(f"{prefix}/version.json").upload_from_string(
        json.dumps({"version": manifest["version"],
                    "feature_version": manifest["feature_version"]}),
        content_type="application/json", if_generation_match=0,
    )
    return prefix

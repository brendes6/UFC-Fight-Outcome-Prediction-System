"""Check the actual four-network export and isolated publication contract."""

import json

import numpy as np
import pandas as pd
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("onnxruntime")
pytest.importorskip("onnx")
pytest.importorskip("mlflow")
pytest.importorskip("sqlalchemy")

from sklearn.preprocessing import StandardScaler

import main
import mlflow_registry
from model_util import NN, seed_everything
from feature_contract import FINAL_FEATURES


def test_four_network_onnx_bundle_and_publication(tmp_path, monkeypatch):
    raw = np.random.default_rng(1).normal(size=(12, len(FINAL_FEATURES)))
    scaler = StandardScaler().fit(raw)
    models = []
    for seed in main.SEEDS:
        seed_everything(seed)
        model = NN(len(FINAL_FEATURES), 6)
        model.eval()
        models.append((seed, model, 0.0))
    bundle = tmp_path / "bundle"
    manifest, scaler_meta = main.write_bundle(bundle, "candidate123", scaler, models, pd.Timestamp("2026-01-01"))
    assert [item["file"] for item in manifest["models"]] == [
        "nn_seed7.onnx", "nn_seed42.onnx", "nn_seed43.onnx", "nn_seed44.onnx"
    ]
    native = main.average_probs(models, scaler.transform(raw).astype(np.float32))
    exported = main.onnx_bundle_probs(bundle, manifest, scaler_meta, raw)
    np.testing.assert_allclose(exported, native, atol=1e-5)

    uploaded = []

    class Blob:
        def __init__(self, path):
            self.path = path

        def upload_from_filename(self, filename, **kwargs):
            uploaded.append((self.path, kwargs))

        def upload_from_string(self, content, **kwargs):
            assert json.loads(content)["version"] == "candidate123"
            uploaded.append((self.path, kwargs))

    class Bucket:
        def blob(self, path):
            return Blob(path)

    class Client:
        def bucket(self, name):
            return Bucket()

    import google.cloud.storage

    monkeypatch.setattr(google.cloud.storage, "Client", Client)
    monkeypatch.setattr(mlflow_registry, "SERVING_PREFIX", "production/nn4")
    assert mlflow_registry.publish_models(bundle, manifest) == "production/nn4/candidate123"
    assert len(uploaded) == 6
    assert uploaded[-1][0] == "production/nn4/candidate123/version.json"
    assert all(options["if_generation_match"] == 0 for _, options in uploaded)

    bad = dict(manifest, models=manifest["models"][:-1])
    with pytest.raises(ValueError, match="serving contract"):
        mlflow_registry.publish_models(bundle, bad)
    assert len(uploaded) == 6

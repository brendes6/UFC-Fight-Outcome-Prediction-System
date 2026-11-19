"""
ensemble_model.py: Modular tool allowing MLflow to register 'models from code'

This module is used to define the UFCEnsemble model for MLflow. The model loads
the pre-trained ONNX models and the StandardScaler metadata. It provides
methods for loading the model context and making predictions, making the artifact
independently loadable and usable by MLFlow.
"""

import json

import numpy as np

import mlflow


def _softmax(logits: np.ndarray) -> np.ndarray:
    z = logits - logits.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


class UFCEnsemble(mlflow.pyfunc.PythonModel):
    """Loadable versioned neural-network ensemble with one fitted scaler.

    Input: raw (unscaled) feature rows in saved_order (DataFrame or ndarray).
    Output: [N, 6] averaged class probabilities, matching the Go backend.
    """

    def load_context(self, context):
        import onnxruntime as ort

        providers = ["CPUExecutionProvider"]
        with open(context.artifacts["manifest"]) as f:
            manifest = json.load(f)
        self._models = []
        for index, spec in enumerate(manifest["models"]):
            session = ort.InferenceSession(
                context.artifacts[f"model_{index}"], providers=providers,
            )
            if spec["kind"] != "nn":
                raise ValueError("unsupported model kind in NN bundle")
            self._models.append((session, float(spec["weight"])))
        with open(context.artifacts["scaler"]) as f:
            meta = json.load(f)
        order = meta["saved_order"]
        if manifest["saved_order"] != order or manifest["feature_version"] != meta["feature_version"]:
            raise ValueError("manifest and scaler feature contracts differ")
        self._order = order
        self._mean = np.array([meta["means"][name] for name in order], dtype=np.float64)
        self._std = np.array([meta["stds"][name] for name in order], dtype=np.float64)

    def _to_array(self, model_input) -> np.ndarray:
        if hasattr(model_input, "loc") and hasattr(model_input, "columns"):
            model_input = model_input.loc[:, self._order].to_numpy()
        elif hasattr(model_input, "to_numpy"):
            model_input = model_input.to_numpy()
        array = np.asarray(model_input, dtype=np.float64)
        if array.ndim != 2 or array.shape[1] != len(self._order):
            raise ValueError("model input does not match the feature contract")
        return array

    def predict(self, context, model_input):
        raw = self._to_array(model_input)
        scaled = ((raw - self._mean) / self._std).astype(np.float32)
        probabilities = np.zeros((len(raw), 6), dtype=np.float32)
        for session, weight in self._models:
            outputs = session.run(None, {session.get_inputs()[0].name: scaled})
            probabilities += weight * _softmax(np.asarray(outputs[0]))
        return probabilities


mlflow.models.set_model(UFCEnsemble())

"""Publish an already trained pit-v3 model directory to GCS."""

import argparse
import json
from pathlib import Path

from mlflow_registry import publish_models


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle_dir", type=Path, help="bundles/<run_id>")
    args = parser.parse_args()
    manifest = json.loads((args.bundle_dir / "manifest.json").read_text())
    print(publish_models(args.bundle_dir, manifest))

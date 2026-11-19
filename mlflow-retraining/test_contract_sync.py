"""Keep all serving and training feature orders identical."""

import ast
import re
from pathlib import Path

from feature_contract import FEATURE_VERSION, FINAL_FEATURES


ROOT = Path(__file__).resolve().parent.parent


def test_python_and_go_v3_contracts_match():
    scraper = ast.parse((ROOT / "fight-scraper/pit_features.py").read_text())
    assignments = {
        target.id: ast.literal_eval(node.value)
        for node in scraper.body if isinstance(node, ast.Assign)
        for target in node.targets if isinstance(target, ast.Name)
        and target.id in {"FEATURE_VERSION", "FINAL_FEATURES"}
    }
    assert FEATURE_VERSION == assignments["FEATURE_VERSION"] == "pit-v3"
    assert FINAL_FEATURES == assignments["FINAL_FEATURES"]

    go = (ROOT / "backend/main.go").read_text()
    block = go.split("var finalFeatures = []string{", 1)[1].split("\n}", 1)[0]
    assert re.findall(r'"([^"]+)"', block) == FINAL_FEATURES

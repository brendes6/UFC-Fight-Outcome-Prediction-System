import pandas as pd
import pytest

from feature_contract import FEATURE_VERSION, FINAL_FEATURES, validate_features


def test_requires_precomputed_features_and_supported_version():
    valid = pd.DataFrame([{**dict.fromkeys(FINAL_FEATURES, 0.0),
                           "feature_version": FEATURE_VERSION}])
    pd.testing.assert_frame_equal(validate_features(valid), valid)

    with pytest.raises(ValueError, match="missing columns.*RedWinPct"):
        validate_features(valid.drop(columns="RedWinPct"))
    with pytest.raises(ValueError, match="missing feature_version"):
        validate_features(valid.drop(columns="feature_version"))
    with pytest.raises(ValueError, match="null feature_version"):
        validate_features(valid.assign(feature_version=None))
    with pytest.raises(ValueError, match="unsupported feature versions"):
        validate_features(valid.assign(feature_version="pit-v2"))

    # Raw fights must not be silently rebuilt when the feature table is missing.
    with pytest.raises(ValueError, match="missing columns"):
        validate_features(pd.DataFrame([{"Date": "2024-01-01", "Winner": "Red"}]))

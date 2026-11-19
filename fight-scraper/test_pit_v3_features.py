import pandas as pd

from pit_features import (
    FEATURE_VERSION, FINAL_FEATURES, build_current_fighter_states,
    build_point_in_time_features,
)


def test_finish_history_is_pre_event_and_reaches_current_fighter_state():
    master = pd.DataFrame([
        {
            "FightTag": "first", "Date": "2024-01-01", "Location": "Arena",
            "RedFighter": "Alpha", "BlueFighter": "Bravo", "Winner": "Red",
            "Finish": "KO/TKO", "MatchFightTime": 300,
            "RedMatchKD": 1, "BlueMatchKD": 2,
            "RedMatchControlTime": 120, "BlueMatchControlTime": 60,
        },
        {
            "FightTag": "same_card", "Date": "2024-01-01", "Location": "Arena",
            "RedFighter": "Charlie", "BlueFighter": "Delta", "Winner": "Blue",
            "Finish": "U-DEC", "MatchFightTime": 900,
            "RedMatchKD": None, "BlueMatchKD": None,
            "RedMatchControlTime": None, "BlueMatchControlTime": None,
        },
        {
            "FightTag": "later", "Date": "2024-02-01", "Location": "Arena",
            "RedFighter": "Alpha", "BlueFighter": "Charlie", "Winner": "Blue",
            "Finish": "SUB", "MatchFightTime": 300,
            "RedMatchKD": 0, "BlueMatchKD": 0,
            "RedMatchControlTime": 0, "BlueMatchControlTime": 90,
        },
        {
            "FightTag": "pending", "Date": "2024-03-01", "Location": "Arena",
            "RedFighter": "Echo", "BlueFighter": "Alpha", "Winner": None,
            "Finish": None, "MatchFightTime": None,
            "RedMatchKD": None, "BlueMatchKD": None,
            "RedMatchControlTime": None, "BlueMatchControlTime": None,
        },
    ])
    features = build_point_in_time_features(master).set_index("FightTag")
    assert FEATURE_VERSION == "pit-v3"
    assert len(FINAL_FEATURES) == 143
    assert features.loc["first", "RedKDLandedPer15"] == 0
    assert features.loc["same_card", "RedKDHistoryFights"] == 0
    assert features.loc["later", "RedKDLandedPer15"] == 3
    assert features.loc["later", "RedKDAbsorbedPer15"] == 6
    assert features.loc["later", "RedControlForShare"] == 0.4
    assert features.loc["later", "RedKDHistoryFights"] == 1
    assert features.loc["later", "BlueKDHistoryFights"] == 0
    assert features.loc["pending", "RedExperience"] == 0
    assert features.loc["pending", "BlueExperience"] == 2

    current = build_current_fighter_states(master).set_index("Fighter")
    assert current.loc["Alpha", "FeatureVersion"] == "pit-v3"
    assert current.loc["Alpha", "KDHistoryFights"] == 2
    assert current.loc["Alpha", "KDLandedPer15"] == 1.5
    assert current.loc["Alpha", "ControlHistoryFights"] == 2
    assert current.loc["Charlie", "KDHistoryFights"] == 1
    assert "Echo" not in current.index
    assert current.loc["Alpha", "StateAsOfDate"].isoformat() == "2024-02-01"

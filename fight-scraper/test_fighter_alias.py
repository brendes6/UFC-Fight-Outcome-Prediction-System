import pandas as pd
import pit_features as feature_module


def test_waldo_name_variants_share_prior_history_and_one_current_state():
    master = pd.DataFrame([
        {"FightTag": "one", "Date": "2022-01-01", "Location": "Arena",
         "RedFighter": "Waldo Cortes-Acosta", "BlueFighter": "First",
         "Winner": "Red", "Finish": "U-DEC", "MatchFightTime": 900},
        {"FightTag": "two", "Date": "2023-01-01", "Location": "Arena",
         "RedFighter": "Second", "BlueFighter": "Waldo Cortes Acosta",
         "Winner": "Blue", "Finish": "U-DEC", "MatchFightTime": 900},
        {"FightTag": "three", "Date": "2024-01-01", "Location": "Arena",
         "RedFighter": "Waldo Cortes-Acosta", "BlueFighter": "Third",
         "Winner": "Red", "Finish": "U-DEC", "MatchFightTime": 900},
    ])
    snapshots = feature_module.build_point_in_time_features(master).set_index("FightTag")
    assert snapshots.loc["one", "RedExperience"] == 0
    assert snapshots.loc["two", "BlueExperience"] == 1
    assert snapshots.loc["three", "RedExperience"] == 2
    fighters = feature_module.build_current_fighter_states(master)
    waldo = fighters[fighters["fighter_tag"] == "waldo_cortes_acosta"]
    assert len(waldo) == 1
    assert waldo.iloc[0]["Experience"] == 3
    assert master.loc[0, "RedFighter"] == "Waldo Cortes-Acosta"

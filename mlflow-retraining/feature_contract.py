"""Feature version and ordered inputs expected by the trainer."""

FEATURE_VERSION = "pit-v3"

FINAL_FEATURES = [
    "RedWinPct", "BlueWinPct", "WinPctDif", "RedKoPct", "BlueKoPct", "KoPctDif",
    "RedSubPct", "BlueSubPct", "SubPctDif", "RedDecPct", "BlueDecPct", "DecPctDif",
    "RedLossesByKO", "BlueLossesByKO", "LossesByKODif", "RedLossesBySub",
    "BlueLossesBySub", "LossesBySubDif", "RedLossesByDec", "BlueLossesByDec",
    "LossesByDecDif", "RedWeightLbs", "HeightDif", "ReachDif", "AgeDif", "RedAge",
    "BlueAge", "SigStrDif", "StrPctDif", "TDDif", "SubAttDif", "RedAvgSigStrLanded",
    "BlueAvgSigStrLanded", "RedAvgTDLanded", "BlueAvgTDLanded", "RedAvgSigStrPct",
    "BlueAvgSigStrPct", "RedAvgSubAtt", "BlueAvgSubAtt", "SigStrAbsorbedDif",
    "RedSigStrAbsorbed", "BlueSigStrAbsorbed", "AvgRoundsDif", "RedAvgRounds",
    "BlueAvgRounds", "EloDif", "OpponentEloDif", "RedElo", "BlueElo", "WinStreakDif",
    "RedCurrentWinStreak", "BlueCurrentWinStreak", "RedFinishL5", "BlueFinishL5",
    "FinishL5Dif", "FinishPctDif",
    "BlueWeightLbs", "WeightLbsDif", "RedDaysSinceLastFight", "BlueDaysSinceLastFight",
    "DaysSinceLastFightDif", "RedExperience", "BlueExperience", "ExperienceDif",
    "RedTDAccuracy", "BlueTDAccuracy", "TDAccuracyDif", "RedTDDefense", "BlueTDDefense",
    "TDDefenseDif", "RedSigStrDefense", "BlueSigStrDefense", "SigStrDefenseDif",
    "RedAvgTDAttempted", "BlueAvgTDAttempted", "TDAttemptedDif", "RedRecentWinPct",
    "BlueRecentWinPct", "RecentWinPctDif", "RedRecentSigStrLanded", "BlueRecentSigStrLanded",
    "RecentSigStrDif", "RedRecentSigStrPct", "BlueRecentSigStrPct", "RecentSigStrPctDif",
    "RedRecentTDLanded", "BlueRecentTDLanded", "RecentTDLandedDif", "RedRecentTDDefense",
    "BlueRecentTDDefense", "RecentTDDefenseDif", "RedRecentSubAtt", "BlueRecentSubAtt",
    "RecentSubAttDif", "RedRecentFinishPct", "BlueRecentFinishPct", "RecentFinishPctDif",
    "RedRecentFightTime", "BlueRecentFightTime", "RecentFightTimeDif", "IsTitleBout",
    "NumberOfRounds", "IsFiveRoundBout", "IsMaleBout", "IsFlyweight", "IsBantamweight",
    "IsFeatherweight", "IsLightweight", "IsWelterweight", "IsMiddleweight",
    "IsLightHeavyweight", "IsHeavyweight", "IsStrawweight", "IsCatchweight", "IsOpenweight",
    "RedOrthodox", "BlueOrthodox", "RedSouthpaw", "BlueSouthpaw", "RedSwitch", "BlueSwitch",
    "SameStance", "OppositeStance",
    "RedKDLandedPer15", "BlueKDLandedPer15",
    "RedKDAbsorbedPer15", "BlueKDAbsorbedPer15",
    "RedRecentKDLandedPer15", "BlueRecentKDLandedPer15",
    "RedRecentKDAbsorbedPer15", "BlueRecentKDAbsorbedPer15",
    "RedKDHistoryFights", "BlueKDHistoryFights",
    "RedControlForShare", "BlueControlForShare",
    "RedControlAgainstShare", "BlueControlAgainstShare",
    "RedRecentControlForShare", "BlueRecentControlForShare",
    "RedRecentControlAgainstShare", "BlueRecentControlAgainstShare",
    "RedControlHistoryFights", "BlueControlHistoryFights",
]


def validate_features(frame):
    """Require the precomputed, versioned features used by training."""
    missing = [name for name in FINAL_FEATURES if name not in frame.columns]
    if missing:
        raise ValueError(f"precomputed training features are missing columns: {missing}")
    if "feature_version" not in frame.columns:
        raise ValueError("precomputed training features are missing feature_version")
    if frame["feature_version"].isna().any():
        raise ValueError("precomputed training features contain null feature_version")
    versions = set(frame["feature_version"].unique())
    if versions != {FEATURE_VERSION}:
        raise ValueError(
            "training data contains unsupported feature versions: "
            f"{sorted(versions)}; expected {FEATURE_VERSION}"
        )
    return frame.copy()

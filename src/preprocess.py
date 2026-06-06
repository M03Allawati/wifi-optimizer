"""
preprocess.py
Adds memory features (rolling averages) and creates the
prediction target (bandwidth 15 minutes into the future).
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import FEATURES, PROCESSED_DATA_PATH, RAW_DATA_PATH, TARGET


def preprocess(save: bool = True) -> pd.DataFrame:
    df = pd.read_csv(RAW_DATA_PATH, parse_dates=["timestamp"])
    df.sort_values("timestamp", inplace=True)

    # ── Rolling averages (window = 6 rows = 30 minutes) ──
    df["rolling_download_avg"] = (
        df["download_mbps"].rolling(window=6, min_periods=1).mean().round(2)
    )
    df["rolling_devices_avg"] = (
        df["connected_devices"].rolling(window=6, min_periods=1).mean().round(2)
    )

    # ── Target: bandwidth 15 min ahead (3 rows × 5 min) ──
    df[TARGET] = df["download_mbps"].shift(-3)

    # ── Drop rows where target is NaN (last 3 rows) ───────
    df.dropna(subset=[TARGET], inplace=True)
    df.reset_index(drop=True, inplace=True)

    if save:
        os.makedirs(os.path.dirname(PROCESSED_DATA_PATH), exist_ok=True)
        df.to_csv(PROCESSED_DATA_PATH, index=False)
        print(f"[Preprocess] Saved {len(df)} rows → {PROCESSED_DATA_PATH}")

    return df


if __name__ == "__main__":
    preprocess()
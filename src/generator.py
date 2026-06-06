import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import NUM_DEVICES_MAX, NUM_ROWS, RAW_DATA_PATH, ROUTER_CAPACITY

np.random.seed(42)

def _usage_factor(hour, is_weekend):
    if is_weekend:
        peaks = {10:0.5, 12:0.7, 15:0.8, 18:0.9, 21:1.0, 23:0.6}
    else:
        peaks = {7:0.5, 9:0.8, 12:0.6, 17:0.5, 19:0.9, 21:1.0, 23:0.4}
    hours = sorted(peaks)
    if hour <= hours[0]:  return peaks[hours[0]]
    if hour >= hours[-1]: return peaks[hours[-1]]
    for i in range(len(hours)-1):
        if hours[i] <= hour < hours[i+1]:
            h0,h1 = hours[i],hours[i+1]
            t = (hour-h0)/(h1-h0)
            return peaks[h0] + t*(peaks[h1]-peaks[h0])
    return 0.5

def generate(save=True):
    os.makedirs(os.path.dirname(RAW_DATA_PATH), exist_ok=True)
    start = pd.Timestamp("2024-01-01 00:00:00")
    timestamps = [start + pd.Timedelta(minutes=5*i) for i in range(NUM_ROWS)]
    rows = []
    for ts in timestamps:
        hour       = ts.hour
        dow        = ts.dayofweek
        is_weekend = int(dow >= 5)
        factor  = _usage_factor(hour, bool(is_weekend))
        devices = int(np.clip(
            np.random.poisson(factor * NUM_DEVICES_MAX * 0.6) + 1,
            1, NUM_DEVICES_MAX))
        base_dl = factor * ROUTER_CAPACITY * 0.85 * (devices / NUM_DEVICES_MAX)
        noise   = np.random.normal(0, 3)
        spike   = np.random.choice([0, 15, 30], p=[0.90, 0.07, 0.03])
        dl_mbps = float(np.clip(base_dl + noise + spike, 0.5, ROUTER_CAPACITY))
        ul_mbps = float(np.clip(dl_mbps * np.random.uniform(0.1, 0.3), 0.1, 30))
        rssi    = int(np.clip(np.random.normal(-55 - devices*0.4, 5), -95, -30))
        rows.append({
            "timestamp":         ts,
            "download_mbps":     round(dl_mbps, 2),
            "upload_mbps":       round(ul_mbps, 2),
            "connected_devices": devices,
            "rssi":              rssi,
            "hour":              hour,
            "day_of_week":       dow,
            "is_weekend":        is_weekend,
        })
    df = pd.DataFrame(rows)
    if save:
        df.to_csv(RAW_DATA_PATH, index=False)
        print(f"[Generator] Saved {len(df)} rows → {RAW_DATA_PATH}")
    return df

if __name__ == "__main__":
    generate()
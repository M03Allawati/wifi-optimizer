import os as _os
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from xgboost import XGBRegressor

sys.path.insert(0, _os.path.join(_os.path.dirname(__file__), ".."))
from config import (BEST_MODEL_PATH, FEATURES, LINEAR_MODEL_PATH, MODELS_DIR,
                    PROCESSED_DATA_PATH, RF_MODEL_PATH, TARGET, XGB_MODEL_PATH)


def _metrics(y_true, y_pred):
    mae  = round(float(mean_absolute_error(y_true, y_pred)), 4)
    rmse = round(float(np.sqrt(mean_squared_error(y_true, y_pred))), 4)
    r2   = round(float(r2_score(y_true, y_pred)), 4)
    return {"mae": mae, "rmse": rmse, "r2": r2}

def train(save_to_db=False):
    _os.makedirs(MODELS_DIR, exist_ok=True)

    df = pd.read_csv(PROCESSED_DATA_PATH)
    X  = df[FEATURES]
    y  = df[TARGET]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    models = {
        "LinearRegression": (LinearRegression(), LINEAR_MODEL_PATH),
        "RandomForest":     (RandomForestRegressor(n_estimators=150, max_depth=12,
                              random_state=42, n_jobs=-1), RF_MODEL_PATH),
        "XGBoost":          (XGBRegressor(n_estimators=200, learning_rate=0.08,
                              max_depth=6, random_state=42,
                              verbosity=0, n_jobs=-1), XGB_MODEL_PATH),
    }

    results  = {}
    best_name = None
    best_mae  = float("inf")
    best_clf  = None

    for name, (clf, path) in models.items():
        clf.fit(X_train, y_train)
        preds = clf.predict(X_test)
        m     = _metrics(y_test, preds)
        results[name] = m
        joblib.dump(clf, path)
        print(f"[Model] {name:20s}  MAE={m['mae']:.3f}  "
              f"RMSE={m['rmse']:.3f}  R²={m['r2']:.4f}")

        if m["mae"] < best_mae:
            best_mae  = m["mae"]
            best_name = name
            best_clf  = clf

    joblib.dump(best_clf, BEST_MODEL_PATH)
    results["best"] = best_name
    print(f"\n[Model] Best model → {best_name}  (MAE={best_mae:.3f})")

    if save_to_db:
        try:
            sys.path.insert(0, _os.path.join(_os.path.dirname(__file__), ".."))
            from database import save_model_metrics
            for name, m in results.items():
                if name == "best":
                    continue
                save_model_metrics(name, m["mae"], m["rmse"], m["r2"],
                                   is_best=(name == best_name))
        except Exception as e:
            print(f"[Model] DB save skipped: {e}")

    return results

if __name__ == "__main__":
    train(save_to_db=False)
import os

from dotenv import load_dotenv

load_dotenv()

# ─── Paths ────────────────────────────────────────────────
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
DATA_DIR   = os.path.join(BASE_DIR, "data")
MODELS_DIR = os.path.join(BASE_DIR, "models")

RAW_DATA_PATH       = os.path.join(DATA_DIR, "router_logs.csv")
PROCESSED_DATA_PATH = os.path.join(DATA_DIR, "processed_logs.csv")

LINEAR_MODEL_PATH = os.path.join(MODELS_DIR, "linear_model.pkl")
RF_MODEL_PATH     = os.path.join(MODELS_DIR, "rf_model.pkl")
XGB_MODEL_PATH    = os.path.join(MODELS_DIR, "xgb_model.pkl")
BEST_MODEL_PATH   = os.path.join(MODELS_DIR, "best_model.pkl")

# ─── Database ─────────────────────────────────────────────
DB_HOST     = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", 3311))
DB_USER     = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "root")
DB_NAME     = os.getenv("DB_NAME", "wifi_db")

# ─── Flask ────────────────────────────────────────────────
FLASK_HOST  = os.getenv("FLASK_HOST", "0.0.0.0")
FLASK_PORT  = int(os.getenv("FLASK_PORT", 5000))
FLASK_DEBUG = os.getenv("FLASK_DEBUG", "true").lower() == "true"
SECRET_KEY  = os.getenv("SECRET_KEY", "wifi-optimizer-secret-2025")

# ─── Data Generation ──────────────────────────────────────
NUM_ROWS        = 5000
ROUTER_CAPACITY = 100.0
NUM_DEVICES_MAX = 30

# ─── ML Features ──────────────────────────────────────────
FEATURES = [
    "connected_devices", "hour", "day_of_week",
    "is_weekend", "rssi", "rolling_download_avg", "rolling_devices_avg",
]
TARGET = "target_download"

# ─── Thresholds ───────────────────────────────────────────
CONGESTION_HIGH   = 80.0
CONGESTION_MEDIUM = 60.0
RSSI_WEAK         = -70
RSSI_CRITICAL     = -85

# ── Email Settings ─────────────────────────────
EMAIL_SENDER   = os.getenv("EMAIL_SENDER", "")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "")
EMAIL_HOST     = "smtp.gmail.com"
EMAIL_PORT     = 587
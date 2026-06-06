import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from generator import generate
from model import train
from preprocess import preprocess

if __name__ == "__main__":
    print("=" * 55)
    print("  STEP 1/3 — Generating data")
    print("=" * 55)
    generate()

    print("\n" + "=" * 55)
    print("  STEP 2/3 — Preprocessing & feature engineering")
    print("=" * 55)
    preprocess()

    print("\n" + "=" * 55)
    print("  STEP 3/3 — Training 3 ML models")
    print("=" * 55)
    results = train(save_to_db=False)

    print("\n" + "=" * 55)
    print("  DONE! Summary:")
    print("=" * 55)
    for name, m in results.items():
        if name == "best":
            print(f"  Best model selected: {m}")
        else:
            print(f"  {name:22s} MAE={m['mae']:.3f}  R²={m['r2']:.4f}")
    print("  Models saved in ./models/")
    print("  Run:  python app.py   to start the server")
"""Check probability calibration with out-of-fold predictions.

Runs repeated stratified CV and saves calibration data by user group.
Does not modify the trained model.

Run from the inner project directory:
    python ml/src/check_calibration.py
"""

from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.calibration import calibration_curve
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import RepeatedStratifiedKFold


DATA_PATH = Path("ml/datasets/depression_risk_selected_features.csv")
MODEL_PATH = Path("ml/models/hridya_screening_model.joblib")
OUTPUT_PATH = Path("ml/reports/calibration_analysis.json")

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"
N_SPLITS = 5
N_REPEATS = 5
RANDOM_STATE = 42
N_BINS = 8


def calibration_rows(y_true, probabilities, n_bins=N_BINS):
    """Return observed and predicted positive rates for quantile bins."""
    fraction_positive, mean_predicted = calibration_curve(
        y_true,
        probabilities,
        n_bins=n_bins,
        strategy="quantile",
    )

    rows = []
    for index, (predicted, observed) in enumerate(
        zip(mean_predicted, fraction_positive), start=1
    ):
        rows.append({
            "bin": index,
            "mean_predicted_probability": float(predicted),
            "observed_positive_fraction": float(observed),
        })

    return rows


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

    df = pd.read_csv(DATA_PATH, low_memory=False)
    X = df.drop(columns=[TARGET]).copy()
    y = pd.to_numeric(df[TARGET], errors="raise").astype(int)

    if GROUP not in X.columns:
        raise ValueError(f"Missing group column: {GROUP}")

    model = joblib.load(MODEL_PATH)

    splitter = RepeatedStratifiedKFold(
        n_splits=N_SPLITS,
        n_repeats=N_REPEATS,
        random_state=RANDOM_STATE,
    )

    # Each row receives one out-of-fold prediction per repeat.
    probability_sum = np.zeros(len(X), dtype=float)
    prediction_count = np.zeros(len(X), dtype=int)

    print("Generating out-of-fold probabilities...")
    for fold, (train_idx, validation_idx) in enumerate(
        splitter.split(X, y), start=1
    ):
        fold_model = clone(model)
        fold_model.fit(X.iloc[train_idx], y.iloc[train_idx])

        probabilities = fold_model.predict_proba(
            X.iloc[validation_idx]
        )[:, 1]

        probability_sum[validation_idx] += probabilities
        prediction_count[validation_idx] += 1

        if fold % N_SPLITS == 0:
            print(f"Completed repeat {fold // N_SPLITS}/{N_REPEATS}")

    if not np.all(prediction_count == N_REPEATS):
        raise RuntimeError(
            "Unexpected OOF prediction counts; expected each row "
            f"to receive {N_REPEATS} predictions."
        )

    average_probabilities = probability_sum / prediction_count

    result = pd.DataFrame({
        "group": X[GROUP].reset_index(drop=True),
        "actual": y.reset_index(drop=True),
        "probability": average_probabilities,
    })

    report = {
        "description": (
            "Calibration analysis using averaged out-of-fold probabilities "
            "from repeated stratified cross-validation. Internal dataset "
            "analysis only; not external or clinical validation."
        ),
        "n_splits": N_SPLITS,
        "n_repeats": N_REPEATS,
        "n_bins": N_BINS,
        "overall": {
            "support": int(len(result)),
            "brier_score": float(
                brier_score_loss(result["actual"], result["probability"])
            ),
            "calibration_bins": calibration_rows(
                result["actual"], result["probability"]
            ),
        },
        "by_group": {},
    }

    for group_name, subset in result.groupby("group"):
        report["by_group"][str(group_name)] = {
            "support": int(len(subset)),
            "actual_positive_rate": float(subset["actual"].mean()),
            "mean_predicted_probability": float(
                subset["probability"].mean()
            ),
            "brier_score": float(
                brier_score_loss(subset["actual"], subset["probability"])
            ),
            "calibration_bins": calibration_rows(
                subset["actual"], subset["probability"]
            ),
        }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\nCALIBRATION SUMMARY")
    print(
        "Overall Brier score:",
        round(report["overall"]["brier_score"], 4),
    )

    for group_name, group_report in report["by_group"].items():
        print(f"\n--- {group_name} ---")
        print("Support:", group_report["support"])
        print(
            "Actual positive rate:",
            round(group_report["actual_positive_rate"] * 100, 2), "%",
        )
        print(
            "Mean predicted probability:",
            round(group_report["mean_predicted_probability"] * 100, 2), "%",
        )
        print("Brier score:", round(group_report["brier_score"], 4))
        print("Calibration bins:")
        for row in group_report["calibration_bins"]:
            print(
                f"  Bin {row['bin']}: predicted "
                f"{row['mean_predicted_probability']:.3f}, observed "
                f"{row['observed_positive_fraction']:.3f}"
            )

    print(f"\nSaved report: {OUTPUT_PATH}")
    print("Original model was not modified.")


if __name__ == "__main__":
    main()

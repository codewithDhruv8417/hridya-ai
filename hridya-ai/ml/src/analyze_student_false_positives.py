"""
Out-of-fold false-positive analysis for the student subgroup.

- Uses repeated stratified CV.
- Fits sigmoid calibration inside each training fold.
- Selects a threshold using inner OOF predictions in that training fold.
- Evaluates only on the outer validation fold.
- Focuses on student records and false-positive patterns.
- Does not modify the saved model.

All findings describe patterns in dataset labels, not clinical causes or diagnoses.
"""

import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import f1_score
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedKFold

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "ml" / "datasets" / "depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml" / "models" / "hridya_screening_model.joblib"
REPORT_DIR = ROOT / "ml" / "reports"

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"

OUTER_SPLITS = 5
OUTER_REPEATS = 5
INNER_THRESHOLD_SPLITS = 3
CALIBRATION_SPLITS = 3

THRESHOLDS = np.round(np.arange(0.20, 0.801, 0.05), 2)


def make_calibrated_model(base_model):
    return CalibratedClassifierCV(
        estimator=clone(base_model),
        method="sigmoid",
        cv=CALIBRATION_SPLITS,
    )


def choose_threshold(y_true, probabilities):
    scores = []
    for threshold in THRESHOLDS:
        predictions = (probabilities >= threshold).astype(int)
        score = f1_score(y_true, predictions, average="macro", zero_division=0)
        scores.append((float(score), float(threshold)))

    best_score = max(score for score, _ in scores)
    tied_thresholds = [
        threshold for score, threshold in scores if np.isclose(score, best_score)
    ]
    return min(tied_thresholds, key=lambda value: abs(value - 0.50))


def safe_value_counts(series):
    counts = series.fillna("<MISSING>").astype(str).value_counts(dropna=False)
    total = len(series)
    return {
        str(key): {
            "count": int(value),
            "percentage": float(value / total * 100) if total else 0.0,
        }
        for key, value in counts.items()
    }


def numeric_summary(series):
    values = pd.to_numeric(series, errors="coerce").dropna()
    if values.empty:
        return {"non_missing": 0, "mean": None, "median": None}
    return {
        "non_missing": int(values.size),
        "mean": float(values.mean()),
        "median": float(values.median()),
    }


def describe_subset(frame, feature_columns):
    description = {}
    for column in feature_columns:
        if pd.api.types.is_numeric_dtype(frame[column]):
            description[column] = numeric_summary(frame[column])
        else:
            description[column] = safe_value_counts(frame[column])
    return description


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Saved model not found: {MODEL_PATH}")

    data = pd.read_csv(DATA_PATH)
    if TARGET not in data.columns or GROUP_COLUMN not in data.columns:
        raise ValueError("Required target or group column is missing.")

    X = data.drop(columns=[TARGET])
    y = data[TARGET].astype(int)
    groups = data[GROUP_COLUMN].astype(str)

    student_mask_all = groups.str.contains("student", case=False, na=False)
    if not student_mask_all.any():
        raise ValueError("No student records found in the group column.")

    base_model = joblib.load(MODEL_PATH)

    # Each row receives one outer-fold prediction per repeat.
    probability_sum = np.zeros(len(data), dtype=float)
    prediction_count = np.zeros(len(data), dtype=int)
    positive_prediction_count = np.zeros(len(data), dtype=int)
    threshold_sum = np.zeros(len(data), dtype=float)

    outer_cv = RepeatedStratifiedKFold(
        n_splits=OUTER_SPLITS,
        n_repeats=OUTER_REPEATS,
        random_state=42,
    )

    total_folds = OUTER_SPLITS * OUTER_REPEATS
    print(f"Rows: {len(data)}")
    print(f"Student rows: {int(student_mask_all.sum())}")
    print(f"Outer CV: {OUTER_SPLITS}-fold x {OUTER_REPEATS} repeats")
    print("Generating nested out-of-fold predictions...\n")

    for fold_number, (train_idx, valid_idx) in enumerate(
        outer_cv.split(X, y), start=1
    ):
        X_train = X.iloc[train_idx]
        y_train = y.iloc[train_idx]
        X_valid = X.iloc[valid_idx]

        inner_cv = StratifiedKFold(
            n_splits=INNER_THRESHOLD_SPLITS,
            shuffle=True,
            random_state=1000 + fold_number,
        )
        inner_oof = np.zeros(len(X_train), dtype=float)

        for inner_train_idx, inner_valid_idx in inner_cv.split(X_train, y_train):
            inner_model = make_calibrated_model(base_model)
            inner_model.fit(
                X_train.iloc[inner_train_idx],
                y_train.iloc[inner_train_idx],
            )
            inner_oof[inner_valid_idx] = inner_model.predict_proba(
                X_train.iloc[inner_valid_idx]
            )[:, 1]

        selected_threshold = choose_threshold(y_train.to_numpy(), inner_oof)

        outer_model = make_calibrated_model(base_model)
        outer_model.fit(X_train, y_train)
        valid_probabilities = outer_model.predict_proba(X_valid)[:, 1]
        valid_predictions = (valid_probabilities >= selected_threshold).astype(int)

        probability_sum[valid_idx] += valid_probabilities
        prediction_count[valid_idx] += 1
        positive_prediction_count[valid_idx] += valid_predictions
        threshold_sum[valid_idx] += selected_threshold

        if fold_number % OUTER_SPLITS == 0:
            print(f"Completed {fold_number}/{total_folds} folds")

    if not np.all(prediction_count == OUTER_REPEATS):
        raise RuntimeError("Some rows did not receive the expected number of OOF predictions.")

    oof_probabilities = probability_sum / prediction_count
    positive_prediction_rate = positive_prediction_count / prediction_count
    average_fold_threshold = threshold_sum / prediction_count

    predictions = data.copy()
    predictions["OOF_Mean_Calibrated_Probability"] = oof_probabilities
    predictions["OOF_Positive_Prediction_Frequency"] = positive_prediction_rate
    predictions["OOF_Mean_Selected_Threshold"] = average_fold_threshold

    # A repeated false positive is a negative-label student predicted positive
    # in at least 3 of the 5 outer repeats.
    predictions["OOF_Repeated_False_Positive"] = (
        (y.to_numpy() == 0)
        & student_mask_all.to_numpy()
        & (positive_prediction_count >= 3)
    )

    students = predictions.loc[student_mask_all].copy()
    student_y = students[TARGET].astype(int).to_numpy()
    student_pred = (students["OOF_Positive_Prediction_Frequency"].to_numpy() >= 0.5).astype(int)

    student_fp = students.loc[
        (students[TARGET] == 0)
        & (students["OOF_Positive_Prediction_Frequency"] >= 0.6)
    ].copy()
    student_tn = students.loc[
        (students[TARGET] == 0)
        & (students["OOF_Positive_Prediction_Frequency"] < 0.6)
    ].copy()
    student_tp = students.loc[
        (students[TARGET] == 1)
        & (students["OOF_Positive_Prediction_Frequency"] >= 0.5)
    ].copy()
    student_fn = students.loc[
        (students[TARGET] == 1)
        & (students["OOF_Positive_Prediction_Frequency"] < 0.5)
    ].copy()

    feature_columns = [column for column in X.columns if column != GROUP_COLUMN]

    report = {
        "experiment": "Nested out-of-fold student false-positive analysis",
        "target": TARGET,
        "student_support": int(len(students)),
        "student_label_counts": {
            str(key): int(value)
            for key, value in students[TARGET].value_counts().sort_index().items()
        },
        "student_prediction_rule": (
            "Positive if predicted positive in at least 3 of 5 outer repeats; "
            "probability summary is the mean across the 5 outer-fold predictions."
        ),
        "student_oof_summary": {
            "mean_predicted_probability": float(
                students["OOF_Mean_Calibrated_Probability"].mean()
            ),
            "observed_positive_rate": float(students[TARGET].mean()),
            "repeated_false_positive_count": int(len(student_fp)),
            "stable_true_negative_count": int(len(student_tn)),
            "stable_true_positive_count": int(len(student_tp)),
            "stable_false_negative_count": int(len(student_fn)),
            "false_positive_rate_among_actual_negatives": (
                float(len(student_fp) / (len(student_fp) + len(student_tn)))
                if (len(student_fp) + len(student_tn)) else None
            ),
        },
        "repeated_false_positive_feature_patterns": describe_subset(
            student_fp, feature_columns
        ),
        "stable_true_negative_feature_patterns": describe_subset(
            student_tn, feature_columns
        ),
        "interpretation_warning": (
            "Descriptive associations only. Differences do not establish causes, "
            "clinical meaning, or feature importance."
        ),
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / "student_oof_false_positive_analysis.json"
    predictions_path = REPORT_DIR / "student_oof_predictions.csv"

    with open(report_path, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    # Export only student records; includes original feature values and OOF results.
    students.to_csv(predictions_path, index=False)

    print("\nSTUDENT OOF ERROR SUMMARY")
    for key, value in report["student_oof_summary"].items():
        print(f"{key}: {value}")

    print("\nREPEATED FALSE POSITIVE FEATURE PATTERNS")
    for feature, summary in report["repeated_false_positive_feature_patterns"].items():
        print(f"\n{feature}: {summary}")

    print("\nSTABLE TRUE NEGATIVE FEATURE PATTERNS")
    for feature, summary in report["stable_true_negative_feature_patterns"].items():
        print(f"\n{feature}: {summary}")

    print(f"\nJSON report saved to: {report_path}")
    print(f"Student OOF predictions saved to: {predictions_path}")
    print("Saved model was not modified.")


if __name__ == "__main__":
    main()

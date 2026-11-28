"""
Nested threshold tuning for sigmoid-calibrated Logistic Regression.

For each outer evaluation fold:
1. Create out-of-fold calibrated probabilities inside outer training data.
2. Choose the threshold with the best inner out-of-fold macro-F1.
3. Fit sigmoid calibration on the complete outer training fold.
4. Evaluate on the untouched outer validation fold using the selected threshold.

The saved model is loaded as a base estimator but is never overwritten.
All scores refer to dataset labels, not clinical diagnosis.
"""

import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedKFold

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "ml" / "datasets" / "depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml" / "models" / "hridya_screening_model.joblib"
REPORT_PATH = ROOT / "ml" / "reports" / "calibrated_threshold_tuning.json"

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"

THRESHOLDS = np.round(np.arange(0.20, 0.801, 0.05), 2)
OUTER_SPLITS = 5
OUTER_REPEATS = 5
INNER_THRESHOLD_SPLITS = 3
CALIBRATION_SPLITS = 3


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
        score = f1_score(
            y_true,
            predictions,
            average="macro",
            zero_division=0,
        )
        scores.append((float(score), float(threshold)))

    # If tied, choose the threshold closest to 0.50.
    best_score = max(score for score, _ in scores)
    tied = [threshold for score, threshold in scores if np.isclose(score, best_score)]
    best_threshold = min(tied, key=lambda value: abs(value - 0.50))
    return best_threshold, best_score


def calculate_metrics(y_true, probabilities, threshold):
    predictions = (probabilities >= threshold).astype(int)

    tn = int(((y_true == 0) & (predictions == 0)).sum())
    fp = int(((y_true == 0) & (predictions == 1)).sum())
    specificity = tn / (tn + fp) if (tn + fp) else 0.0

    return {
        "support": int(len(y_true)),
        "threshold": float(threshold),
        "accuracy": float(accuracy_score(y_true, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predictions)),
        "class_1_precision": float(precision_score(y_true, predictions, zero_division=0)),
        "class_1_recall": float(recall_score(y_true, predictions, zero_division=0)),
        "class_1_f1": float(f1_score(y_true, predictions, zero_division=0)),
        "class_0_specificity": float(specificity),
        "macro_f1": float(f1_score(y_true, predictions, average="macro", zero_division=0)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "brier_score": float(brier_score_loss(y_true, probabilities)),
        "mean_predicted_probability": float(np.mean(probabilities)),
        "observed_positive_rate": float(np.mean(y_true)),
    }


def summarize(records):
    metric_names = [
        "threshold",
        "accuracy",
        "balanced_accuracy",
        "class_1_precision",
        "class_1_recall",
        "class_1_f1",
        "class_0_specificity",
        "macro_f1",
        "roc_auc",
        "brier_score",
        "mean_predicted_probability",
        "observed_positive_rate",
    ]

    result = {"folds": len(records)}
    for metric in metric_names:
        values = [record[metric] for record in records]
        result[metric] = {
            "mean": float(np.mean(values)),
            "std": float(np.std(values, ddof=1)) if len(values) > 1 else 0.0,
        }
    return result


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

    base_model = joblib.load(MODEL_PATH)

    outer_cv = RepeatedStratifiedKFold(
        n_splits=OUTER_SPLITS,
        n_repeats=OUTER_REPEATS,
        random_state=42,
    )

    overall_records = []
    subgroup_records = {
        "Students": [],
        "Working Professionals": [],
    }
    selected_thresholds = []
    inner_best_scores = []

    total_folds = OUTER_SPLITS * OUTER_REPEATS
    print(f"Rows: {len(data)}")
    print(f"Outer CV: {OUTER_SPLITS}-fold x {OUTER_REPEATS} repeats")
    print(f"Inner threshold CV: {INNER_THRESHOLD_SPLITS} folds")
    print(f"Calibration CV: {CALIBRATION_SPLITS} folds")
    print(f"Threshold candidates: {THRESHOLDS.tolist()}")
    print("Starting nested threshold tuning...\n")

    for fold_number, (outer_train_idx, outer_valid_idx) in enumerate(
        outer_cv.split(X, y), start=1
    ):
        X_outer_train = X.iloc[outer_train_idx]
        y_outer_train = y.iloc[outer_train_idx]
        X_outer_valid = X.iloc[outer_valid_idx]
        y_outer_valid = y.iloc[outer_valid_idx]
        groups_valid = groups.iloc[outer_valid_idx]

        # Produce inner out-of-fold probabilities for threshold selection.
        inner_cv = StratifiedKFold(
            n_splits=INNER_THRESHOLD_SPLITS,
            shuffle=True,
            random_state=1000 + fold_number,
        )
        inner_oof_probabilities = np.zeros(len(X_outer_train), dtype=float)

        for inner_train_idx, inner_valid_idx in inner_cv.split(
            X_outer_train, y_outer_train
        ):
            X_inner_train = X_outer_train.iloc[inner_train_idx]
            y_inner_train = y_outer_train.iloc[inner_train_idx]
            X_inner_valid = X_outer_train.iloc[inner_valid_idx]

            inner_model = make_calibrated_model(base_model)
            inner_model.fit(X_inner_train, y_inner_train)
            inner_oof_probabilities[inner_valid_idx] = (
                inner_model.predict_proba(X_inner_valid)[:, 1]
            )

        best_threshold, inner_macro_f1 = choose_threshold(
            y_outer_train.to_numpy(),
            inner_oof_probabilities,
        )

        # Refit calibration using only the complete outer training fold.
        outer_model = make_calibrated_model(base_model)
        outer_model.fit(X_outer_train, y_outer_train)
        outer_probabilities = outer_model.predict_proba(X_outer_valid)[:, 1]

        overall_records.append(
            calculate_metrics(
                y_outer_valid.to_numpy(),
                outer_probabilities,
                best_threshold,
            )
        )
        selected_thresholds.append(float(best_threshold))
        inner_best_scores.append(float(inner_macro_f1))

        student_mask = groups_valid.str.contains("student", case=False, na=False)
        professional_mask = groups_valid.str.contains(
            "working professional", case=False, na=False
        )

        if student_mask.any():
            subgroup_records["Students"].append(
                calculate_metrics(
                    y_outer_valid.loc[student_mask].to_numpy(),
                    outer_probabilities[student_mask.to_numpy()],
                    best_threshold,
                )
            )

        if professional_mask.any():
            subgroup_records["Working Professionals"].append(
                calculate_metrics(
                    y_outer_valid.loc[professional_mask].to_numpy(),
                    outer_probabilities[professional_mask.to_numpy()],
                    best_threshold,
                )
            )

        if fold_number % OUTER_SPLITS == 0:
            print(f"Completed {fold_number}/{total_folds} outer folds")

    report = {
        "experiment": "Nested threshold tuning for sigmoid-calibrated Logistic Regression",
        "target": TARGET,
        "threshold_candidates": [float(value) for value in THRESHOLDS],
        "outer_cv": {
            "type": "RepeatedStratifiedKFold",
            "splits": OUTER_SPLITS,
            "repeats": OUTER_REPEATS,
            "random_state": 42,
        },
        "inner_threshold_cv": {
            "type": "StratifiedKFold",
            "splits": INNER_THRESHOLD_SPLITS,
        },
        "calibration_cv_folds": CALIBRATION_SPLITS,
        "selected_thresholds": selected_thresholds,
        "selected_threshold_mean": float(np.mean(selected_thresholds)),
        "selected_threshold_std": float(np.std(selected_thresholds, ddof=1)),
        "inner_selected_macro_f1_mean": float(np.mean(inner_best_scores)),
        "overall_outer_validation": summarize(overall_records),
        "subgroups_outer_validation": {
            group: summarize(records)
            for group, records in subgroup_records.items()
            if records
        },
        "note": (
            "Thresholds are selected inside each outer training fold. "
            "All reported outer metrics are measured on that fold's held-out data. "
            "Results concern dataset labels only, not clinical diagnosis. "
            "The saved model was not modified."
        ),
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    overall = report["overall_outer_validation"]
    print("\nOUTER VALIDATION RESULTS WITH TRAINING-SELECTED THRESHOLDS")
    print(f"Selected threshold mean: {report['selected_threshold_mean']:.3f}")
    print(f"Selected threshold std:  {report['selected_threshold_std']:.3f}")
    for metric in [
        "macro_f1",
        "roc_auc",
        "brier_score",
        "class_1_precision",
        "class_1_recall",
        "class_0_specificity",
    ]:
        values = overall[metric]
        print(f"{metric}: {values['mean']:.4f} +/- {values['std']:.4f}")

    print("\nSUBGROUP RESULTS")
    for group, metrics in report["subgroups_outer_validation"].items():
        print(f"\n{group}")
        for metric in ["macro_f1", "brier_score", "class_1_precision", "class_1_recall", "class_0_specificity"]:
            values = metrics[metric]
            print(f"  {metric}: {values['mean']:.4f} +/- {values['std']:.4f}")

    print(f"\nFull report saved to: {REPORT_PATH}")
    print("Saved model was not changed.")


if __name__ == "__main__":
    main()

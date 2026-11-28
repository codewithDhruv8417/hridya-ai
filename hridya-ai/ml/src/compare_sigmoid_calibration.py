"""
Compare raw Logistic Regression with sigmoid-calibrated Logistic Regression.

This is an evaluation-only experiment:
- Loads the existing saved screening pipeline.
- Uses repeated stratified outer CV for evaluation.
- Fits sigmoid calibration only inside each outer training fold.
- Reports overall and subgroup metrics.
- Does NOT modify or overwrite the saved model.

Important: results measure agreement with the dataset labels, not clinical validity.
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
from sklearn.model_selection import RepeatedStratifiedKFold

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml" / "datasets" / "depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml" / "models" / "hridya_screening_model.joblib"
REPORT_PATH = ROOT / "ml" / "reports" / "sigmoid_calibration_comparison.json"

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"
THRESHOLD = 0.50
OUTER_SPLITS = 5
OUTER_REPEATS = 5
INNER_SPLITS = 3


def calculate_metrics(y_true, probabilities, threshold=THRESHOLD):
    predictions = (probabilities >= threshold).astype(int)

    tn = int(((y_true == 0) & (predictions == 0)).sum())
    fp = int(((y_true == 0) & (predictions == 1)).sum())
    specificity = tn / (tn + fp) if (tn + fp) else 0.0

    result = {
        "support": int(len(y_true)),
        "accuracy": float(accuracy_score(y_true, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predictions)),
        "class_1_precision": float(precision_score(y_true, predictions, zero_division=0)),
        "class_1_recall": float(recall_score(y_true, predictions, zero_division=0)),
        "class_1_f1": float(f1_score(y_true, predictions, zero_division=0)),
        "class_0_specificity": float(specificity),
        "macro_f1": float(f1_score(y_true, predictions, average="macro", zero_division=0)),
        "brier_score": float(brier_score_loss(y_true, probabilities)),
        "mean_predicted_probability": float(np.mean(probabilities)),
        "observed_positive_rate": float(np.mean(y_true)),
    }

    if len(np.unique(y_true)) == 2:
        result["roc_auc"] = float(roc_auc_score(y_true, probabilities))
    else:
        result["roc_auc"] = None

    return result


def summarize(records):
    metric_names = [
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

    summary = {"folds": len(records)}
    for metric in metric_names:
        values = [r[metric] for r in records if r.get(metric) is not None]
        summary[metric] = {
            "mean": float(np.mean(values)) if values else None,
            "std": float(np.std(values, ddof=1)) if len(values) > 1 else 0.0 if values else None,
        }
    return summary


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Saved model not found: {MODEL_PATH}")

    data = pd.read_csv(DATA_PATH)
    if TARGET not in data.columns:
        raise ValueError(f"Target column '{TARGET}' not found.")
    if GROUP_COLUMN not in data.columns:
        raise ValueError(f"Group column '{GROUP_COLUMN}' not found.")

    y = data[TARGET].astype(int)
    groups = data[GROUP_COLUMN].astype(str)

    # The saved pipeline expects feature columns only, not the target.
    X = data.drop(columns=[TARGET])

    base_model = joblib.load(MODEL_PATH)

    outer_cv = RepeatedStratifiedKFold(
        n_splits=OUTER_SPLITS,
        n_repeats=OUTER_REPEATS,
        random_state=42,
    )

    methods = ["raw_logistic_regression", "sigmoid_calibrated"]
    overall_records = {method: [] for method in methods}
    group_records = {
        method: {"Students": [], "Working Professionals": []}
        for method in methods
    }

    print(f"Rows: {len(data)}")
    print(f"Outer CV: {OUTER_SPLITS}-fold x {OUTER_REPEATS} repeats")
    print(f"Inner calibration CV: {INNER_SPLITS} folds")
    print("Running comparison. This may take a few minutes...\n")

    for fold_number, (train_idx, valid_idx) in enumerate(outer_cv.split(X, y), start=1):
        X_train, X_valid = X.iloc[train_idx], X.iloc[valid_idx]
        y_train, y_valid = y.iloc[train_idx], y.iloc[valid_idx]
        valid_groups = groups.iloc[valid_idx]

        # Raw model: fit only on this outer training fold.
        raw_model = clone(base_model)
        raw_model.fit(X_train, y_train)
        raw_probabilities = raw_model.predict_proba(X_valid)[:, 1]

        # Calibrated model: inner CV happens only within outer training data.
        calibrated_model = CalibratedClassifierCV(
            estimator=clone(base_model),
            method="sigmoid",
            cv=INNER_SPLITS,
        )
        calibrated_model.fit(X_train, y_train)
        calibrated_probabilities = calibrated_model.predict_proba(X_valid)[:, 1]

        probability_sets = {
            "raw_logistic_regression": raw_probabilities,
            "sigmoid_calibrated": calibrated_probabilities,
        }

        for method, probabilities in probability_sets.items():
            overall_records[method].append(
                calculate_metrics(y_valid.to_numpy(), probabilities)
            )

            student_mask = valid_groups.str.contains("student", case=False, na=False)
            professional_mask = valid_groups.str.contains(
                "working professional", case=False, na=False
            )

            if student_mask.any():
                group_records[method]["Students"].append(
                    calculate_metrics(
                        y_valid.loc[student_mask].to_numpy(),
                        probabilities[student_mask.to_numpy()],
                    )
                )

            if professional_mask.any():
                group_records[method]["Working Professionals"].append(
                    calculate_metrics(
                        y_valid.loc[professional_mask].to_numpy(),
                        probabilities[professional_mask.to_numpy()],
                    )
                )

        if fold_number % OUTER_SPLITS == 0:
            print(f"Completed {fold_number}/{OUTER_SPLITS * OUTER_REPEATS} folds")

    report = {
        "experiment": "Raw vs sigmoid-calibrated Logistic Regression",
        "target": TARGET,
        "threshold_for_class_metrics": THRESHOLD,
        "outer_cv": {
            "type": "RepeatedStratifiedKFold",
            "splits": OUTER_SPLITS,
            "repeats": OUTER_REPEATS,
            "random_state": 42,
        },
        "inner_calibration_cv_folds": INNER_SPLITS,
        "note": (
            "Evaluation against dataset labels only; not a clinical diagnosis or "
            "clinically validated probability. The saved model was not modified."
        ),
        "overall": {
            method: summarize(records)
            for method, records in overall_records.items()
        },
        "subgroups": {
            method: {
                group: summarize(records)
                for group, records in subgroup_data.items()
                if records
            }
            for method, subgroup_data in group_records.items()
        },
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\nOVERALL COMPARISON")
    for method in methods:
        metrics = report["overall"][method]
        print(f"\n{method}")
        for metric in [
            "macro_f1",
            "roc_auc",
            "brier_score",
            "mean_predicted_probability",
            "observed_positive_rate",
        ]:
            values = metrics[metric]
            print(f"  {metric}: {values['mean']:.4f} +/- {values['std']:.4f}")

    print("\nSUBGROUP BRIER SCORES")
    for method in methods:
        print(f"\n{method}")
        for group, metrics in report["subgroups"][method].items():
            brier = metrics["brier_score"]
            print(f"  {group}: {brier['mean']:.4f} +/- {brier['std']:.4f}")

    print(f"\nFull report saved to: {REPORT_PATH}")
    print("Saved model was not changed.")


if __name__ == "__main__":
    main()

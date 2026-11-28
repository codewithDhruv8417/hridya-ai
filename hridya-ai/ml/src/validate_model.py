"""Repeated cross-validation for Hridya AI's screening-model prototype.

This script does NOT modify or overwrite the saved model.
It estimates internal validation performance across repeated stratified folds,
including separate metrics for students and working professionals.

Run from the inner project directory:
    python ml/src/validate_model.py

Research prototype only; not a clinical diagnostic tool.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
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


DATA_PATH = Path("ml/datasets/depression_risk_selected_features.csv")
MODEL_PATH = Path("ml/models/hridya_screening_model.joblib")
REPORT_PATH = Path("ml/reports/repeated_cv_validation.json")

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"
THRESHOLD = 0.50

N_SPLITS = 5
N_REPEATS = 5
RANDOM_STATE = 42


def calculate_metrics(y_true, y_pred, y_probability) -> dict:
    """Calculate binary classification metrics for one validation fold."""
    metrics = {
        "support": int(len(y_true)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(
            balanced_accuracy_score(y_true, y_pred)
        ),
        "class_1_precision": float(
            precision_score(y_true, y_pred, zero_division=0)
        ),
        "class_1_recall": float(
            recall_score(y_true, y_pred, zero_division=0)
        ),
        "class_1_f1": float(
            f1_score(y_true, y_pred, zero_division=0)
        ),
        "class_0_recall_specificity": float(
            recall_score(y_true, y_pred, pos_label=0, zero_division=0)
        ),
        "macro_f1": float(
            f1_score(y_true, y_pred, average="macro", zero_division=0)
        ),
    }

    # ROC-AUC needs both classes in this fold.
    if len(np.unique(y_true)) == 2:
        metrics["roc_auc"] = float(
            roc_auc_score(y_true, y_probability)
        )
        metrics["brier_score"] = float(
            brier_score_loss(y_true, y_probability)
        )
    else:
        metrics["roc_auc"] = None
        metrics["brier_score"] = None

    return metrics


def summarize(records: list[dict], metric_names: list[str]) -> dict:
    """Return mean and standard deviation for each metric."""
    summary = {}

    for metric in metric_names:
        values = [
            row[metric]
            for row in records
            if row.get(metric) is not None
        ]

        if values:
            summary[metric] = {
                "mean": float(np.mean(values)),
                "std": float(np.std(values, ddof=1)) if len(values) > 1 else 0.0,
            }

    summary["folds_evaluated"] = len(records)
    return summary


def main() -> None:
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")

    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Saved model not found: {MODEL_PATH}")

    df = pd.read_csv(DATA_PATH, low_memory=False)

    required_columns = {TARGET, GROUP_COLUMN}
    missing = required_columns - set(df.columns)
    if missing:
        raise ValueError(f"Dataset is missing required columns: {sorted(missing)}")

    X = df.drop(columns=[TARGET]).copy()
    y = pd.to_numeric(df[TARGET], errors="raise").astype(int)

    if set(y.unique()) != {0, 1}:
        raise ValueError("Target must contain exactly the labels 0 and 1.")

    model = joblib.load(MODEL_PATH)

    splitter = RepeatedStratifiedKFold(
        n_splits=N_SPLITS,
        n_repeats=N_REPEATS,
        random_state=RANDOM_STATE,
    )

    metric_names = [
        "accuracy",
        "balanced_accuracy",
        "class_1_precision",
        "class_1_recall",
        "class_1_f1",
        "class_0_recall_specificity",
        "macro_f1",
        "roc_auc",
        "brier_score",
    ]

    overall_records = []
    group_records = {"Student": [], "Working Professional": []}

    print("REPEATED STRATIFIED CROSS-VALIDATION")
    print(f"Dataset: {DATA_PATH}")
    print(f"Rows: {len(df):,}")
    print(f"Splits: {N_SPLITS}")
    print(f"Repeats: {N_REPEATS}")
    print(f"Total fold evaluations: {N_SPLITS * N_REPEATS}")
    print(f"Decision threshold: {THRESHOLD:.2f}")
    print("\nNote: This is internal repeated CV, not an independent external validation.")

    for fold_number, (train_indices, validation_indices) in enumerate(
        splitter.split(X, y), start=1
    ):
        X_train = X.iloc[train_indices]
        X_validation = X.iloc[validation_indices]
        y_train = y.iloc[train_indices]
        y_validation = y.iloc[validation_indices]

        fold_model = clone(model)
        fold_model.fit(X_train, y_train)

        probabilities = fold_model.predict_proba(X_validation)[:, 1]
        predictions = (probabilities >= THRESHOLD).astype(int)

        overall = calculate_metrics(
            y_validation.to_numpy(),
            predictions,
            probabilities,
        )
        overall["fold"] = fold_number
        overall_records.append(overall)

        validation_groups = X_validation[GROUP_COLUMN].reset_index(drop=True)
        y_validation_reset = y_validation.reset_index(drop=True)

        fold_result = pd.DataFrame({
            "group": validation_groups,
            "actual": y_validation_reset,
            "predicted": predictions,
            "probability": probabilities,
        })

        for group_name in group_records:
            subset = fold_result[fold_result["group"] == group_name]

            if subset.empty:
                continue

            group_metrics = calculate_metrics(
                subset["actual"].to_numpy(),
                subset["predicted"].to_numpy(),
                subset["probability"].to_numpy(),
            )
            group_metrics["fold"] = fold_number
            group_records[group_name].append(group_metrics)

        if fold_number % N_SPLITS == 0:
            print(f"Completed repeat {fold_number // N_SPLITS}/{N_REPEATS}")

    overall_summary = summarize(overall_records, metric_names)
    group_summary = {
        group: summarize(records, metric_names)
        for group, records in group_records.items()
    }

    print("\nOVERALL METRICS (mean +/- standard deviation across folds)")
    for metric in metric_names:
        if metric in overall_summary:
            values = overall_summary[metric]
            print(
                f"{metric:30s}: "
                f"{values['mean']:.4f} +/- {values['std']:.4f}"
            )

    print("\nGROUP-WISE METRICS (mean +/- standard deviation across folds)")
    for group, summary in group_summary.items():
        print(f"\n--- {group} ---")
        for metric in metric_names:
            if metric in summary:
                values = summary[metric]
                print(
                    f"{metric:30s}: "
                    f"{values['mean']:.4f} +/- {values['std']:.4f}"
                )
        print(f"Folds evaluated: {summary['folds_evaluated']}")

    report = {
        "validation_type": "Repeated stratified cross-validation",
        "warning": (
            "Internal validation on the available dataset, not external or "
            "clinical validation. Dataset labels are not clinical diagnoses. "
            "Do not use this result alone to make mental-health decisions."
        ),
        "dataset": str(DATA_PATH),
        "model": str(MODEL_PATH),
        "target": TARGET,
        "group_column": GROUP_COLUMN,
        "threshold": THRESHOLD,
        "n_splits": N_SPLITS,
        "n_repeats": N_REPEATS,
        "random_state": RANDOM_STATE,
        "overall": overall_summary,
        "by_group": group_summary,
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print(f"\nSaved validation report: {REPORT_PATH}")
    print("Original trained model was not modified.")


if __name__ == "__main__":
    main()

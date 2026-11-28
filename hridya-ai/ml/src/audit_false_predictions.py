"""Audit false positives and false negatives for Hridya AI.

Run from the inner project directory (the directory containing ml/):
    python ml/src/audit_false_predictions.py

Input:
    ml/datasets/depression_risk_selected_features.csv

Outputs:
    ml/reports/false_prediction_audit.json
    ml/reports/false_prediction_rows.csv

Research audit only. The target is a survey-assigned label, not a diagnosis.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.model_selection import (
    RepeatedStratifiedKFold,
    StratifiedKFold,
    cross_val_predict,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

RANDOM_STATE = 42
DATA_PATH = Path("ml/datasets/depression_risk_selected_features.csv")
JSON_PATH = Path("ml/reports/false_prediction_audit.json")
CSV_PATH = Path("ml/reports/false_prediction_rows.csv")
TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"
THRESHOLDS = np.arange(0.20, 0.801, 0.01)


def make_base_pipeline(X: pd.DataFrame) -> Pipeline:
    numeric = X.select_dtypes(include=["number", "bool"]).columns.tolist()
    categorical = [c for c in X.columns if c not in numeric]

    numeric_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    categorical_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore")),
    ])
    preprocess = ColumnTransformer([
        ("numeric", numeric_pipe, numeric),
        ("categorical", categorical_pipe, categorical),
    ])
    return Pipeline([
        ("preprocess", preprocess),
        ("model", LogisticRegression(
            C=1.0,
            class_weight="balanced",
            max_iter=2000,
            solver="liblinear",
            random_state=RANDOM_STATE,
        )),
    ])


def calibrated_model(X: pd.DataFrame) -> CalibratedClassifierCV:
    return CalibratedClassifierCV(
        estimator=make_base_pipeline(X),
        method="sigmoid",
        cv=StratifiedKFold(n_splits=3, shuffle=True, random_state=RANDOM_STATE),
    )


def choose_threshold(y_true: np.ndarray, probabilities: np.ndarray) -> float:
    scores = [
        f1_score(
            y_true,
            (probabilities >= threshold).astype(int),
            average="macro",
            zero_division=0,
        )
        for threshold in THRESHOLDS
    ]
    best_score = max(scores)
    tied = [t for t, score in zip(THRESHOLDS, scores) if np.isclose(score, best_score)]
    return float(min(tied, key=lambda value: abs(value - 0.50)))


def safe_rate(numerator: int, denominator: int) -> float | None:
    return float(numerator / denominator) if denominator else None


def summarize_errors(frame: pd.DataFrame) -> dict:
    result = {}
    for group_name, group_df in frame.groupby("group", dropna=False):
        actual = group_df["actual"].to_numpy(dtype=int)
        predicted = group_df["predicted"].to_numpy(dtype=int)
        tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
        result[str(group_name)] = {
            "observations_across_repeats": int(len(group_df)),
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
            "false_positive_rate": safe_rate(fp, fp + tn),
            "false_negative_rate": safe_rate(fn, fn + tp),
            "positive_precision": safe_rate(tp, tp + fp),
            "positive_recall": safe_rate(tp, tp + fn),
        }
    return result


def main() -> None:
    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Dataset not found: {DATA_PATH}. "
            "Place the audited CSV at this path; this script does not download or alter it."
        )

    df = pd.read_csv(DATA_PATH, low_memory=False)
    required = {TARGET, GROUP, "Age"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Required columns are missing: {missing}")

    y = pd.to_numeric(df[TARGET], errors="raise").astype(int)
    if set(y.unique()) != {0, 1}:
        raise ValueError(f"{TARGET} must contain exactly 0 and 1; found {sorted(y.unique())}")

    X = df.drop(columns=[TARGET]).copy()
    groups = df[GROUP].astype(str)
    prediction_rows = []

    outer = RepeatedStratifiedKFold(
        n_splits=5, n_repeats=5, random_state=RANDOM_STATE
    )

    for fold_number, (train_idx, test_idx) in enumerate(outer.split(X, y), start=1):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train = y.iloc[train_idx]

        # Select the classification threshold using training-fold OOF predictions only.
        threshold_cv = StratifiedKFold(
            n_splits=3, shuffle=True, random_state=RANDOM_STATE + fold_number
        )
        train_oof = cross_val_predict(
            calibrated_model(X_train),
            X_train,
            y_train,
            cv=threshold_cv,
            method="predict_proba",
            n_jobs=-1,
        )[:, 1]
        threshold = choose_threshold(y_train.to_numpy(), train_oof)

        fitted = calibrated_model(X_train)
        fitted.fit(X_train, y_train)
        probabilities = fitted.predict_proba(X_test)[:, 1]
        predictions = (probabilities >= threshold).astype(int)

        repeat_number = (fold_number - 1) // 5 + 1
        for local_pos, original_idx in enumerate(test_idx):
            actual = int(y.iloc[original_idx])
            predicted = int(predictions[local_pos])
            if actual == 0 and predicted == 1:
                error_type = "false_positive"
            elif actual == 1 and predicted == 0:
                error_type = "false_negative"
            elif actual == 1 and predicted == 1:
                error_type = "true_positive"
            else:
                error_type = "true_negative"

            prediction_rows.append({
                "row_index": int(original_idx),
                "repeat": int(repeat_number),
                "fold": int(fold_number),
                "group": str(groups.iloc[original_idx]),
                "actual": actual,
                "predicted": predicted,
                "probability": float(probabilities[local_pos]),
                "threshold": float(threshold),
                "error_type": error_type,
            })

        print(
            f"Fold {fold_number}/25 complete "
            f"(repeat={repeat_number}, threshold={threshold:.2f})"
        )

    predictions_df = pd.DataFrame(prediction_rows)

    # Each source row should receive one out-of-fold prediction in each of 5 repeats.
    row_summary = predictions_df.groupby("row_index").agg(
        group=("group", "first"),
        actual=("actual", "first"),
        mean_probability=("probability", "mean"),
        mean_threshold=("threshold", "mean"),
        prediction_count=("predicted", "size"),
        false_positive_count=("error_type", lambda s: int((s == "false_positive").sum())),
        false_negative_count=("error_type", lambda s: int((s == "false_negative").sum())),
        true_positive_count=("error_type", lambda s: int((s == "true_positive").sum())),
        true_negative_count=("error_type", lambda s: int((s == "true_negative").sum())),
    ).reset_index()

    row_summary["error_rate"] = (
        row_summary["false_positive_count"] + row_summary["false_negative_count"]
    ) / row_summary["prediction_count"]

    # Mark persistent errors separately from occasional fold-specific errors.
    row_summary["audit_status"] = np.select(
        [
            (row_summary["false_positive_count"] >= 4) |
            (row_summary["false_negative_count"] >= 4),
            (row_summary["false_positive_count"] > 0) |
            (row_summary["false_negative_count"] > 0),
        ],
        ["repeated_error_4_or_5_times", "occasional_error"],
        default="correct_5_of_5",
    )

    # Export only non-identifying row index and model audit fields, not raw feature values.
    row_summary.to_csv(CSV_PATH, index=False)

    # Fold-level confusion counts, pooled by group. Rows are repeated CV predictions,
    # so they are not independent observations or a new sample size.
    confusion_by_group = summarize_errors(predictions_df)

    error_profiles = {}
    for group_name, group_df in row_summary.groupby("group", dropna=False):
        error_profiles[str(group_name)] = {
            "source_rows": int(len(group_df)),
            "repeated_error_4_or_5_times": int(
                (group_df["audit_status"] == "repeated_error_4_or_5_times").sum()
            ),
            "occasional_error": int(
                (group_df["audit_status"] == "occasional_error").sum()
            ),
            "correct_5_of_5": int(
                (group_df["audit_status"] == "correct_5_of_5").sum()
            ),
            "mean_error_rate": float(group_df["error_rate"].mean()),
        }

    report = {
        "purpose": "Audit false positives and false negatives using repeated out-of-fold predictions.",
        "dataset": str(DATA_PATH),
        "source_rows": int(len(df)),
        "repeats": 5,
        "outer_cv": "5-fold stratified CV repeated 5 times",
        "threshold_selection": "Macro-F1 threshold selected from training-only OOF predictions in each outer fold.",
        "calibration": "Sigmoid calibration inside training folds.",
        "prediction_count": int(len(predictions_df)),
        "warning": (
            "All results concern survey-assigned labels only, not clinical diagnoses. "
            "Repeated CV predictions overlap across repeats and are not independent samples. "
            "Error patterns are descriptive associations, not causes."
        ),
        "confusion_by_group_across_repeats": confusion_by_group,
        "row_error_stability_by_group": error_profiles,
        "threshold_mean": float(predictions_df["threshold"].mean()),
        "threshold_std": float(predictions_df["threshold"].std(ddof=1)),
        "csv_output": str(CSV_PATH),
    }

    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\nSaved JSON report: {JSON_PATH}")
    print(f"Saved row-level audit: {CSV_PATH}")
    print("\n===== ERROR STABILITY BY GROUP =====")
    print(json.dumps(error_profiles, indent=2))
    print("\n===== CONFUSION COUNTS ACROSS REPEATED CV PREDICTIONS =====")
    print(json.dumps(confusion_by_group, indent=2))


if __name__ == "__main__":
    main()

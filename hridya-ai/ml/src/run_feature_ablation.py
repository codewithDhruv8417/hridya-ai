"""Run leakage-aware feature ablation experiments for Hridya AI.

Run from the inner project directory (the directory containing ml/):
    python ml/src/run_feature_ablation.py

Input:
    ml/datasets/depression_risk_selected_features.csv

Outputs:
    ml/reports/feature_ablation_results.json

This is an internal research audit, not clinical validation.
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
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import (
    RepeatedStratifiedKFold,
    StratifiedKFold,
    cross_val_predict,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

RANDOM_STATE = 42
DATA_PATH = Path("ml/datasets/depression_risk_selected_features.csv")
OUTPUT_PATH = Path("ml/reports/feature_ablation_results.json")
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
            C=1.0, class_weight="balanced", max_iter=2000,
            solver="liblinear", random_state=RANDOM_STATE,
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
    # Deterministic tie-break: choose the threshold closest to 0.50.
    best_score = max(scores)
    tied = [t for t, s in zip(THRESHOLDS, scores) if np.isclose(s, best_score)]
    return float(min(tied, key=lambda t: abs(t - 0.50)))


def metric_pack(y_true: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict:
    predictions = (probabilities >= threshold).astype(int)
    return {
        "rows": int(len(y_true)),
        "macro_f1": float(f1_score(y_true, predictions, average="macro", zero_division=0)),
        "accuracy": float(accuracy_score(y_true, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predictions)),
        "positive_precision": float(precision_score(y_true, predictions, zero_division=0)),
        "positive_recall": float(recall_score(y_true, predictions, zero_division=0)),
        "specificity": float(recall_score(y_true, predictions, pos_label=0, zero_division=0)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "brier": float(brier_score_loss(y_true, probabilities)),
        "positive_label_rate": float(np.mean(y_true)),
        "mean_predicted_probability": float(np.mean(probabilities)),
    }


def summarize(values: list[dict]) -> dict:
    keys = values[0].keys()
    result = {}
    for key in keys:
        nums = [v[key] for v in values if isinstance(v[key], (int, float))]
        if nums:
            result[key] = {
                "mean": float(np.mean(nums)),
                "std": float(np.std(nums, ddof=1)) if len(nums) > 1 else 0.0,
            }
    return result


def run_variant(name: str, X: pd.DataFrame, y: pd.Series, groups: pd.Series) -> dict:
    outer = RepeatedStratifiedKFold(
        n_splits=5, n_repeats=5, random_state=RANDOM_STATE
    )
    overall_folds = []
    subgroup_folds = {"Student": [], "Working Professional": []}
    selected_thresholds = []

    for fold_number, (train_idx, test_idx) in enumerate(outer.split(X, y), start=1):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]

        # Threshold is selected only from training-fold out-of-fold predictions.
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
        selected_thresholds.append(threshold)

        fitted = calibrated_model(X_train)
        fitted.fit(X_train, y_train)
        test_prob = fitted.predict_proba(X_test)[:, 1]
        overall_folds.append(metric_pack(y_test.to_numpy(), test_prob, threshold))

        test_groups = groups.iloc[test_idx].reset_index(drop=True)
        y_test_reset = y_test.reset_index(drop=True)
        probabilities = pd.Series(test_prob)
        for group_name in subgroup_folds:
            mask = test_groups.eq(group_name)
            if mask.any() and y_test_reset[mask].nunique() == 2:
                subgroup_folds[group_name].append(
                    metric_pack(
                        y_test_reset[mask].to_numpy(),
                        probabilities[mask].to_numpy(),
                        threshold,
                    )
                )

        print(
            f"{name}: fold {fold_number}/25 complete "
            f"(threshold={threshold:.2f})"
        )

    return {
        "feature_count": int(X.shape[1]),
        "features": X.columns.tolist(),
        "overall": summarize(overall_folds),
        "subgroups": {
            group_name: summarize(rows)
            for group_name, rows in subgroup_folds.items()
            if rows
        },
        "threshold": {
            "mean": float(np.mean(selected_thresholds)),
            "std": float(np.std(selected_thresholds, ddof=1)),
        },
    }


def main() -> None:
    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Dataset not found: {DATA_PATH}. "
            "Place the audited CSV at this path; this script will not download or alter it."
        )

    df = pd.read_csv(DATA_PATH, low_memory=False)
    required = {TARGET, GROUP, "Age"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Required columns are missing: {missing}")

    y = pd.to_numeric(df[TARGET], errors="raise").astype(int)
    if set(y.unique()) != {0, 1}:
        raise ValueError(f"{TARGET} must contain exactly 0 and 1; found {sorted(y.unique())}")

    groups = df[GROUP].astype(str)
    variants = {
        "full_model": df.drop(columns=[TARGET]).copy(),
        "without_age": df.drop(columns=[TARGET, "Age"]).copy(),
        "without_respondent_group": df.drop(columns=[TARGET, GROUP]).copy(),
    }

    results = {
        "purpose": "Compare reliance on Age and respondent group using repeated nested CV.",
        "dataset": str(DATA_PATH),
        "rows": int(len(df)),
        "target_counts": {str(k): int(v) for k, v in y.value_counts().sort_index().items()},
        "cv": "5-fold stratified CV repeated 5 times; threshold selected from training-only OOF predictions.",
        "calibration": "Sigmoid calibration inside training folds.",
        "warning": (
            "Internal analysis of survey-assigned labels only. "
            "Not clinical validation, diagnosis, causal analysis, or proof of label leakage. "
            "Repeated CV folds overlap and subgroup estimates are not independent."
        ),
        "variants": {},
    }

    for name, features in variants.items():
        print(f"\n===== Running {name} ({features.shape[1]} features) =====")
        results["variants"][name] = run_variant(name, features, y, groups)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved results to: {OUTPUT_PATH}")
    print("\n===== OVERALL MACRO-F1 AND BRIER =====")
    for name, result in results["variants"].items():
        macro = result["overall"]["macro_f1"]
        brier = result["overall"]["brier"]
        print(
            f"{name}: macro-F1={macro['mean']:.4f} +/- {macro['std']:.4f}; "
            f"Brier={brier['mean']:.4f} +/- {brier['std']:.4f}"
        )


if __name__ == "__main__":
    main()

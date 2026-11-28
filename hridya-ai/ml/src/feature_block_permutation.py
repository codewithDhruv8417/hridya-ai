
from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.metrics import (
    f1_score,
    roc_auc_score,
    brier_score_loss
)

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml/models/hridya_screening_model.joblib"
REPORT_DIR = ROOT / "ml/reports"

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

N_PERMUTATIONS = 5
THRESHOLD = 0.50

REPORT_DIR.mkdir(parents=True, exist_ok=True)

FEATURE_BLOCKS = {
    "Age": ["Age"],

    "Pressure_and_Satisfaction": [
        "Academic Pressure",
        "Work Pressure",
        "Study Satisfaction",
        "Job Satisfaction"
    ],

    "Financial": [
        "Financial Stress"
    ],

    "Lifestyle": [
        "Dietary Habits",
        "Sleep Duration",
        "Work/Study Hours"
    ],

    "Family": [
        "Family History of Mental Illness"
    ],

    "Academic": [
        "CGPA"
    ]
}


def calculate_metrics(y, probabilities):

    predictions = (
        np.asarray(probabilities) >= THRESHOLD
    ).astype(int)

    return {
        "macro_f1": float(
            f1_score(
                y,
                predictions,
                average="macro",
                zero_division=0
            )
        ),
        "roc_auc": float(
            roc_auc_score(y, probabilities)
        ),
        "brier_score": float(
            brier_score_loss(y, probabilities)
        )
    }


def permute_block(X, columns, rng):

    permuted = X.copy()

    # Permute within respondent group.
    for group_name in X[GROUP].dropna().unique():

        group_indices = np.flatnonzero(
            X[GROUP].to_numpy() == group_name
        )

        if len(group_indices) < 2:
            continue

        shuffled_indices = rng.permutation(group_indices)

        # Apply the same row permutation to all columns
        # in the block, preserving relationships within it.
        permuted.iloc[group_indices, permuted.columns.get_indexer(columns)] = (
            X.iloc[shuffled_indices][columns].to_numpy()
        )

    return permuted


def main():

    print("Loading dataset and original model...")

    df = pd.read_csv(DATA_PATH, low_memory=False)

    X = df.drop(columns=[TARGET]).reset_index(drop=True)
    y = df[TARGET].astype(int).reset_index(drop=True)

    model_template = joblib.load(MODEL_PATH)

    for block_name, columns in FEATURE_BLOCKS.items():

        missing = set(columns) - set(X.columns)

        if missing:
            raise ValueError(
                f"Missing features in {block_name}: {missing}"
            )

    cv = RepeatedStratifiedKFold(
        n_splits=5,
        n_repeats=5,
        random_state=42
    )

    results = []

    print("\nStarting feature-block permutation analysis...")

    for fold, (train_idx, test_idx) in enumerate(
        cv.split(X, y), start=1
    ):

        X_train = X.iloc[train_idx]
        X_test = X.iloc[test_idx].copy()

        y_train = y.iloc[train_idx]
        y_test = y.iloc[test_idx]

        model = clone(model_template)
        model.fit(X_train, y_train)

        baseline_probabilities = (
            model.predict_proba(X_test)[:, 1]
        )

        baseline_metrics = calculate_metrics(
            y_test,
            baseline_probabilities
        )

        results.append({
            "fold": fold,
            "repeat": (fold - 1) // 5 + 1,
            "block": "Baseline",
            "permutation": 0,
            **baseline_metrics
        })

        for block_index, (block_name, columns) in enumerate(
            FEATURE_BLOCKS.items()
        ):

            for permutation in range(N_PERMUTATIONS):

                rng = np.random.default_rng(
                    100000 + fold * 100 + block_index * 10
                    + permutation
                )

                X_permuted = permute_block(
                    X_test,
                    columns,
                    rng
                )

                permuted_probabilities = (
                    model.predict_proba(X_permuted)[:, 1]
                )

                metrics = calculate_metrics(
                    y_test,
                    permuted_probabilities
                )

                results.append({
                    "fold": fold,
                    "repeat": (fold - 1) // 5 + 1,
                    "block": block_name,
                    "permutation": permutation + 1,
                    **metrics
                })

        print(f"Fold {fold}/25 completed")

    results_df = pd.DataFrame(results)

    # --------------------------------------------------
    # AGGREGATE BASELINE AND PERMUTATION RESULTS
    # --------------------------------------------------

    baseline = (
        results_df[results_df["block"] == "Baseline"]
        .groupby("fold")
        .mean(numeric_only=True)
    )

    permutation_rows = results_df[
        results_df["block"] != "Baseline"
    ].copy()

    baseline_by_fold = baseline[
        ["macro_f1", "roc_auc", "brier_score"]
    ]

    for metric in ["macro_f1", "roc_auc", "brier_score"]:

        permutation_rows[f"baseline_{metric}"] = (
            permutation_rows["fold"]
            .map(baseline_by_fold[metric])
        )

    # Positive drop means the feature block was useful.
    permutation_rows["macro_f1_drop"] = (
        permutation_rows["baseline_macro_f1"]
        - permutation_rows["macro_f1"]
    )

    permutation_rows["roc_auc_drop"] = (
        permutation_rows["baseline_roc_auc"]
        - permutation_rows["roc_auc"]
    )

    # Positive value means Brier score became worse.
    permutation_rows["brier_increase"] = (
        permutation_rows["brier_score"]
        - permutation_rows["baseline_brier_score"]
    )

    summary = (
        permutation_rows
        .groupby("block")
        .agg(
            macro_f1_drop_mean=("macro_f1_drop", "mean"),
            macro_f1_drop_std=("macro_f1_drop", "std"),
            roc_auc_drop_mean=("roc_auc_drop", "mean"),
            roc_auc_drop_std=("roc_auc_drop", "std"),
            brier_increase_mean=("brier_increase", "mean"),
            brier_increase_std=("brier_increase", "std")
        )
        .reset_index()
        .sort_values(
            "macro_f1_drop_mean",
            ascending=False
        )
    )

    baseline_summary = (
        results_df[results_df["block"] == "Baseline"]
        [["macro_f1", "roc_auc", "brier_score"]]
        .agg(["mean", "std"])
    )

    # --------------------------------------------------
    # SAVE RESULTS
    # --------------------------------------------------

    raw_path = (
        REPORT_DIR / "feature_block_permutation_folds.csv"
    )

    summary_path = (
        REPORT_DIR / "feature_block_permutation_summary.csv"
    )

    json_path = (
        REPORT_DIR / "feature_block_permutation.json"
    )

    results_df.to_csv(raw_path, index=False)
    summary.to_csv(summary_path, index=False)

    report = {
        "cross_validation": "5-fold x 5 repeats",
        "permutations_per_block_per_fold": N_PERMUTATIONS,
        "threshold": THRESHOLD,
        "baseline_metrics": {
            metric: {
                "mean": float(baseline_summary.loc["mean", metric]),
                "std": float(baseline_summary.loc["std", metric])
            }
            for metric in [
                "macro_f1",
                "roc_auc",
                "brier_score"
            ]
        },
        "feature_block_results": summary.to_dict(
            orient="records"
        ),
        "warning": (
            "Permutation results measure predictive dependence "
            "in this dataset, not causation. Correlated features "
            "can share predictive information. Group-wise "
            "permutation preserves respondent-group membership."
        )
    }

    with open(json_path, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\n========== BASELINE PERFORMANCE ==========")
    print(baseline_summary)

    print("\n========== FEATURE BLOCK IMPORTANCE ==========")
    print(summary.to_string(index=False))

    print("\nEXPERIMENT COMPLETE")
    print("Fold results:", raw_path)
    print("Summary:", summary_path)
    print("JSON:", json_path)
    print("Original model was not modified.")


if __name__ == "__main__":
    main()


import json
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
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import (
    RepeatedStratifiedKFold,
    StratifiedKFold,
)

# --------------------------------------------------
# PATHS
# --------------------------------------------------

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml/models/hridya_screening_model.joblib"
REPORT_DIR = ROOT / "ml/reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

THRESHOLDS = np.round(np.arange(0.20, 0.81, 0.05), 2)

# --------------------------------------------------
# METRICS
# --------------------------------------------------

def calculate_metrics(y_true, probabilities, threshold):

    predictions = (probabilities >= threshold).astype(int)

    tn, fp, fn, tp = confusion_matrix(
        y_true,
        predictions,
        labels=[0, 1]
    ).ravel()

    return {
        "threshold": float(threshold),
        "accuracy": float(accuracy_score(y_true, predictions)),
        "balanced_accuracy": float(
            balanced_accuracy_score(y_true, predictions)
        ),
        "macro_f1": float(
            f1_score(y_true, predictions, average="macro")
        ),
        "class_1_precision": float(
            precision_score(y_true, predictions, zero_division=0)
        ),
        "class_1_recall": float(
            recall_score(y_true, predictions, zero_division=0)
        ),
        "specificity": float(tn / (tn + fp)) if tn + fp else 0.0,
        "false_positive_rate": float(fp / (fp + tn))
        if fp + tn else 0.0,
        "false_negative_rate": float(fn / (fn + tp))
        if fn + tp else 0.0,
        "brier_score": float(
            brier_score_loss(y_true, probabilities)
        ),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
    }


def summarize_probabilities(frame, probability_column):

    y = frame["actual"].to_numpy()
    p = frame[probability_column].to_numpy()

    return {
        "support": int(len(frame)),
        "observed_positive_rate": float(y.mean()),
        "mean_predicted_probability": float(p.mean()),
        "brier_score": float(brier_score_loss(y, p)),
        "roc_auc": float(roc_auc_score(y, p))
    }

    return {
        "support": int(len(frame)),
        "observed_positive_rate": float(y.mean()),
        "mean_predicted_probability": float(p.mean()),
        "brier_score": float(brier_score_loss(y, p)),
        "roc_auc": float(roc_auc_score(y, p)),
    }


# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():

    print("Loading dataset and original model...")

    df = pd.read_csv(DATA_PATH, low_memory=False)

    if GROUP not in df.columns:
        raise ValueError(f"Missing group column: {GROUP}")

    if TARGET not in df.columns:
        raise ValueError(f"Missing target column: {TARGET}")

    X = df.drop(columns=[TARGET])
    y = df[TARGET].astype(int)

    groups = df[GROUP].astype(str)

    if set(y.unique()) != {0, 1}:
        raise ValueError("Target must contain binary labels 0 and 1.")

    base_model = joblib.load(MODEL_PATH)

    print("Dataset rows:", len(df))
    print("Features:", X.shape[1])
    print("\nGroup distribution:")
    print(groups.value_counts())

    # --------------------------------------------------
    # REPEATED OUT-OF-FOLD PREDICTIONS
    # --------------------------------------------------

    outer_cv = RepeatedStratifiedKFold(
        n_splits=5,
        n_repeats=5,
        random_state=42
    )

    records = []

    total_folds = 25

    print("\nStarting calibration comparison...")

    for fold, (train_idx, test_idx) in enumerate(
        outer_cv.split(X, y), start=1
    ):

        X_train = X.iloc[train_idx]
        X_test = X.iloc[test_idx]

        y_train = y.iloc[train_idx]
        y_test = y.iloc[test_idx]

        # Original model
        raw_model = clone(base_model)
        raw_model.fit(X_train, y_train)

        raw_probabilities = raw_model.predict_proba(X_test)[:, 1]

        # Sigmoid calibration
        inner_cv = StratifiedKFold(
            n_splits=3,
            shuffle=True,
            random_state=1000 + fold
        )

        calibrated_model = CalibratedClassifierCV(
            estimator=clone(base_model),
            method="sigmoid",
            cv=inner_cv
        )

        calibrated_model.fit(X_train, y_train)

        calibrated_probabilities = (
            calibrated_model.predict_proba(X_test)[:, 1]
        )

        for local_index, original_index in enumerate(test_idx):

            records.append({
                "row_id": int(original_index),
                "fold": fold,
                "repeat": (fold - 1) // 5 + 1,
                "group": groups.iloc[original_index],
                "actual": int(y_test.iloc[local_index]),
                "raw_probability": float(
                    raw_probabilities[local_index]
                ),
                "calibrated_probability": float(
                    calibrated_probabilities[local_index]
                )
            })

        print(f"Fold {fold}/25 completed")

    # --------------------------------------------------
    # SAVE OOF PREDICTIONS
    # --------------------------------------------------

    predictions = pd.DataFrame(records)

    predictions.to_csv(
        REPORT_DIR / "groupwise_calibration_oof.csv",
        index=False
    )

    # --------------------------------------------------
    # CALIBRATION SUMMARY
    # --------------------------------------------------

    print("\n========== CALIBRATION SUMMARY ==========")

    calibration_report = {}

    for group_name, group_df in predictions.groupby("group"):

        raw = summarize_probabilities(
            group_df, "raw_probability"
        )

        calibrated = summarize_probabilities(
            group_df, "calibrated_probability"
        )

        calibration_report[group_name] = {
            "raw": raw,
            "sigmoid_calibrated": calibrated
        }

        print(f"\n--- {group_name} ---")

        print("Raw:", raw)
        print("Calibrated:", calibrated)

    # --------------------------------------------------
    # THRESHOLD ANALYSIS
    # --------------------------------------------------

    print("\n========== THRESHOLD ANALYSIS ==========")

    threshold_results = []

    for group_name, group_df in predictions.groupby("group"):

        y_group = group_df["actual"].to_numpy()

        for model_type, probability_column in [
            ("Raw", "raw_probability"),
            ("Sigmoid", "calibrated_probability")
        ]:

            probabilities = group_df[
                probability_column
            ].to_numpy()

            for threshold in THRESHOLDS:

                metrics = calculate_metrics(
                    y_group,
                    probabilities,
                    threshold
                )

                threshold_results.append({
                    "group": group_name,
                    "model": model_type,
                    **metrics
                })

    threshold_df = pd.DataFrame(threshold_results)

    threshold_df.to_csv(
        REPORT_DIR / "groupwise_threshold_results.csv",
        index=False
    )

    # --------------------------------------------------
    # PRINT IMPORTANT RESULTS
    # --------------------------------------------------

    for group_name in predictions["group"].unique():

        print(f"\n===== {group_name} =====")

        for model_type in ["Raw", "Sigmoid"]:

            subset = threshold_df[
                (threshold_df["group"] == group_name)
                & (threshold_df["model"] == model_type)
            ]

            print(f"\n{model_type} model")

            print(
                subset[
                    [
                        "threshold",
                        "macro_f1",
                        "class_1_precision",
                        "class_1_recall",
                        "false_positive_rate",
                        "false_negative_rate",
                        "brier_score"
                    ]
                ].round(4).to_string(index=False)
            )

    # --------------------------------------------------
    # SAVE JSON REPORT
    # --------------------------------------------------

    report = {
        "dataset_rows": int(len(df)),
        "outer_cv": "5-fold x 5 repeats",
        "calibration": "Sigmoid",
        "thresholds": THRESHOLDS.tolist(),
        "calibration_summary": calibration_report,
        "threshold_results": threshold_results,
        "note": (
            "Repeated out-of-fold diagnostic analysis. "
            "Threshold comparisons are exploratory and do not "
            "represent independent threshold validation."
        )
    }

    report_path = (
        REPORT_DIR / "groupwise_calibration_analysis.json"
    )

    with open(report_path, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\n========== COMPLETE ==========")
    print("Saved JSON:", report_path)
    print(
        "Saved threshold CSV:",
        REPORT_DIR / "groupwise_threshold_results.csv"
    )
    print(
        "Saved OOF predictions:",
        REPORT_DIR / "groupwise_calibration_oof.csv"
    )

    print("\nOriginal saved model was not modified.")


if __name__ == "__main__":
    main()

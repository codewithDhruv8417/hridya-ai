
import json
from pathlib import Path

import pandas as pd
import numpy as np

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

ROOT = Path(__file__).resolve().parents[2]

INPUT_PATH = ROOT / "ml/reports/groupwise_calibration_oof.csv"
REPORT_DIR = ROOT / "ml/reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

THRESHOLDS = np.round(np.arange(0.20, 0.81, 0.05), 2)


def calculate_metrics(y, probabilities, threshold):

    predictions = (probabilities >= threshold).astype(int)

    tn, fp, fn, tp = confusion_matrix(
        y, predictions, labels=[0, 1]
    ).ravel()

    return {
        "threshold": float(threshold),
        "accuracy": float(accuracy_score(y, predictions)),
        "balanced_accuracy": float(
            balanced_accuracy_score(y, predictions)
        ),
        "macro_f1": float(
            f1_score(y, predictions, average="macro")
        ),
        "class_1_precision": float(
            precision_score(y, predictions, zero_division=0)
        ),
        "class_1_recall": float(
            recall_score(y, predictions, zero_division=0)
        ),
        "specificity": float(tn / (tn + fp)) if tn + fp else 0,
        "false_positive_rate": float(
            fp / (fp + tn)
        ) if fp + tn else 0,
        "false_negative_rate": float(
            fn / (fn + tp)
        ) if fn + tp else 0,
        "brier_score": float(brier_score_loss(y, probabilities)),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp)
    }


def calibration_summary(frame, probability_column):

    y = frame["actual"].to_numpy()
    p = frame[probability_column].to_numpy()

    return {
        "support": int(len(frame)),
        "observed_positive_rate": float(y.mean()),
        "mean_predicted_probability": float(p.mean()),
        "brier_score": float(brier_score_loss(y, p)),
        "roc_auc": float(roc_auc_score(y, p))
    }


def main():

    print("Loading saved OOF predictions...")

    df = pd.read_csv(INPUT_PATH)

    required = {
        "actual",
        "group",
        "raw_probability",
        "calibrated_probability"
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(f"Missing columns: {missing}")

    print("Rows:", len(df))
    print("Groups:", df["group"].value_counts().to_dict())

    calibration_report = {}
    threshold_results = []

    # -----------------------------------------
    # CALIBRATION SUMMARY
    # -----------------------------------------

    print("\n========== CALIBRATION SUMMARY ==========")

    for group_name, group_df in df.groupby("group"):

        raw = calibration_summary(
            group_df, "raw_probability"
        )

        calibrated = calibration_summary(
            group_df, "calibrated_probability"
        )

        calibration_report[group_name] = {
            "raw": raw,
            "sigmoid_calibrated": calibrated
        }

        print(f"\n--- {group_name} ---")

        print("\nRAW MODEL")
        print(json.dumps(raw, indent=2))

        print("\nSIGMOID CALIBRATED")
        print(json.dumps(calibrated, indent=2))

    # -----------------------------------------
    # OVERALL CALIBRATION
    # -----------------------------------------

    print("\n========== OVERALL CALIBRATION ==========")

    overall = {}

    for model_name, column in [
        ("raw", "raw_probability"),
        ("sigmoid_calibrated", "calibrated_probability")
    ]:

        overall[model_name] = calibration_summary(df, column)

        print(model_name)
        print(json.dumps(overall[model_name], indent=2))

    # -----------------------------------------
    # THRESHOLD ANALYSIS
    # -----------------------------------------

    print("\n========== THRESHOLD ANALYSIS ==========")

    for group_name, group_df in df.groupby("group"):

        y = group_df["actual"].to_numpy()

        for model_name, column in [
            ("Raw", "raw_probability"),
            ("Sigmoid", "calibrated_probability")
        ]:

            probabilities = group_df[column].to_numpy()

            for threshold in THRESHOLDS:

                metrics = calculate_metrics(
                    y, probabilities, threshold
                )

                threshold_results.append({
                    "group": group_name,
                    "model": model_name,
                    **metrics
                })

    results_df = pd.DataFrame(threshold_results)

    results_df.to_csv(
        REPORT_DIR / "groupwise_threshold_results.csv",
        index=False
    )

    # -----------------------------------------
    # PRINT RESULTS
    # -----------------------------------------

    columns = [
        "threshold",
        "macro_f1",
        "class_1_precision",
        "class_1_recall",
        "false_positive_rate",
        "false_negative_rate",
        "brier_score"
    ]

    for group_name in df["group"].unique():

        print(f"\n========== {group_name} ==========")

        for model_name in ["Raw", "Sigmoid"]:

            subset = results_df[
                (results_df["group"] == group_name)
                & (results_df["model"] == model_name)
            ]

            print(f"\n{model_name} MODEL")
            print(subset[columns].round(4).to_string(index=False))

    # -----------------------------------------
    # SAVE JSON REPORT
    # -----------------------------------------

    report = {
        "rows": int(len(df)),
        "outer_cv": "5-fold x 5 repeats",
        "calibration": "Sigmoid",
        "thresholds": THRESHOLDS.tolist(),
        "overall_calibration": overall,
        "groupwise_calibration": calibration_report,
        "threshold_results": threshold_results,
        "note": (
            "Post-processing of saved repeated OOF predictions. "
            "Threshold analysis is exploratory and not independent "
            "external validation."
        )
    }

    output_path = (
        REPORT_DIR / "groupwise_calibration_analysis.json"
    )

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4)

    print("\n========== ANALYSIS COMPLETE ==========")

    print("JSON:", output_path)

    print(
        "CSV:",
        REPORT_DIR / "groupwise_threshold_results.csv"
    )

    print("\nOriginal model was not modified.")
    print("No model training was performed.")


if __name__ == "__main__":
    main()



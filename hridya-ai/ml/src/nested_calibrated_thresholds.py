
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

# =====================================================
# PATHS AND CONFIGURATION
# =====================================================

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml/models/hridya_screening_model.joblib"

REPORT_DIR = ROOT / "ml/reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

THRESHOLDS = np.round(np.arange(0.20, 0.81, 0.05), 2)

OUTER_SPLITS = 5
OUTER_REPEATS = 5
INNER_SPLITS = 3
CALIBRATION_SPLITS = 3


# =====================================================
# CALIBRATION
# =====================================================

def make_calibrated_model(base_model, seed):

    calibration_cv = StratifiedKFold(
        n_splits=CALIBRATION_SPLITS,
        shuffle=True,
        random_state=seed
    )

    return CalibratedClassifierCV(
        estimator=clone(base_model),
        method="sigmoid",
        cv=calibration_cv
    )


# =====================================================
# METRICS
# =====================================================

def calculate_metrics(y, probabilities, threshold):

    predictions = (
        np.asarray(probabilities) >= threshold
    ).astype(int)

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
        "specificity": float(tn / (tn + fp))
        if tn + fp else 0.0,
        "false_positive_rate": float(fp / (fp + tn))
        if fp + tn else 0.0,
        "false_negative_rate": float(fn / (fn + tp))
        if fn + tp else 0.0,
        "brier_score": float(
            brier_score_loss(y, probabilities)
        ),
        "roc_auc": float(roc_auc_score(y, probabilities))
        if len(np.unique(y)) == 2 else None,
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp)
    }


# =====================================================
# THRESHOLD SELECTION
# =====================================================

def select_threshold(y, probabilities):

    results = []

    for threshold in THRESHOLDS:

        predictions = (
            np.asarray(probabilities) >= threshold
        ).astype(int)

        score = f1_score(
            y,
            predictions,
            average="macro",
            zero_division=0
        )

        results.append({
            "threshold": float(threshold),
            "macro_f1": float(score)
        })

    result_df = pd.DataFrame(results)

    best_index = result_df["macro_f1"].idxmax()

    return float(result_df.loc[best_index, "threshold"])


# =====================================================
# INNER OOF PROBABILITIES
# =====================================================

def generate_inner_oof(
    X_train,
    y_train,
    base_model,
    seed
):

    inner_cv = StratifiedKFold(
        n_splits=INNER_SPLITS,
        shuffle=True,
        random_state=seed
    )

    probabilities = np.full(len(y_train), np.nan)

    for inner_fold, (train_idx, valid_idx) in enumerate(
        inner_cv.split(X_train, y_train)
    ):

        model = make_calibrated_model(
            base_model,
            seed=seed + inner_fold + 100
        )

        model.fit(
            X_train.iloc[train_idx],
            y_train.iloc[train_idx]
        )

        probabilities[valid_idx] = model.predict_proba(
            X_train.iloc[valid_idx]
        )[:, 1]

    if np.isnan(probabilities).any():
        raise RuntimeError("Missing inner OOF probabilities.")

    return probabilities


# =====================================================
# MAIN
# =====================================================

def main():

    print("Loading dataset and original model...")

    df = pd.read_csv(DATA_PATH, low_memory=False)

    if GROUP not in df.columns or TARGET not in df.columns:
        raise ValueError("Required group or target column missing.")

    X = df.drop(columns=[TARGET])
    y = df[TARGET].astype(int)
    groups = df[GROUP].astype(str)

    base_model = joblib.load(MODEL_PATH)

    print("Rows:", len(df))
    print("Features:", X.shape[1])
    print("\nGroup distribution:")
    print(groups.value_counts().to_string())

    # -------------------------------------------------
    # OUTER CROSS VALIDATION
    # -------------------------------------------------

    outer_cv = RepeatedStratifiedKFold(
        n_splits=OUTER_SPLITS,
        n_repeats=OUTER_REPEATS,
        random_state=42
    )

    prediction_records = []
    fold_records = []
    selected_threshold_records = []

    print("\nStarting nested calibrated threshold optimization...")
    print("Outer folds:", OUTER_SPLITS * OUTER_REPEATS)

    for fold, (train_idx, test_idx) in enumerate(
        outer_cv.split(X, y), start=1
    ):

        X_train = X.iloc[train_idx]
        X_test = X.iloc[test_idx]

        y_train = y.iloc[train_idx]
        y_test = y.iloc[test_idx]

        train_groups = groups.iloc[train_idx]
        test_groups = groups.iloc[test_idx]

        # ---------------------------------------------
        # STEP 1: INNER OOF CALIBRATED PROBABILITIES
        # ---------------------------------------------

        inner_probabilities = generate_inner_oof(
            X_train,
            y_train,
            base_model,
            seed=1000 + fold * 10
        )

        # ---------------------------------------------
        # STEP 2: SELECT GLOBAL THRESHOLD
        # ---------------------------------------------

        global_threshold = select_threshold(
            y_train.to_numpy(),
            inner_probabilities
        )

        # ---------------------------------------------
        # STEP 3: SELECT EXPLORATORY GROUP THRESHOLDS
        # ---------------------------------------------

        group_thresholds = {}

        for group_name in train_groups.unique():

            mask = (
                train_groups.to_numpy() == group_name
            )

            group_y = y_train.to_numpy()[mask]
            group_prob = inner_probabilities[mask]

            if len(np.unique(group_y)) < 2:
                raise ValueError(
                    f"Insufficient classes for group {group_name}"
                )

            group_thresholds[group_name] = select_threshold(
                group_y,
                group_prob
            )

        # ---------------------------------------------
        # STEP 4: FIT CALIBRATED MODEL ON OUTER TRAIN
        # ---------------------------------------------

        final_fold_model = make_calibrated_model(
            base_model,
            seed=5000 + fold
        )

        final_fold_model.fit(X_train, y_train)

        calibrated_probabilities = (
            final_fold_model.predict_proba(X_test)[:, 1]
        )

        # Raw model baseline
        raw_model = clone(base_model)
        raw_model.fit(X_train, y_train)

        raw_probabilities = (
            raw_model.predict_proba(X_test)[:, 1]
        )

        # ---------------------------------------------
        # STEP 5: SAVE OUTER TEST PREDICTIONS
        # ---------------------------------------------

        repeat_number = (fold - 1) // OUTER_SPLITS + 1

        for i, original_index in enumerate(test_idx):

            group_name = groups.iloc[original_index]

            prediction_records.append({
                "row_id": int(original_index),
                "fold": fold,
                "repeat": repeat_number,
                "group": group_name,
                "actual": int(y_test.iloc[i]),
                "raw_probability": float(raw_probabilities[i]),
                "calibrated_probability": float(
                    calibrated_probabilities[i]
                ),
                "global_threshold": global_threshold,
                "group_threshold": group_thresholds[group_name]
            })

        # ---------------------------------------------
        # STEP 6: EVALUATE OUTER TEST FOLD
        # ---------------------------------------------

        for group_name in test_groups.unique():

            mask = (
                test_groups.to_numpy() == group_name
            )

            group_y = y_test.to_numpy()[mask]

            raw_p = raw_probabilities[mask]
            calibrated_p = calibrated_probabilities[mask]

            selected_group_threshold = (
                group_thresholds[group_name]
            )

            # Raw model baseline at 0.50
            raw_metrics = calculate_metrics(
                group_y, raw_p, 0.50
            )

            # Calibrated global threshold
            global_metrics = calculate_metrics(
                group_y,
                calibrated_p,
                global_threshold
            )

            # Calibrated group-specific threshold
            group_metrics = calculate_metrics(
                group_y,
                calibrated_p,
                selected_group_threshold
            )

            for method, metrics in [
                ("raw_0.50", raw_metrics),
                ("calibrated_global", global_metrics),
                ("calibrated_group", group_metrics)
            ]:

                fold_records.append({
                    "fold": fold,
                    "repeat": repeat_number,
                    "group": group_name,
                    "method": method,
                    **metrics
                })

            selected_threshold_records.append({
                "fold": fold,
                "repeat": repeat_number,
                "global_threshold": global_threshold,
                "group_thresholds": group_thresholds
            })

        print(
            f"Fold {fold}/25 completed "
            f"(global threshold={global_threshold:.2f}, "
            f"group thresholds={group_thresholds})"
        )

    # -------------------------------------------------
    # SAVE PREDICTIONS
    # -------------------------------------------------

    predictions_df = pd.DataFrame(prediction_records)

    predictions_path = (
        REPORT_DIR / "nested_calibrated_predictions.csv"
    )

    predictions_df.to_csv(
        predictions_path,
        index=False
    )

    # -------------------------------------------------
    # SAVE FOLD METRICS
    # -------------------------------------------------

    metrics_df = pd.DataFrame(fold_records)

    metrics_df.to_csv(
        REPORT_DIR / "nested_calibrated_fold_metrics.csv",
        index=False
    )

    # -------------------------------------------------
    # AGGREGATE RESULTS
    # -------------------------------------------------

    print("\n========== FINAL NESTED CV RESULTS ==========")

    metric_columns = [
        "macro_f1",
        "accuracy",
        "balanced_accuracy",
        "class_1_precision",
        "class_1_recall",
        "specificity",
        "false_positive_rate",
        "false_negative_rate",
        "brier_score",
        "roc_auc"
    ]

    summary = {}

    for (group_name, method), subset in metrics_df.groupby(
        ["group", "method"]
    ):

        values = {}

        for metric in metric_columns:

            values[metric] = {
                "mean": float(subset[metric].mean()),
                "std": float(subset[metric].std())
            }

        summary.setdefault(group_name, {})[method] = values

        print(f"\n{group_name} - {method}")

        for metric in metric_columns:
            mean = values[metric]["mean"]
            std = values[metric]["std"]

            print(f"{metric}: {mean:.4f} +/- {std:.4f}")

    # -------------------------------------------------
    # THRESHOLD SUMMARY
    # -------------------------------------------------

    global_thresholds = [
        item["global_threshold"]
        for item in selected_threshold_records
    ]

    threshold_summary = {
        "global_threshold_mean": float(
            np.mean(global_thresholds)
        ),
        "global_threshold_std": float(
            np.std(global_thresholds)
        ),
        "fold_selections": selected_threshold_records
    }

    # -------------------------------------------------
    # SAVE FINAL REPORT
    # -------------------------------------------------

    report = {
        "dataset_rows": int(len(df)),
        "features": int(X.shape[1]),
        "outer_cv": "5-fold x 5 repeats",
        "inner_cv": "3-fold",
        "calibration": "Sigmoid",
        "threshold_candidates": THRESHOLDS.tolist(),
        "threshold_summary": threshold_summary,
        "group_metrics": summary,
        "note": (
            "All threshold selection occurred inside outer "
            "training folds. Outer test folds were not used "
            "for threshold selection. Group-specific thresholds "
            "are exploratory and require further fairness "
            "and external validation."
        )
    }

    json_path = (
        REPORT_DIR / "nested_calibrated_thresholds.json"
    )

    with open(json_path, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\n========== EXPERIMENT COMPLETE ==========")

    print("Predictions:", predictions_path)
    print("Fold metrics:",
          REPORT_DIR / "nested_calibrated_fold_metrics.csv")
    print("JSON report:", json_path)

    print("\nOriginal saved model was not modified.")


if __name__ == "__main__":
    main()


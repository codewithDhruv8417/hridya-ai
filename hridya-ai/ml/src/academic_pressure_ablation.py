
import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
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
)
from sklearn.model_selection import (
    RepeatedStratifiedKFold,
    StratifiedKFold,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml" / "datasets" / "depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml" / "models" / "hridya_screening_model.joblib"
REPORT_PATH = ROOT / "ml" / "reports" / "academic_pressure_ablation.json"

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"
FEATURE_TO_REMOVE = "Academic Pressure"

OUTER_SPLITS = 5
OUTER_REPEATS = 5
INNER_SPLITS = 3
CALIBRATION_SPLITS = 3

THRESHOLDS = np.round(np.arange(0.20, 0.801, 0.05), 2)


# --------------------------------------------------
# 1. BUILD A FRESH PIPELINE FOR THE GIVEN FEATURES
# --------------------------------------------------

def build_pipeline(X):

    numeric_features = X.select_dtypes(
        include=["int64", "float64"]
    ).columns.tolist()

    categorical_features = [
        col for col in X.columns
        if col not in numeric_features
    ]

    numeric_pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler())
    ])

    categorical_pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("encoder", OneHotEncoder(handle_unknown="ignore"))
    ])

    transformers = []

    if numeric_features:
        transformers.append(
            ("numeric", numeric_pipeline, numeric_features)
        )

    if categorical_features:
        transformers.append(
            ("categorical", categorical_pipeline, categorical_features)
        )

    preprocessor = ColumnTransformer(transformers)

    classifier = LogisticRegression(
        C=1.0,
        class_weight="balanced",
        max_iter=2000,
        random_state=42
    )

    return Pipeline([
        ("preprocessor", preprocessor),
        ("classifier", classifier)
    ])


def make_calibrated_model(X):
    pipeline = build_pipeline(X)

    return CalibratedClassifierCV(
        estimator=pipeline,
        method="sigmoid",
        cv=CALIBRATION_SPLITS
    )


# --------------------------------------------------
# 2. SELECT THRESHOLD USING TRAINING DATA ONLY
# --------------------------------------------------

def choose_threshold(y_true, probabilities):

    results = []

    for threshold in THRESHOLDS:

        predictions = (
            probabilities >= threshold
        ).astype(int)

        score = f1_score(
            y_true,
            predictions,
            average="macro",
            zero_division=0
        )

        results.append((score, threshold))

    best_score = max(score for score, _ in results)

    tied = [
        threshold
        for score, threshold in results
        if np.isclose(score, best_score)
    ]

    return min(
        tied,
        key=lambda value: abs(value - 0.50)
    )


# --------------------------------------------------
# 3. CALCULATE METRICS
# --------------------------------------------------

def calculate_metrics(y_true, probabilities, threshold):

    predictions = (
        probabilities >= threshold
    ).astype(int)

    tn = int(
        ((y_true == 0) & (predictions == 0)).sum()
    )

    fp = int(
        ((y_true == 0) & (predictions == 1)).sum()
    )

    specificity = (
        tn / (tn + fp)
        if (tn + fp) > 0
        else 0.0
    )

    return {
        "support": int(len(y_true)),

        "macro_f1": float(
            f1_score(
                y_true,
                predictions,
                average="macro",
                zero_division=0
            )
        ),

        "accuracy": float(
            accuracy_score(y_true, predictions)
        ),

        "balanced_accuracy": float(
            balanced_accuracy_score(y_true, predictions)
        ),

        "class_1_precision": float(
            precision_score(
                y_true,
                predictions,
                zero_division=0
            )
        ),

        "class_1_recall": float(
            recall_score(
                y_true,
                predictions,
                zero_division=0
            )
        ),

        "class_0_specificity": float(specificity),

        "brier_score": float(
            brier_score_loss(y_true, probabilities)
        ),

        "mean_predicted_probability": float(
            np.mean(probabilities)
        ),

        "observed_positive_rate": float(
            np.mean(y_true)
        )
    }


def summarize(records):

    metrics = [
        "macro_f1",
        "accuracy",
        "balanced_accuracy",
        "class_1_precision",
        "class_1_recall",
        "class_0_specificity",
        "brier_score",
        "mean_predicted_probability",
        "observed_positive_rate"
    ]

    result = {"folds": len(records)}

    for metric in metrics:

        values = [
            record[metric]
            for record in records
        ]

        result[metric] = {
            "mean": float(np.mean(values)),
            "std": float(
                np.std(values, ddof=1)
            ) if len(values) > 1 else 0.0
        }

    return result


# --------------------------------------------------
# 4. EVALUATE ONE FEATURE SET
# --------------------------------------------------

def evaluate_variant(
    X,
    y,
    groups,
    outer_splits,
    variant_name
):

    overall_records = []

    subgroup_records = {
        "Students": [],
        "Working Professionals": []
    }

    selected_thresholds = []

    print(f"\nEvaluating {variant_name}...")

    for fold_number, (train_idx, valid_idx) in enumerate(
        outer_splits,
        start=1
    ):

        X_train = X.iloc[train_idx]
        X_valid = X.iloc[valid_idx]

        y_train = y.iloc[train_idx]
        y_valid = y.iloc[valid_idx]

        valid_groups = groups.iloc[valid_idx]

        # Inner CV for threshold selection
        inner_cv = StratifiedKFold(
            n_splits=INNER_SPLITS,
            shuffle=True,
            random_state=1000 + fold_number
        )

        inner_oof = np.zeros(len(X_train))

        for inner_train_idx, inner_valid_idx in inner_cv.split(
            X_train,
            y_train
        ):

            inner_model = make_calibrated_model(
                X_train.iloc[inner_train_idx]
            )

            inner_model.fit(
                X_train.iloc[inner_train_idx],
                y_train.iloc[inner_train_idx]
            )

            inner_oof[inner_valid_idx] = (
                inner_model.predict_proba(
                    X_train.iloc[inner_valid_idx]
                )[:, 1]
            )

        threshold = choose_threshold(
            y_train.to_numpy(),
            inner_oof
        )

        selected_thresholds.append(float(threshold))

        # Train calibrated model on complete outer training fold
        outer_model = make_calibrated_model(X_train)

        outer_model.fit(
            X_train,
            y_train
        )

        probabilities = outer_model.predict_proba(
            X_valid
        )[:, 1]

        overall_records.append(
            calculate_metrics(
                y_valid.to_numpy(),
                probabilities,
                threshold
            )
        )

        # Student subgroup
        student_mask = valid_groups.str.contains(
            "student",
            case=False,
            na=False
        ).to_numpy()

        if student_mask.any():

            subgroup_records["Students"].append(
                calculate_metrics(
                    y_valid.iloc[
                        np.flatnonzero(student_mask)
                    ].to_numpy(),

                    probabilities[student_mask],
                    threshold
                )
            )

        # Working professional subgroup
        professional_mask = valid_groups.str.contains(
            "working professional",
            case=False,
            na=False
        ).to_numpy()

        if professional_mask.any():

            subgroup_records["Working Professionals"].append(
                calculate_metrics(
                    y_valid.iloc[
                        np.flatnonzero(professional_mask)
                    ].to_numpy(),

                    probabilities[professional_mask],
                    threshold
                )
            )

        if fold_number % OUTER_SPLITS == 0:
            print(
                f"Completed {fold_number}/"
                f"{len(outer_splits)} folds"
            )

    return {
        "overall": summarize(overall_records),

        "subgroups": {
            group: summarize(records)
            for group, records in subgroup_records.items()
            if records
        },

        "selected_threshold_mean": float(
            np.mean(selected_thresholds)
        ),

        "selected_threshold_std": float(
            np.std(selected_thresholds, ddof=1)
        )
    }


# --------------------------------------------------
# 5. MAIN
# --------------------------------------------------

def main():

    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Dataset not found: {DATA_PATH}"
        )

    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Saved model not found: {MODEL_PATH}"
        )

    data = pd.read_csv(DATA_PATH)

    y = data[TARGET].astype(int)

    groups = data[GROUP_COLUMN].astype(str)

    X_full = data.drop(columns=[TARGET])

    if FEATURE_TO_REMOVE not in X_full.columns:
        raise ValueError(
            f"{FEATURE_TO_REMOVE} not found"
        )

    X_ablated = X_full.drop(
        columns=[FEATURE_TO_REMOVE]
    )

    # Confirm the existing model file is available.
    # It is not reused because its preprocessor expects all 12 features.
    joblib.load(MODEL_PATH)

    print(f"Rows: {len(data)}")
    print(f"Full feature count: {X_full.shape[1]}")
    print(f"Ablated feature count: {X_ablated.shape[1]}")
    print(
        f"Outer CV: {OUTER_SPLITS}-fold x "
        f"{OUTER_REPEATS} repeats"
    )

    # Identical folds for both feature variants
    outer_cv = RepeatedStratifiedKFold(
        n_splits=OUTER_SPLITS,
        n_repeats=OUTER_REPEATS,
        random_state=42
    )

    outer_splits = list(
        outer_cv.split(X_full, y)
    )

    full_result = evaluate_variant(
        X_full,
        y,
        groups,
        outer_splits,
        "Full model"
    )

    ablated_result = evaluate_variant(
        X_ablated,
        y,
        groups,
        outer_splits,
        "Model without Academic Pressure"
    )

    report = {
        "experiment": "Academic Pressure feature ablation",

        "target": TARGET,

        "feature_removed": FEATURE_TO_REMOVE,

        "outer_cv": {
            "type": "RepeatedStratifiedKFold",
            "splits": OUTER_SPLITS,
            "repeats": OUTER_REPEATS,
            "same_splits_for_both_models": True
        },

        "inner_threshold_cv_folds": INNER_SPLITS,

        "calibration_cv_folds": CALIBRATION_SPLITS,

        "full_model": full_result,

        "without_academic_pressure": ablated_result,

        "note": (
            "Fresh preprocessing pipelines are built for each feature set. "
            "Threshold selection occurs only within outer training data. "
            "Results concern dataset labels, not clinical diagnosis."
        ),

        "saved_model_modified": False
    }

    REPORT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(
        REPORT_PATH,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4
        )

    # --------------------------------------------------
    # 6. PRINT COMPARISON
    # --------------------------------------------------

    comparisons = [
        ("OVERALL", "overall"),
        ("STUDENTS", "Students"),
        ("WORKING PROFESSIONALS", "Working Professionals")
    ]

    print("\n========== FINAL COMPARISON ==========")

    for title, key in comparisons:

        print(f"\n{title}")

        if key == "overall":
            full_metrics = full_result["overall"]
            ablated_metrics = ablated_result["overall"]

        else:
            full_metrics = full_result["subgroups"].get(key)
            ablated_metrics = ablated_result["subgroups"].get(key)

        if not full_metrics or not ablated_metrics:
            print("Subgroup unavailable")
            continue

        for metric in [
            "macro_f1",
            "brier_score",
            "class_1_precision",
            "class_1_recall",
            "class_0_specificity"
        ]:

            full_value = full_metrics[metric]["mean"]

            ablated_value = ablated_metrics[metric]["mean"]

            difference = ablated_value - full_value

            print(
                f"{metric}: "
                f"Full={full_value:.4f}, "
                f"Without Academic Pressure={ablated_value:.4f}, "
                f"Difference={difference:+.4f}"
            )

    print("\nSELECTED THRESHOLDS")

    print(
        "Full model:",
        round(full_result["selected_threshold_mean"], 3)
    )

    print(
        "Without Academic Pressure:",
        round(ablated_result["selected_threshold_mean"], 3)
    )

    print(f"\nReport saved to: {REPORT_PATH}")

    print("Original saved model was not modified.")


if __name__ == "__main__":
    main()

"""
Student-subgroup permutation importance using nested out-of-fold evaluation.

For each outer fold:
- Select a classification threshold using inner OOF predictions on outer training data.
- Fit sigmoid calibration on outer training data.
- Evaluate on held-out student records.
- Shuffle one feature at a time among held-out student records.
- Measure change in macro-F1 and Brier score.

Interpretation:
- Positive macro_f1_drop means shuffling the feature worsened macro-F1.
- Positive brier_increase means shuffling the feature worsened Brier score.
- Larger values indicate greater model reliance under this evaluation setup.

This is predictive model reliance, not causation or clinical feature importance.
The saved model is not modified.
"""

import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import brier_score_loss, f1_score
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedKFold

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "ml" / "datasets" / "depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml" / "models" / "hridya_screening_model.joblib"
REPORT_PATH = ROOT / "ml" / "reports" / "student_permutation_importance.json"

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"

OUTER_SPLITS = 5
OUTER_REPEATS = 5
INNER_THRESHOLD_SPLITS = 3
CALIBRATION_SPLITS = 3
PERMUTATIONS_PER_FOLD = 5

THRESHOLDS = np.round(np.arange(0.20, 0.801, 0.05), 2)


def make_calibrated_model(base_model):
    return CalibratedClassifierCV(
        estimator=clone(base_model),
        method="sigmoid",
        cv=CALIBRATION_SPLITS,
    )


def choose_threshold(y_true, probabilities):
    results = []
    for threshold in THRESHOLDS:
        predictions = (probabilities >= threshold).astype(int)
        score = f1_score(y_true, predictions, average="macro", zero_division=0)
        results.append((float(score), float(threshold)))

    best_score = max(score for score, _ in results)
    tied = [
        threshold for score, threshold in results
        if np.isclose(score, best_score)
    ]
    return min(tied, key=lambda value: abs(value - 0.50))


def student_metrics(y_true, probabilities, threshold):
    predictions = (probabilities >= threshold).astype(int)
    return {
        "macro_f1": float(
            f1_score(y_true, predictions, average="macro", zero_division=0)
        ),
        "brier_score": float(brier_score_loss(y_true, probabilities)),
    }


def summarize(values):
    values = np.asarray(values, dtype=float)
    return {
        "mean": float(np.mean(values)),
        "std": float(np.std(values, ddof=1)) if len(values) > 1 else 0.0,
        "observations": int(len(values)),
    }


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

    student_features_mask = groups.str.contains(
        "student", case=False, na=False
    )
    if student_features_mask.sum() == 0:
        raise ValueError("No student records found.")

    # Group column is constant among student records, so it is not permuted.
    feature_columns = [c for c in X.columns if c != GROUP_COLUMN]

    base_model = joblib.load(MODEL_PATH)
    outer_cv = RepeatedStratifiedKFold(
        n_splits=OUTER_SPLITS,
        n_repeats=OUTER_REPEATS,
        random_state=42,
    )

    feature_macro_f1_drops = {feature: [] for feature in feature_columns}
    feature_brier_increases = {feature: [] for feature in feature_columns}
    baseline_macro_f1 = []
    baseline_brier = []
    thresholds_used = []
    student_fold_sizes = []

    total_folds = OUTER_SPLITS * OUTER_REPEATS
    print(f"Rows: {len(data)}")
    print(f"Student rows: {int(student_features_mask.sum())}")
    print(f"Features tested: {len(feature_columns)}")
    print(f"Outer CV: {OUTER_SPLITS}-fold x {OUTER_REPEATS} repeats")
    print(f"Permutations per feature per fold: {PERMUTATIONS_PER_FOLD}")
    print("Starting student permutation importance...\n")

    for fold_number, (train_idx, valid_idx) in enumerate(
        outer_cv.split(X, y), start=1
    ):
        X_train = X.iloc[train_idx]
        y_train = y.iloc[train_idx]
        X_valid = X.iloc[valid_idx]
        y_valid = y.iloc[valid_idx]
        valid_groups = groups.iloc[valid_idx]

        # Choose threshold from inner OOF predictions on outer training data.
        inner_cv = StratifiedKFold(
            n_splits=INNER_THRESHOLD_SPLITS,
            shuffle=True,
            random_state=1000 + fold_number,
        )
        inner_oof = np.zeros(len(X_train), dtype=float)

        for inner_train_idx, inner_valid_idx in inner_cv.split(X_train, y_train):
            inner_model = make_calibrated_model(base_model)
            inner_model.fit(
                X_train.iloc[inner_train_idx],
                y_train.iloc[inner_train_idx],
            )
            inner_oof[inner_valid_idx] = inner_model.predict_proba(
                X_train.iloc[inner_valid_idx]
            )[:, 1]

        threshold = choose_threshold(y_train.to_numpy(), inner_oof)
        thresholds_used.append(float(threshold))

        calibrated_model = make_calibrated_model(base_model)
        calibrated_model.fit(X_train, y_train)

        student_mask_valid = valid_groups.str.contains(
            "student", case=False, na=False
        ).to_numpy()

        if student_mask_valid.sum() < 2:
            continue

        X_student = X_valid.iloc[np.flatnonzero(student_mask_valid)].copy()
        y_student = y_valid.iloc[np.flatnonzero(student_mask_valid)].to_numpy()

        base_probabilities = calibrated_model.predict_proba(X_student)[:, 1]
        base_result = student_metrics(y_student, base_probabilities, threshold)

        baseline_macro_f1.append(base_result["macro_f1"])
        baseline_brier.append(base_result["brier_score"])
        student_fold_sizes.append(int(len(X_student)))

        for feature_index, feature in enumerate(feature_columns):
            macro_drops = []
            brier_increases = []

            for permutation_number in range(PERMUTATIONS_PER_FOLD):
                permuted_X = X_student.copy()
                rng = np.random.default_rng(
                    500000 + fold_number * 1000
                    + feature_index * 10 + permutation_number
                )
                permuted_values = permuted_X[feature].to_numpy(copy=True)
                rng.shuffle(permuted_values)
                permuted_X[feature] = permuted_values

                permuted_probabilities = calibrated_model.predict_proba(
                    permuted_X
                )[:, 1]
                permuted_result = student_metrics(
                    y_student, permuted_probabilities, threshold
                )

                macro_drops.append(
                    base_result["macro_f1"] - permuted_result["macro_f1"]
                )
                brier_increases.append(
                    permuted_result["brier_score"] - base_result["brier_score"]
                )

            feature_macro_f1_drops[feature].append(float(np.mean(macro_drops)))
            feature_brier_increases[feature].append(float(np.mean(brier_increases)))

        if fold_number % OUTER_SPLITS == 0:
            print(f"Completed {fold_number}/{total_folds} folds")

    importance = []
    for feature in feature_columns:
        importance.append({
            "feature": feature,
            "macro_f1_drop": summarize(feature_macro_f1_drops[feature]),
            "brier_score_increase": summarize(feature_brier_increases[feature]),
        })

    importance.sort(
        key=lambda item: item["macro_f1_drop"]["mean"],
        reverse=True,
    )

    report = {
        "experiment": "Student subgroup permutation importance",
        "target": TARGET,
        "outer_cv": {
            "type": "RepeatedStratifiedKFold",
            "splits": OUTER_SPLITS,
            "repeats": OUTER_REPEATS,
            "random_state": 42,
        },
        "inner_threshold_cv_folds": INNER_THRESHOLD_SPLITS,
        "calibration_cv_folds": CALIBRATION_SPLITS,
        "permutations_per_feature_per_fold": PERMUTATIONS_PER_FOLD,
        "student_validation_fold_size_mean": float(np.mean(student_fold_sizes)),
        "selected_threshold_mean": float(np.mean(thresholds_used)),
        "baseline_student_macro_f1": summarize(baseline_macro_f1),
        "baseline_student_brier_score": summarize(baseline_brier),
        "feature_importance_ranked_by_macro_f1_drop": importance,
        "interpretation": {
            "macro_f1_drop": (
                "Positive means shuffling the feature reduced macro-F1, "
                "suggesting model reliance for student predictions."
            ),
            "brier_score_increase": (
                "Positive means shuffling the feature worsened Brier score."
            ),
            "warning": (
                "Permutation importance measures predictive reliance, not causation. "
                "Correlated features can share or mask importance. Results are "
                "specific to this dataset and evaluation procedure, not clinical evidence."
            ),
        },
        "saved_model_modified": False,
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\nBASELINE STUDENT PERFORMANCE")
    print(
        "Macro-F1: "
        f"{report['baseline_student_macro_f1']['mean']:.4f} +/- "
        f"{report['baseline_student_macro_f1']['std']:.4f}"
    )
    print(
        "Brier: "
        f"{report['baseline_student_brier_score']['mean']:.4f} +/- "
        f"{report['baseline_student_brier_score']['std']:.4f}"
    )
    print(f"Mean selected threshold: {report['selected_threshold_mean']:.3f}")

    print("\nFEATURE IMPORTANCE (largest macro-F1 drop first)")
    for item in importance:
        print(
            f"{item['feature']}: "
            f"macro-F1 drop={item['macro_f1_drop']['mean']:.4f} "
            f"+/- {item['macro_f1_drop']['std']:.4f}; "
            f"Brier increase={item['brier_score_increase']['mean']:.4f} "
            f"+/- {item['brier_score_increase']['std']:.4f}"
        )

    print(f"\nReport saved to: {REPORT_PATH}")
    print("Saved model was not modified.")


if __name__ == "__main__":
    main()

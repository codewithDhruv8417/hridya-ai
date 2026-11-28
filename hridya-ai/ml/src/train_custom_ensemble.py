"""Train and evaluate Hridya AI's custom screening-model candidates.

Models:
- Logistic Regression
- Decision Tree
- Soft Voting Ensemble of the two

This script intentionally does not use Random Forest or XGBoost.

Run from the inner project directory:
    python ml/src/train_custom_ensemble.py

Optional:
    python ml/src/train_custom_ensemble.py --data ml/datasets/depression_risk_selected_features.csv

This is a research prototype, not a clinical diagnostic tool.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import VotingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import (
    RandomizedSearchCV,
    StratifiedKFold,
    cross_val_score,
    train_test_split,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier


RANDOM_STATE = 42
TARGET = "Depression_Risk"

DEFAULT_DATA = Path("ml/datasets/depression_risk_selected_features.csv")
MODEL_PATH = Path("ml/models/hridya_screening_model.joblib")
REPORT_DIR = Path("ml/reports")

# Exact feature schema expected from the selected-features dataset.
EXPECTED_FEATURES = [
    "Age",
    "Work/Study Hours",
    "Academic Pressure",
    "Work Pressure",
    "Study Satisfaction",
    "Job Satisfaction",
    "CGPA",
    "Financial Stress",
    "Dietary Habits",
    "Sleep Duration",
    "Family History of Mental Illness",
    "Working Professional or Student",
]


def normalize_binary_target(series: pd.Series) -> pd.Series:
    """Accept only the verified binary target labels 0/1 or No/Yes."""
    cleaned = series.astype("string").str.strip().str.casefold()

    mapping = {
        "0": 0,
        "1": 1,
        "no": 0,
        "yes": 1,
    }

    observed = set(cleaned.dropna().unique())
    unknown = observed - set(mapping)

    if unknown:
        raise ValueError(
            "Unexpected target labels. Expected only 0/1 or No/Yes; "
            f"found: {sorted(unknown)}"
        )

    if cleaned.isna().any():
        raise ValueError(
            f"Target contains {int(cleaned.isna().sum())} missing values."
        )

    y = cleaned.map(mapping).astype("int64")

    if y.nunique() != 2:
        raise ValueError(
            "Both target classes (0 and 1) must be present in the dataset."
        )

    return y


def make_preprocessor(X: pd.DataFrame) -> ColumnTransformer:
    """Build preprocessing that is fitted only on each training fold."""
    numeric_columns = X.select_dtypes(
        include=["number", "bool"]
    ).columns.tolist()

    categorical_columns = [
        column for column in X.columns
        if column not in numeric_columns
    ]

    numeric_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )

    categorical_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]
    )

    return ColumnTransformer(
        transformers=[
            ("numeric", numeric_pipeline, numeric_columns),
            ("categorical", categorical_pipeline, categorical_columns),
        ],
        remainder="drop",
    )


def evaluate_model(name: str, model, X_test, y_test) -> dict:
    """Evaluate a fitted model once on the untouched test set."""
    predictions = model.predict(X_test)

    class_one_index = list(model.classes_).index(1)
    probabilities = model.predict_proba(X_test)[:, class_one_index]

    result = {
        "model": name,
        "accuracy": float(accuracy_score(y_test, predictions)),
        "balanced_accuracy": float(
            balanced_accuracy_score(y_test, predictions)
        ),
        "precision_class_1": float(
            precision_score(y_test, predictions, pos_label=1, zero_division=0)
        ),
        "recall_class_1": float(
            recall_score(y_test, predictions, pos_label=1, zero_division=0)
        ),
        "f1_class_1": float(
            f1_score(y_test, predictions, pos_label=1, zero_division=0)
        ),
        "macro_f1": float(
            f1_score(y_test, predictions, average="macro", zero_division=0)
        ),
        "roc_auc": float(roc_auc_score(y_test, probabilities)),
        "confusion_matrix_labels_0_1": confusion_matrix(
            y_test, predictions, labels=[0, 1]
        ).tolist(),
        "classification_report": classification_report(
            y_test,
            predictions,
            labels=[0, 1],
            target_names=["Class 0", "Class 1"],
            output_dict=True,
            zero_division=0,
        ),
    }

    print("\n" + "=" * 72)
    print(name)
    print("=" * 72)
    print(
        json.dumps(
            {
                key: value
                for key, value in result.items()
                if key != "classification_report"
            },
            indent=2,
        )
    )
    print(
        classification_report(
            y_test,
            predictions,
            labels=[0, 1],
            target_names=["Class 0", "Class 1"],
            zero_division=0,
        )
    )

    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train Hridya AI's custom Logistic Regression/Decision Tree ensemble."
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA,
        help="Path to the selected-features CSV dataset.",
    )
    args = parser.parse_args()

    if not args.data.exists():
        raise FileNotFoundError(
            f"Dataset not found: {args.data}\n"
            "Check the path or create the selected-features CSV first."
        )

    df = pd.read_csv(args.data, low_memory=False)

    if TARGET not in df.columns:
        raise ValueError(
            f"Required target column {TARGET!r} is missing. "
            f"Available columns: {df.columns.tolist()}"
        )

    missing_features = [
        column for column in EXPECTED_FEATURES
        if column not in df.columns
    ]
    if missing_features:
        raise ValueError(
            f"Dataset is missing expected input features: {missing_features}"
        )

    # Keep only the agreed feature schema and target.
    # This prevents accidental inclusion of identifiers or unrelated columns.
    df = df[EXPECTED_FEATURES + [TARGET]].copy()

    # Convert stray question-mark placeholders to missing values.
    df = df.replace(r"^\s*\?\s*$", np.nan, regex=True)

    y = normalize_binary_target(df.pop(TARGET))
    X = df.copy()

    # Convert expected numeric columns safely.
    numeric_expected = [
        "Age",
        "Work/Study Hours",
        "Academic Pressure",
        "Work Pressure",
        "Study Satisfaction",
        "Job Satisfaction",
        "CGPA",
        "Financial Stress",
    ]
    for column in numeric_expected:
        X[column] = pd.to_numeric(X[column], errors="coerce")

    # Confirm that both classes have enough examples for stratified CV.
    class_counts = y.value_counts().sort_index()
    if class_counts.min() < 3:
        raise ValueError(
            "At least 3 rows per class are required for 3-fold stratified CV. "
            f"Current counts: {class_counts.to_dict()}"
        )

    print(f"Dataset: {args.data}")
    print(f"Rows: {len(X):,}")
    print(f"Input features: {X.shape[1]}")
    print(f"Target counts (0/1): {class_counts.to_dict()}")
    print("\nMissing values by feature:")
    print(X.isna().sum().to_string())

    # Hold out test data. It is not used for tuning or model selection.
    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=RANDOM_STATE,
        stratify=y,
    )

    cv = StratifiedKFold(
        n_splits=3,
        shuffle=True,
        random_state=RANDOM_STATE,
    )

    # Logistic Regression pipeline and hyperparameter search.
    logistic_pipeline = Pipeline(
        steps=[
            ("preprocess", make_preprocessor(X_train)),
            (
                "model",
                LogisticRegression(
                    max_iter=3000,
                    solver="liblinear",
                    random_state=RANDOM_STATE,
                ),
            ),
        ]
    )

    logistic_search = RandomizedSearchCV(
        estimator=logistic_pipeline,
        param_distributions={
            "model__C": [0.01, 0.1, 1.0, 10.0, 100.0],
            "model__class_weight": [None, "balanced"],
        },
        n_iter=10,
        scoring="f1_macro",
        cv=cv,
        n_jobs=-1,
        random_state=RANDOM_STATE,
        refit=True,
        verbose=1,
    )

    # Decision Tree pipeline and hyperparameter search.
    tree_pipeline = Pipeline(
        steps=[
            ("preprocess", make_preprocessor(X_train)),
            (
                "model",
                DecisionTreeClassifier(random_state=RANDOM_STATE),
            ),
        ]
    )

    tree_search = RandomizedSearchCV(
        estimator=tree_pipeline,
        param_distributions={
            "model__max_depth": [3, 5, 8, 12, 16, None],
            "model__min_samples_split": [2, 5, 10, 20],
            "model__min_samples_leaf": [1, 2, 5, 10],
            "model__criterion": ["gini", "entropy", "log_loss"],
            "model__class_weight": [None, "balanced"],
        },
        n_iter=16,
        scoring="f1_macro",
        cv=cv,
        n_jobs=-1,
        random_state=RANDOM_STATE,
        refit=True,
        verbose=1,
    )

    print("\nTuning Logistic Regression...")
    logistic_search.fit(X_train, y_train)
    print("Best Logistic Regression parameters:")
    print(logistic_search.best_params_)
    print("Best Logistic Regression CV macro-F1:")
    print(round(logistic_search.best_score_, 4))

    print("\nTuning Decision Tree...")
    tree_search.fit(X_train, y_train)
    print("Best Decision Tree parameters:")
    print(tree_search.best_params_)
    print("Best Decision Tree CV macro-F1:")
    print(round(tree_search.best_score_, 4))

    # Soft voting combines probabilities from the two tuned pipelines.
    ensemble = VotingClassifier(
        estimators=[
            ("logistic", logistic_search.best_estimator_),
            ("decision_tree", tree_search.best_estimator_),
        ],
        voting="soft",
        weights=[1, 1],
        n_jobs=1,
    )

    print("\nEvaluating candidates with cross-validation on training data...")
    ensemble_cv_scores = cross_val_score(
        ensemble,
        X_train,
        y_train,
        scoring="f1_macro",
        cv=cv,
        n_jobs=-1,
    )
    ensemble_cv_mean = float(np.mean(ensemble_cv_scores))
    ensemble_cv_std = float(np.std(ensemble_cv_scores))

    print(
        "Soft Voting Ensemble CV macro-F1: "
        f"{ensemble_cv_mean:.4f} (+/- {ensemble_cv_std:.4f})"
    )

    # Select using training/CV results only, not the held-out test results.
    candidates = [
        (
            "Tuned Logistic Regression",
            logistic_search.best_estimator_,
            float(logistic_search.best_score_),
        ),
        (
            "Tuned Decision Tree",
            tree_search.best_estimator_,
            float(tree_search.best_score_),
        ),
        (
            "Soft Voting Ensemble",
            ensemble,
            ensemble_cv_mean,
        ),
    ]

    best_name, best_model, best_cv_score = max(
        candidates,
        key=lambda candidate: candidate[2],
    )

    print(f"\nSelected using CV macro-F1: {best_name}")
    print(f"Selected CV macro-F1: {best_cv_score:.4f}")

    # Fit the selected candidate on the full training partition.
    best_model.fit(X_train, y_train)

    # Evaluate only after selection, using the untouched test partition.
    results = [
        evaluate_model(
            "Tuned Logistic Regression",
            logistic_search.best_estimator_,
            X_test,
            y_test,
        ),
        evaluate_model(
            "Tuned Decision Tree",
            tree_search.best_estimator_,
            X_test,
            y_test,
        ),
        evaluate_model(
            "Soft Voting Ensemble",
            ensemble.fit(X_train, y_train),
            X_test,
            y_test,
        ),
    ]

    selected_test_result = next(
        result for result in results if result["model"] == best_name
    )

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    joblib.dump(best_model, MODEL_PATH)

    report = {
        "project": "Hridya AI",
        "selected_model": best_name,
        "selection_metric": "training cross-validation macro-F1",
        "selected_cv_macro_f1": best_cv_score,
        "ensemble_cv_macro_f1_mean": ensemble_cv_mean,
        "ensemble_cv_macro_f1_std": ensemble_cv_std,
        "target_column": TARGET,
        "target_mapping": {
            "0": "No depression risk label in source dataset",
            "1": "Depression risk label in source dataset",
        },
        "feature_columns": X.columns.tolist(),
        "training_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "class_counts": {
            str(label): int(count)
            for label, count in class_counts.items()
        },
        "logistic_regression_best_params": logistic_search.best_params_,
        "decision_tree_best_params": tree_search.best_params_,
        "test_results": results,
        "selected_model_test_result": selected_test_result,
        "model_artifact": str(MODEL_PATH),
        "warning": (
            "Research prototype only. The output is not a clinical diagnosis, "
            "does not establish an individual's mental-health status, and must "
            "not replace assessment by a qualified mental-health professional. "
            "Suicidal-thought disclosures require a separate safety-support "
            "workflow and must not be handled solely by this model."
        ),
    }

    report_path = REPORT_DIR / "custom_model_evaluation.json"
    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\n" + "=" * 72)
    print("TRAINING COMPLETE")
    print("=" * 72)
    print(f"Selected model: {best_name}")
    print(f"Saved model: {MODEL_PATH}")
    print(f"Saved evaluation report: {report_path}")
    print(
        "The saved artifact is a complete scikit-learn Pipeline and accepts "
        "the 12 raw input feature columns."
    )


if __name__ == "__main__":
    main()

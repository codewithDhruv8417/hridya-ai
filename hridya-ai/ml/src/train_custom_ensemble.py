"""Train and tune Hridya AI's custom binary-classification ensemble.

This deliberately does NOT use Random Forest or XGBoost.
Preprocessing is fitted inside each Pipeline and inside CV folds to avoid leakage.

Run from the repository's inner project directory:
    python ml/src/train_custom_ensemble.py
    python ml/src/train_custom_ensemble.py --data ml/datasets/your_verified_dataset.csv
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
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
from sklearn.model_selection import RandomizedSearchCV, StratifiedKFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import VotingClassifier


RANDOM_STATE = 42
TARGET = "Depression"
DEFAULT_DATA = Path("ml/datasets/cleaned_master_mental_health_data.csv")
MODEL_PATH = Path("ml/models/hridya_screening_model.joblib")
REPORT_DIR = Path("ml/reports")


def normalize_binary_target(series: pd.Series) -> pd.Series:
    """Map only unambiguous binary labels to No=0 and Yes=1."""
    cleaned = series.astype("string").str.strip().str.casefold()
    mapping = {
        "no": 0, "no depression": 0, "false": 0, "0": 0, "0.0": 0,
        "yes": 1, "depression": 1, "depressed": 1, "true": 1, "1": 1, "1.0": 1,
    }
    observed = set(cleaned.dropna().unique())
    unknown = sorted(observed - set(mapping))
    if unknown:
        raise ValueError(
            "The target is not a verified binary No/Yes label. "
            f"Found labels: {unknown}. Do not guess their meaning. "
            "Run ml/src/audit_dataset.py and confirm the label definitions first."
        )
    if cleaned.isna().any():
        raise ValueError(
            f"The target contains {int(cleaned.isna().sum())} missing values. "
            "Inspect these records and decide how to handle them before training."
        )
    y = cleaned.map(mapping).astype("int64")
    if y.nunique() != 2:
        raise ValueError(
            f"Expected both No and Yes target classes, but found {sorted(y.unique())}."
        )
    return y


def infer_numeric_columns(X: pd.DataFrame) -> pd.DataFrame:
    """Convert object columns that are almost entirely numeric into numeric dtype."""
    X = X.copy()
    for col in X.select_dtypes(include=["object", "string"]).columns:
        converted = pd.to_numeric(X[col], errors="coerce")
        non_missing = X[col].notna().sum()
        if non_missing and converted.notna().sum() / non_missing >= 0.95:
            X[col] = converted
    return X


def make_preprocessor(X: pd.DataFrame) -> ColumnTransformer:
    numeric_cols = X.select_dtypes(include=["number", "bool"]).columns.tolist()
    categorical_cols = [c for c in X.columns if c not in numeric_cols]

    numeric_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    categorical_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore")),
    ])
    return ColumnTransformer([
        ("numeric", numeric_pipe, numeric_cols),
        ("categorical", categorical_pipe, categorical_cols),
    ])


def evaluate(name: str, model, X_test, y_test) -> dict:
    predictions = model.predict(X_test)
    probabilities = model.predict_proba(X_test)[:, list(model.classes_).index(1)]
    result = {
        "model": name,
        "accuracy": float(accuracy_score(y_test, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(y_test, predictions)),
        "precision_yes": float(precision_score(y_test, predictions, pos_label=1, zero_division=0)),
        "recall_yes": float(recall_score(y_test, predictions, pos_label=1, zero_division=0)),
        "f1_yes": float(f1_score(y_test, predictions, pos_label=1, zero_division=0)),
        "macro_f1": float(f1_score(y_test, predictions, average="macro", zero_division=0)),
        "roc_auc": float(roc_auc_score(y_test, probabilities)),
        "confusion_matrix": confusion_matrix(y_test, predictions, labels=[0, 1]).tolist(),
        "classification_report": classification_report(
            y_test, predictions, labels=[0, 1],
            target_names=["No", "Yes"], output_dict=True, zero_division=0
        ),
    }
    print(f"\n{'=' * 72}\n{name}")
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("classification_report",)}, indent=2))
    print(classification_report(
        y_test, predictions, labels=[0, 1],
        target_names=["No", "Yes"], zero_division=0
    ))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()

    if not args.data.exists():
        raise FileNotFoundError(
            f"Dataset not found: {args.data}. Run the dataset download/audit steps first."
        )

    df = pd.read_csv(args.data, low_memory=False)
    if TARGET not in df.columns:
        raise ValueError(f"Required target column {TARGET!r} is missing.")

    df = df.replace(r"^\s*\?\s*$", np.nan, regex=True)
    df = df.drop(columns=[c for c in ["Name", "name", "ID", "id"] if c in df.columns])
    y = normalize_binary_target(df.pop(TARGET))
    X = infer_numeric_columns(df)

    if X.empty:
        raise ValueError("No input features remain after removing identifiers and target.")
    counts = y.value_counts()
    if counts.min() < 3:
        raise ValueError(
            "Each target class needs at least 3 rows for 3-fold stratified CV. "
            f"Current class counts: {counts.to_dict()}"
        )

    print(f"Dataset: {args.data}")
    print(f"Rows: {len(X):,}; features: {X.shape[1]}")
    print(f"Target counts (0=No, 1=Yes): {counts.sort_index().to_dict()}")
    print("Numeric features:", X.select_dtypes(include=["number", "bool"]).columns.tolist())
    print("Categorical features:", X.select_dtypes(exclude=["number", "bool"]).columns.tolist())

    # Keep this holdout test set untouched during hyperparameter tuning.
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=RANDOM_STATE, stratify=y
    )
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=RANDOM_STATE)

    logistic_pipe = Pipeline([
        ("preprocess", make_preprocessor(X_train)),
        ("model", LogisticRegression(
            max_iter=2000, solver="liblinear", random_state=RANDOM_STATE
        )),
    ])
    logistic_search = RandomizedSearchCV(
        logistic_pipe,
        param_distributions={
            "model__C": [0.01, 0.1, 1.0, 10.0, 100.0],
            "model__class_weight": [None, "balanced"],
        },
        n_iter=10, scoring="f1_macro", cv=cv, n_jobs=-1,
        random_state=RANDOM_STATE, refit=True, verbose=1,
    )

    tree_pipe = Pipeline([
        ("preprocess", make_preprocessor(X_train)),
        ("model", DecisionTreeClassifier(random_state=RANDOM_STATE)),
    ])
    tree_search = RandomizedSearchCV(
        tree_pipe,
        param_distributions={
            "model__max_depth": [3, 5, 8, 12, 16, None],
            "model__min_samples_split": [2, 5, 10, 20],
            "model__min_samples_leaf": [1, 2, 5, 10],
            "model__criterion": ["gini", "entropy", "log_loss"],
            "model__class_weight": [None, "balanced"],
        },
        n_iter=16, scoring="f1_macro", cv=cv, n_jobs=-1,
        random_state=RANDOM_STATE, refit=True, verbose=1,
    )

    print("\nTuning Logistic Regression...")
    logistic_search.fit(X_train, y_train)
    print("Best Logistic Regression parameters:", logistic_search.best_params_)
    print("Best CV macro-F1:", round(logistic_search.best_score_, 4))

    print("\nTuning Decision Tree...")
    tree_search.fit(X_train, y_train)
    print("Best Decision Tree parameters:", tree_search.best_params_)
    print("Best CV macro-F1:", round(tree_search.best_score_, 4))

    # Soft voting combines the predicted class probabilities of the tuned models.
    ensemble = VotingClassifier(
        estimators=[
            ("logistic", logistic_search.best_estimator_),
            ("decision_tree", tree_search.best_estimator_),
        ],
        voting="soft",
        weights=[1, 1],
        n_jobs=-1,
    )
    print("\nFitting soft-voting ensemble...")
    ensemble.fit(X_train, y_train)

    results = [
        evaluate("Tuned Logistic Regression", logistic_search.best_estimator_, X_test, y_test),
        evaluate("Tuned Decision Tree", tree_search.best_estimator_, X_test, y_test),
        evaluate("Soft Voting Ensemble", ensemble, X_test, y_test),
    ]

    # Select by macro-F1, not raw accuracy, to account for class imbalance.
    candidates = [
        ("Tuned Logistic Regression", logistic_search.best_estimator_),
        ("Tuned Decision Tree", tree_search.best_estimator_),
        ("Soft Voting Ensemble", ensemble),
    ]
    best_name, best_model = max(
        candidates,
        key=lambda item: next(r["macro_f1"] for r in results if r["model"] == item[0])
    )

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_model, MODEL_PATH)

    report = {
        "selected_model": best_name,
        "target_mapping": {"No": 0, "Yes": 1},
        "feature_columns": X.columns.tolist(),
        "training_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "class_counts": {str(k): int(v) for k, v in y.value_counts().sort_index().items()},
        "logistic_regression_best_params": logistic_search.best_params_,
        "decision_tree_best_params": tree_search.best_params_,
        "results": results,
        "model_artifact": str(MODEL_PATH),
        "warning": (
            "Research prototype only. Not a clinical diagnosis or a substitute "
            "for assessment by a qualified mental-health professional."
        ),
    }
    report_path = REPORT_DIR / "custom_model_evaluation.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\nSelected model: {best_name}")
    print(f"Saved pipeline: {MODEL_PATH}")
    print(f"Saved evaluation report: {report_path}")
    print("The saved Pipeline includes preprocessing and accepts raw feature columns.")


if __name__ == "__main__":
    main()

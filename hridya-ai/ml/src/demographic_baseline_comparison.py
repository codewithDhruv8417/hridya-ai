
from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    brier_score_loss
)

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml/models/hridya_screening_model.joblib"
REPORT_DIR = ROOT / "ml/reports"

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

# --------------------------------------------------
# LOAD DATA
# --------------------------------------------------

print("Loading dataset and original model...")

df = pd.read_csv(DATA_PATH, low_memory=False)

X = df.drop(columns=[TARGET])
y = df[TARGET].astype(int)

original_model = joblib.load(MODEL_PATH)

# --------------------------------------------------
# DEFINE BASELINE MODELS
# --------------------------------------------------

def make_baseline(features):

    numeric_features = [
        col for col in features
        if pd.api.types.is_numeric_dtype(X[col])
    ]

    categorical_features = [
        col for col in features
        if col not in numeric_features
    ]

    transformers = []

    if numeric_features:
        numeric_pipeline = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler())
        ])

        transformers.append((
            "numeric",
            numeric_pipeline,
            numeric_features
        ))

    if categorical_features:
        categorical_pipeline = Pipeline([
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore"))
        ])

        transformers.append((
            "categorical",
            categorical_pipeline,
            categorical_features
        ))

    preprocessing = ColumnTransformer(
        transformers=transformers
    )

    return Pipeline([
        ("preprocessing", preprocessing),
        ("classifier", LogisticRegression(
            max_iter=3000,
            class_weight="balanced",
            random_state=42
        ))
    ])


models = {
    "age_only": make_baseline(["Age"]),

    "group_only": make_baseline([GROUP]),

    "age_plus_group": make_baseline([
        "Age", GROUP
    ]),

    "full_model": clone(original_model)
}

# --------------------------------------------------
# REPEATED CROSS VALIDATION
# --------------------------------------------------

cv = RepeatedStratifiedKFold(
    n_splits=5,
    n_repeats=5,
    random_state=42
)

results = []

print("\nStarting demographic baseline comparison...")

for fold, (train_idx, test_idx) in enumerate(
    cv.split(X, y), start=1
):

    X_train = X.iloc[train_idx]
    X_test = X.iloc[test_idx]

    y_train = y.iloc[train_idx]
    y_test = y.iloc[test_idx]

    for model_name, model_template in models.items():

        model = clone(model_template)

        if model_name == "full_model":
            model.fit(X_train, y_train)
            probabilities = model.predict_proba(X_test)[:, 1]

        else:
            features = {
                "age_only": ["Age"],
                "group_only": [GROUP],
                "age_plus_group": ["Age", GROUP]
            }[model_name]

            model.fit(
                X_train[features],
                y_train
            )

            probabilities = model.predict_proba(
                X_test[features]
            )[:, 1]

        predictions = (
            probabilities >= 0.50
        ).astype(int)

        results.append({
            "fold": fold,
            "repeat": (fold - 1) // 5 + 1,
            "model": model_name,
            "accuracy": accuracy_score(
                y_test, predictions
            ),
            "balanced_accuracy": balanced_accuracy_score(
                y_test, predictions
            ),
            "macro_f1": f1_score(
                y_test, predictions,
                average="macro"
            ),
            "precision": precision_score(
                y_test, predictions,
                zero_division=0
            ),
            "recall": recall_score(
                y_test, predictions,
                zero_division=0
            ),
            "roc_auc": roc_auc_score(
                y_test, probabilities
            ),
            "brier_score": brier_score_loss(
                y_test, probabilities
            )
        })

    print(f"Fold {fold}/25 completed")

# --------------------------------------------------
# AGGREGATE RESULTS
# --------------------------------------------------

results_df = pd.DataFrame(results)

metrics = [
    "accuracy",
    "balanced_accuracy",
    "macro_f1",
    "precision",
    "recall",
    "roc_auc",
    "brier_score"
]

summary = {}

print("\n========== DEMOGRAPHIC BASELINE RESULTS ==========")

for model_name, subset in results_df.groupby("model"):

    summary[model_name] = {}

    print(f"\n{model_name}")

    for metric in metrics:

        mean = float(subset[metric].mean())
        std = float(subset[metric].std())

        summary[model_name][metric] = {
            "mean": mean,
            "std": std
        }

        print(f"{metric}: {mean:.4f} +/- {std:.4f}")

# --------------------------------------------------
# SAVE REPORTS
# --------------------------------------------------

results_path = (
    REPORT_DIR / "demographic_baseline_fold_results.csv"
)

results_df.to_csv(results_path, index=False)

json_path = (
    REPORT_DIR / "demographic_baseline_comparison.json"
)

with open(json_path, "w", encoding="utf-8") as file:
    json.dump({
        "dataset_rows": int(len(df)),
        "features": int(X.shape[1]),
        "cross_validation": "5-fold x 5 repeats",
        "threshold": 0.50,
        "models": summary,
        "warning": (
            "Internal cross-validation on survey-derived labels. "
            "Demographic baselines measure predictive association, "
            "not clinical validity or causation."
        )
    }, file, indent=4)

print("\nEXPERIMENT COMPLETE")
print("Fold results:", results_path)
print("Summary:", json_path)
print("Original saved model was not modified.")

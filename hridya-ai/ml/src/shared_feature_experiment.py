
from pathlib import Path
import json

import joblib
import pandas as pd

from sklearn.base import clone
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    confusion_matrix,
    brier_score_loss
)

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml/models/hridya_screening_model.joblib"
REPORT_DIR = ROOT / "ml/reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

TARGET = "Depression_Risk"

NUMERIC_FEATURES = [
    "Age",
    "Work/Study Hours",
    "Financial Stress"
]

CATEGORICAL_FEATURES = [
    "Dietary Habits",
    "Sleep Duration",
    "Family History of Mental Illness"
]

ALL_SHARED = NUMERIC_FEATURES + CATEGORICAL_FEATURES

CONFIGURATIONS = {
    "Shared_Features": ALL_SHARED,
    "Shared_Features_No_Age": [
        col for col in ALL_SHARED if col != "Age"
    ]
}

THRESHOLD = 0.50

print("Loading dataset and original model...")

df = pd.read_csv(DATA_PATH)
original_model = joblib.load(MODEL_PATH)

X = df[ALL_SHARED].copy()
y = df[TARGET].astype(int)

preprocessor = original_model.named_steps["preprocess"]

numeric_pipeline = preprocessor.named_transformers_["numeric"]
categorical_pipeline = preprocessor.named_transformers_["categorical"]

def build_model(features):

    numeric = [c for c in NUMERIC_FEATURES if c in features]
    categorical = [c for c in CATEGORICAL_FEATURES if c in features]

    transformers = []

    if numeric:
        transformers.append(
            ("numeric", clone(numeric_pipeline), numeric)
        )

    if categorical:
        transformers.append(
            ("categorical", clone(categorical_pipeline), categorical)
        )

    model = clone(original_model)
    model.set_params(preprocess__transformers=transformers)

    return model


cv = RepeatedStratifiedKFold(
    n_splits=5,
    n_repeats=5,
    random_state=42
)

results = []

print("\nStarting shared-feature experiment...\n")

for config_name, features in CONFIGURATIONS.items():

    print(f"\n========== {config_name} ==========")

    for fold, (train_idx, test_idx) in enumerate(
        cv.split(X, y), start=1
    ):

        X_train = X.iloc[train_idx][features]
        X_test = X.iloc[test_idx][features]

        y_train = y.iloc[train_idx]
        y_test = y.iloc[test_idx]

        model = build_model(features)
        model.fit(X_train, y_train)

        probabilities = model.predict_proba(X_test)[:, 1]
        predictions = (probabilities >= THRESHOLD).astype(int)

        tn, fp, fn, tp = confusion_matrix(
            y_test, predictions, labels=[0, 1]
        ).ravel()

        results.append({
            "configuration": config_name,
            "fold": fold,
            "feature_count": len(features),
            "accuracy": accuracy_score(y_test, predictions),
            "balanced_accuracy": balanced_accuracy_score(
                y_test, predictions
            ),
            "macro_f1": f1_score(
                y_test, predictions, average="macro"
            ),
            "precision": precision_score(
                y_test, predictions, zero_division=0
            ),
            "recall": recall_score(
                y_test, predictions, zero_division=0
            ),
            "specificity": tn / (tn + fp) if tn + fp else 0,
            "roc_auc": roc_auc_score(y_test, probabilities),
            "brier_score": brier_score_loss(
                y_test, probabilities
            )
        })

        if fold % 5 == 0:
            print(f"{config_name}: {fold}/25 folds completed")

# Save fold-level results
fold_df = pd.DataFrame(results)

fold_path = REPORT_DIR / "shared_feature_folds.csv"
fold_df.to_csv(fold_path, index=False)

# Generate summary
metrics = [
    "accuracy",
    "balanced_accuracy",
    "macro_f1",
    "precision",
    "recall",
    "specificity",
    "roc_auc",
    "brier_score"
]

summary = []

for config_name in CONFIGURATIONS:

    subset = fold_df[
        fold_df["configuration"] == config_name
    ]

    row = {
        "configuration": config_name,
        "feature_count": len(CONFIGURATIONS[config_name])
    }

    for metric in metrics:
        row[f"{metric}_mean"] = subset[metric].mean()
        row[f"{metric}_std"] = subset[metric].std()

    summary.append(row)

summary_df = pd.DataFrame(summary)

summary_path = REPORT_DIR / "shared_feature_summary.csv"
summary_df.to_csv(summary_path, index=False)

print("\n========== SHARED FEATURE SUMMARY ==========")

print(
    summary_df[
        [
            "configuration",
            "feature_count",
            "macro_f1_mean",
            "roc_auc_mean",
            "recall_mean",
            "specificity_mean",
            "brier_score_mean"
        ]
    ].to_string(
        index=False,
        float_format=lambda x: f"{x:.4f}"
    )
)

# Save JSON report
report = {
    "experiment": "Shared Feature Experiment",
    "cross_validation": "5-fold x 5-repeat Stratified CV",
    "threshold": THRESHOLD,
    "configurations": CONFIGURATIONS,
    "summary": summary_df.to_dict(orient="records")
}

json_path = REPORT_DIR / "shared_feature_experiment.json"

with open(json_path, "w", encoding="utf-8") as f:
    json.dump(report, f, indent=4)

print("\nEXPERIMENT COMPLETE")
print("Fold results:", fold_path)
print("Summary:", summary_path)
print("JSON:", json_path)
print("Original model was not modified.")

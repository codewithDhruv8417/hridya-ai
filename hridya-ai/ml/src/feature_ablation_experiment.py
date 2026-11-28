
from pathlib import Path
import json

import joblib
import numpy as np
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

# ============================================================
# PATHS
# ============================================================

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml" / "datasets" / "depression_risk_selected_features.csv"
MODEL_PATH = ROOT / "ml" / "models" / "hridya_screening_model.joblib"
REPORT_DIR = ROOT / "ml" / "reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# CONFIGURATION
# ============================================================

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

NUMERIC_FEATURES = [
    "Age",
    "Work/Study Hours",
    "Academic Pressure",
    "Work Pressure",
    "Study Satisfaction",
    "Job Satisfaction",
    "CGPA",
    "Financial Stress"
]

CATEGORICAL_FEATURES = [
    "Dietary Habits",
    "Sleep Duration",
    "Family History of Mental Illness",
    GROUP
]

ALL_FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

CONFIGURATIONS = {
    "Full": ALL_FEATURES,

    "No_Age": [
        feature for feature in ALL_FEATURES
        if feature != "Age"
    ],

    "Demographic_Only": [
        "Age",
        GROUP
    ],

    "Non_Demographic": [
        feature for feature in ALL_FEATURES
        if feature not in ["Age", GROUP]
    ]
}

THRESHOLD = 0.50

# ============================================================
# LOAD DATA
# ============================================================

print("Loading dataset and original model...")

df = pd.read_csv(DATA_PATH)
original_model = joblib.load(MODEL_PATH)

if TARGET not in df.columns:
    raise ValueError(f"Target column '{TARGET}' not found.")

missing = set(ALL_FEATURES + [TARGET]) - set(df.columns)

if missing:
    raise ValueError(f"Missing dataset columns: {missing}")

X = df[ALL_FEATURES].copy()
y = df[TARGET].astype(int)

if set(y.unique()) != {0, 1}:
    raise ValueError("Expected binary target labels 0 and 1.")

print("Dataset shape:", df.shape)
print("Class distribution:")
print(y.value_counts())

# ============================================================
# VERIFY ORIGINAL PREPROCESSING
# ============================================================

preprocessor = original_model.named_steps["preprocess"]

numeric_pipeline = preprocessor.named_transformers_["numeric"]
categorical_pipeline = preprocessor.named_transformers_["categorical"]

# ============================================================
# BUILD REDUCED MODEL
# ============================================================

def build_model(selected_features):

    selected_numeric = [
        col for col in NUMERIC_FEATURES
        if col in selected_features
    ]

    selected_categorical = [
        col for col in CATEGORICAL_FEATURES
        if col in selected_features
    ]

    transformers = []

    if selected_numeric:
        transformers.append(
            (
                "numeric",
                clone(numeric_pipeline),
                selected_numeric
            )
        )

    if selected_categorical:
        transformers.append(
            (
                "categorical",
                clone(categorical_pipeline),
                selected_categorical
            )
        )

    model = clone(original_model)

    model.set_params(
        preprocess__transformers=transformers
    )

    return model


# ============================================================
# CROSS-VALIDATION
# ============================================================

cv = RepeatedStratifiedKFold(
    n_splits=5,
    n_repeats=5,
    random_state=42
)

fold_results = []

print("\nStarting feature ablation experiment...\n")

for config_name, selected_features in CONFIGURATIONS.items():

    print(f"\n========== {config_name} ==========")
    print("Features:", selected_features)

    for fold_number, (train_idx, test_idx) in enumerate(
        cv.split(X, y), start=1
    ):

        X_train = X.iloc[train_idx][selected_features]
        X_test = X.iloc[test_idx][selected_features]

        y_train = y.iloc[train_idx]
        y_test = y.iloc[test_idx]

        model = build_model(selected_features)

        model.fit(X_train, y_train)

        probabilities = model.predict_proba(X_test)[:, 1]

        predictions = (
            probabilities >= THRESHOLD
        ).astype(int)

        tn, fp, fn, tp = confusion_matrix(
            y_test,
            predictions,
            labels=[0, 1]
        ).ravel()

        metrics = {
            "configuration": config_name,
            "fold": fold_number,
            "feature_count": len(selected_features),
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
            "specificity": (
                tn / (tn + fp) if (tn + fp) else 0
            ),
            "roc_auc": roc_auc_score(
                y_test, probabilities
            ),
            "brier_score": brier_score_loss(
                y_test, probabilities
            )
        }

        fold_results.append(metrics)

        if fold_number % 5 == 0:
            print(
                f"{config_name}: "
                f"{fold_number}/25 folds completed"
            )

# ============================================================
# SAVE FOLD RESULTS
# ============================================================

fold_df = pd.DataFrame(fold_results)

fold_path = REPORT_DIR / "feature_ablation_folds.csv"
fold_df.to_csv(fold_path, index=False)

# ============================================================
# SUMMARY
# ============================================================

metric_columns = [
    "accuracy",
    "balanced_accuracy",
    "macro_f1",
    "precision",
    "recall",
    "specificity",
    "roc_auc",
    "brier_score"
]

summary_rows = []

for config_name in CONFIGURATIONS:

    subset = fold_df[
        fold_df["configuration"] == config_name
    ]

    row = {
        "configuration": config_name,
        "feature_count": len(CONFIGURATIONS[config_name])
    }

    for metric in metric_columns:
        row[f"{metric}_mean"] = subset[metric].mean()
        row[f"{metric}_std"] = subset[metric].std()

    summary_rows.append(row)

summary_df = pd.DataFrame(summary_rows)

summary_path = REPORT_DIR / "feature_ablation_summary.csv"
summary_df.to_csv(summary_path, index=False)

# ============================================================
# PRINT RESULTS
# ============================================================

print("\n\n========== ABLATION SUMMARY ==========")

display_columns = [
    "configuration",
    "feature_count",
    "macro_f1_mean",
    "roc_auc_mean",
    "recall_mean",
    "specificity_mean",
    "brier_score_mean"
]

print(
    summary_df[display_columns].to_string(
        index=False,
        float_format=lambda x: f"{x:.4f}"
    )
)

# ============================================================
# COMPARISON AGAINST FULL MODEL
# ============================================================

full = summary_df[
    summary_df["configuration"] == "Full"
].iloc[0]

comparison_rows = []

for _, row in summary_df.iterrows():

    comparison_rows.append({
        "configuration": row["configuration"],
        "macro_f1_change_vs_full": (
            row["macro_f1_mean"] - full["macro_f1_mean"]
        ),
        "roc_auc_change_vs_full": (
            row["roc_auc_mean"] - full["roc_auc_mean"]
        ),
        "recall_change_vs_full": (
            row["recall_mean"] - full["recall_mean"]
        ),
        "brier_change_vs_full": (
            row["brier_score_mean"] - full["brier_score_mean"]
        )
    })

comparison_df = pd.DataFrame(comparison_rows)

comparison_path = REPORT_DIR / "feature_ablation_comparison.csv"
comparison_df.to_csv(comparison_path, index=False)

print("\n========== CHANGE VS FULL MODEL ==========")

print(
    comparison_df.to_string(
        index=False,
        float_format=lambda x: f"{x:.4f}"
    )
)

# ============================================================
# JSON REPORT
# ============================================================

report = {
    "experiment": "Feature Ablation Experiment",
    "cross_validation": "5-fold x 5-repeat Stratified CV",
    "threshold": THRESHOLD,
    "dataset_rows": len(df),
    "configurations": {
        name: features
        for name, features in CONFIGURATIONS.items()
    },
    "summary": summary_df.to_dict(orient="records"),
    "comparison_vs_full": comparison_df.to_dict(
        orient="records"
    )
}

json_path = REPORT_DIR / "feature_ablation_experiment.json"

with open(json_path, "w", encoding="utf-8") as file:
    json.dump(report, file, indent=4)

print("\n========== EXPERIMENT COMPLETE ==========")
print("Fold results:", fold_path)
print("Summary:", summary_path)
print("Comparison:", comparison_path)
print("JSON:", json_path)

print("\nOriginal saved model was not modified.")

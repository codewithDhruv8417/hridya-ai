
from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd

# =====================================================
# PATHS
# =====================================================

ROOT = Path(__file__).resolve().parents[2]

MODEL_PATH = ROOT / "ml/models/hridya_screening_model.joblib"
DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
REPORT_PATH = ROOT / "ml/reports/final_model_audit.json"

REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

TARGET = "Depression_Risk"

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
    "Working Professional or Student"
]

results = {}

def check(name, condition, details=""):
    results[name] = {
        "passed": bool(condition),
        "details": str(details)
    }

    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}")

    if details:
        print("       ", details)

# =====================================================
# 1. LOAD ARTIFACTS
# =====================================================

print("\n========== FINAL MODEL AUDIT ==========\n")

try:
    model = joblib.load(MODEL_PATH)
    df = pd.read_csv(DATA_PATH)

    check(
        "Model and dataset loading",
        True,
        f"Dataset rows: {len(df)}"
    )

except Exception as e:
    check("Model and dataset loading", False, repr(e))
    raise

# =====================================================
# 2. MODEL TYPE
# =====================================================

from sklearn.pipeline import Pipeline

check(
    "Model is sklearn Pipeline",
    isinstance(model, Pipeline),
    type(model).__name__
)

# =====================================================
# 3. FEATURE SCHEMA
# =====================================================

model_features = list(
    getattr(model, "feature_names_in_", [])
)

dataset_features = [
    col for col in EXPECTED_FEATURES
    if col in df.columns
]

check(
    "Model feature order",
    model_features == EXPECTED_FEATURES,
    f"Model features: {model_features}"
)

check(
    "Dataset feature availability",
    dataset_features == EXPECTED_FEATURES,
    f"Found {len(dataset_features)}/{len(EXPECTED_FEATURES)} features"
)

check(
    "Target excluded from model inputs",
    TARGET not in model_features,
    f"Target: {TARGET}"
)

# =====================================================
# 4. PREPROCESSING STRUCTURE
# =====================================================

try:
    preprocessor = model.named_steps["preprocess"]
    estimator = model.named_steps["model"]

    check(
        "Preprocessor exists",
        preprocessor is not None
    )

    check(
        "Logistic Regression estimator exists",
        estimator.__class__.__name__ == "LogisticRegression",
        estimator.__class__.__name__
    )

    check(
        "Probability prediction supported",
        hasattr(model, "predict_proba")
    )

except Exception as e:
    check("Preprocessing structure", False, repr(e))
    raise

# =====================================================
# 5. DATASET SANITY CHECKS
# =====================================================

X = df[EXPECTED_FEATURES].copy()

check(
    "Dataset has rows",
    len(X) > 0,
    f"{len(X)} rows"
)

check(
    "No infinite numeric values",
    not np.isinf(
        X.select_dtypes(include=np.number).to_numpy(
            dtype=float
        )
    ).any(),
    "Checked numerical columns"
)

check(
    "Expected target labels",
    set(df[TARGET].dropna().unique()) == {0, 1},
    str(df[TARGET].value_counts().to_dict())
)

check(
    "No completely empty feature",
    not X.isna().all().any(),
    "Checked all 12 features"
)

# =====================================================
# 6. BATCH PREDICTION TEST
# =====================================================

try:
    probabilities = model.predict_proba(X)[:, 1]
    predictions = model.predict(X)

    check(
        "Batch prediction",
        len(predictions) == len(X),
        f"Predictions generated: {len(predictions)}"
    )

    check(
        "Probability range",
        np.isfinite(probabilities).all()
        and (probabilities >= 0).all()
        and (probabilities <= 1).all(),
        f"Min: {probabilities.min():.6f}, "
        f"Max: {probabilities.max():.6f}"
    )

    check(
        "Prediction labels",
        set(np.unique(predictions)).issubset({0, 1}),
        str(np.unique(predictions).tolist())
    )

    check(
        "Prediction and probability consistency",
        np.array_equal(
            predictions,
            (probabilities >= 0.5).astype(int)
        ),
        "Compared against the model's default 0.50 threshold"
    )

    prediction_distribution = pd.Series(
        predictions
    ).value_counts().to_dict()

    print("\nPrediction distribution:", prediction_distribution)

except Exception as e:
    check("Batch prediction", False, repr(e))
    raise

# =====================================================
# 7. SINGLE USER INPUT TEST
# =====================================================

try:
    sample = X.iloc[[0]].copy()

    probability = float(
        model.predict_proba(sample)[0][1]
    )

    prediction = int(
        model.predict(sample)[0]
    )

    check(
        "Single-user prediction",
        prediction in [0, 1],
        f"Prediction: {prediction}, probability: {probability:.6f}"
    )

except Exception as e:
    check("Single-user prediction", False, repr(e))

# =====================================================
# 8. MISSING VALUE HANDLING TEST
# =====================================================

try:
    missing_sample = X.iloc[[0]].copy()

    missing_sample["Age"] = np.nan
    missing_sample["Dietary Habits"] = np.nan

    missing_probability = model.predict_proba(
        missing_sample
    )[0][1]

    check(
        "Missing value handling",
        np.isfinite(missing_probability)
        and 0 <= missing_probability <= 1,
        f"Probability: {missing_probability:.6f}"
    )

except Exception as e:
    check("Missing value handling", False, repr(e))

# =====================================================
# 9. GROUP-SPECIFIC STRUCTURAL MISSINGNESS TEST
# =====================================================

try:
    group_test_passed = True
    group_details = []

    groups = X[
        "Working Professional or Student"
    ].dropna().unique()

    for group in groups:
        sample = X[
            X["Working Professional or Student"] == group
        ].iloc[[0]]

        probability = model.predict_proba(sample)[0][1]

        valid = np.isfinite(probability) and 0 <= probability <= 1
        group_test_passed = group_test_passed and valid

        group_details.append(
            f"{group}: probability={probability:.6f}"
        )

    check(
        "Student/professional input compatibility",
        group_test_passed,
        "; ".join(group_details)
    )

except Exception as e:
    check(
        "Student/professional input compatibility",
        False,
        repr(e)
    )

# =====================================================
# 10. FINAL RESULT
# =====================================================

passed = sum(
    1 for item in results.values()
    if item["passed"]
)

failed = len(results) - passed

report = {
    "model_path": str(MODEL_PATH),
    "dataset_rows": len(df),
    "expected_features": EXPECTED_FEATURES,
    "checks_passed": passed,
    "checks_failed": failed,
    "status": "PASS" if failed == 0 else "NEEDS_ATTENTION",
    "checks": results
}

with open(REPORT_PATH, "w", encoding="utf-8") as f:
    json.dump(report, f, indent=4)

print("\n========== FINAL AUDIT RESULT ==========")
print(f"Passed: {passed}")
print(f"Failed: {failed}")
print("Status:", report["status"])
print("Report:", REPORT_PATH)

print("\nOriginal model was not modified.")

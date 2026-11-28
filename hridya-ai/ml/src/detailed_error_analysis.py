
from pathlib import Path
import json

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
AUDIT_PATH = ROOT / "ml/reports/false_prediction_rows.csv"
REPORT_DIR = ROOT / "ml/reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

# --------------------------------------------------
# 1. LOAD DATA
# --------------------------------------------------

data = pd.read_csv(DATA_PATH, low_memory=False)
audit = pd.read_csv(AUDIT_PATH)

data = data.reset_index(drop=True)
data["row_index"] = np.arange(len(data))

audit["row_index"] = pd.to_numeric(
    audit["row_index"], errors="raise"
).astype(int)

for col in [
    "actual",
    "false_positive_count",
    "false_negative_count",
    "prediction_count",
    "error_rate",
    "mean_probability",
    "mean_threshold"
]:
    audit[col] = pd.to_numeric(audit[col], errors="coerce")

if len(data) != len(audit):
    raise ValueError(
        f"Row mismatch: dataset={len(data)}, audit={len(audit)}"
    )

if audit["row_index"].duplicated().any():
    raise ValueError("Duplicate row_index found in audit.")

# --------------------------------------------------
# 2. JOIN AUDIT WITH ORIGINAL FEATURES
# --------------------------------------------------

merged = audit.merge(
    data,
    on="row_index",
    how="left",
    validate="one_to_one",
    suffixes=("_audit", "")
)

if merged[TARGET].isna().any():
    raise ValueError("Some original target values are missing.")

if not (
    merged["actual"].astype(int)
    == merged[TARGET].astype(int)
).all():
    raise ValueError(
        "Audit actual labels do not match original dataset."
    )

print("Dataset successfully joined.")
print("Rows:", len(merged))

# --------------------------------------------------
# 3. CLASSIFY ERROR TYPES
# --------------------------------------------------

def classify_error(row):

    if row["false_positive_count"] > 0:
        return "False Positive"

    if row["false_negative_count"] > 0:
        return "False Negative"

    return "Correct"

merged["error_type"] = merged.apply(
    classify_error, axis=1
)

merged["has_error"] = merged["error_type"] != "Correct"

# --------------------------------------------------
# 4. SAVE ERROR RECORDS
# --------------------------------------------------

error_rows = merged[merged["has_error"]].copy()

error_rows.to_csv(
    REPORT_DIR / "detailed_error_records.csv",
    index=False
)

# --------------------------------------------------
# 5. GROUP-WISE ERROR SUMMARY
# --------------------------------------------------

group_summary = []

for group_name, subset in merged.groupby(GROUP):

    group_summary.append({
        "group": group_name,
        "respondents": len(subset),
        "with_errors": int(subset["has_error"].sum()),
        "error_percentage": float(
            subset["has_error"].mean() * 100
        ),
        "false_positive_respondents": int(
            (subset["false_positive_count"] > 0).sum()
        ),
        "false_negative_respondents": int(
            (subset["false_negative_count"] > 0).sum()
        ),
        "repeated_errors_4_or_5": int(
            subset["audit_status"]
            .astype(str)
            .str.contains("repeated_error").sum()
        )
    })

group_summary_df = pd.DataFrame(group_summary)

group_summary_df.to_csv(
    REPORT_DIR / "detailed_error_group_summary.csv",
    index=False
)

print("\nGROUP ERROR SUMMARY")
print(group_summary_df.to_string(index=False))

# --------------------------------------------------
# 6. FEATURE COMPARISON
# --------------------------------------------------

feature_columns = [
    col for col in data.columns
    if col not in [TARGET, "row_index"]
]

comparison_rows = []

for group_name in merged[GROUP].dropna().unique():

    subset = merged[merged[GROUP] == group_name]

    comparisons = [
        (
            "False Positives vs True Negatives",
            subset[
                (subset[TARGET] == 0)
                & (subset["false_positive_count"] > 0)
            ],
            subset[
                (subset[TARGET] == 0)
                & (subset["false_positive_count"] == 0)
            ]
        ),
        (
            "False Negatives vs True Positives",
            subset[
                (subset[TARGET] == 1)
                & (subset["false_negative_count"] > 0)
            ],
            subset[
                (subset[TARGET] == 1)
                & (subset["false_negative_count"] == 0)
            ]
        )
    ]

    for comparison_name, error_group, correct_group in comparisons:

        for feature in feature_columns:

            error_values = error_group[feature]
            correct_values = correct_group[feature]

            error_numeric = pd.to_numeric(
                error_values, errors="coerce"
            )

            correct_numeric = pd.to_numeric(
                correct_values, errors="coerce"
            )

            # Numeric feature comparison
            if (
                error_numeric.notna().sum() > 0
                and correct_numeric.notna().sum() > 0
            ):

                comparison_rows.append({
                    "group": group_name,
                    "comparison": comparison_name,
                    "feature": feature,
                    "feature_type": "numeric",
                    "error_count": int(error_numeric.notna().sum()),
                    "correct_count": int(correct_numeric.notna().sum()),
                    "error_mean": float(error_numeric.mean()),
                    "correct_mean": float(correct_numeric.mean()),
                    "error_median": float(error_numeric.median()),
                    "correct_median": float(correct_numeric.median())
                })

            else:
                # Categorical feature comparison
                error_counts = (
                    error_values.fillna("Missing")
                    .astype(str)
                    .value_counts(normalize=True)
                )

                correct_counts = (
                    correct_values.fillna("Missing")
                    .astype(str)
                    .value_counts(normalize=True)
                )

                categories = set(error_counts.index) | set(
                    correct_counts.index
                )

                for category in categories:

                    comparison_rows.append({
                        "group": group_name,
                        "comparison": comparison_name,
                        "feature": feature,
                        "feature_type": "categorical",
                        "category": category,
                        "error_percentage": float(
                            error_counts.get(category, 0) * 100
                        ),
                        "correct_percentage": float(
                            correct_counts.get(category, 0) * 100
                        )
                    })

comparison_df = pd.DataFrame(comparison_rows)

comparison_df.to_csv(
    REPORT_DIR / "error_feature_comparisons.csv",
    index=False
)

# --------------------------------------------------
# 7. REPEATED ERROR RECORDS
# --------------------------------------------------

repeated = merged[
    merged["audit_status"].astype(str).str.contains(
        "repeated_error"
    )
].copy()

repeated.to_csv(
    REPORT_DIR / "repeated_error_records.csv",
    index=False
)

# --------------------------------------------------
# 8. SAVE REPORT
# --------------------------------------------------

report = {
    "source_rows": int(len(merged)),
    "unique_error_records": int(len(error_rows)),
    "repeated_error_records": int(len(repeated)),
    "group_summary": group_summary,
    "warning": (
        "Feature comparisons are descriptive associations. "
        "They do not establish causes or clinical validity. "
        "Repeated predictions are not independent observations."
    )
}

with open(
    REPORT_DIR / "detailed_error_analysis.json",
    "w",
    encoding="utf-8"
) as file:
    json.dump(report, file, indent=4)

print("\nEXPERIMENT COMPLETE")
print("Saved:")
print(" - detailed_error_records.csv")
print(" - detailed_error_group_summary.csv")
print(" - error_feature_comparisons.csv")
print(" - repeated_error_records.csv")
print(" - detailed_error_analysis.json")

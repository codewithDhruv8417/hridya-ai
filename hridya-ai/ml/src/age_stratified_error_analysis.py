
from pathlib import Path
import json

import pandas as pd
import numpy as np

# ==================================================
# 1. PATHS AND CONFIGURATION
# ==================================================

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
AUDIT_PATH = ROOT / "ml/reports/false_prediction_rows.csv"
REPORT_DIR = ROOT / "ml/reports"

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ==================================================
# 2. LOAD DATA
# ==================================================

print("Loading dataset and error audit...")

data = pd.read_csv(DATA_PATH, low_memory=False)
audit = pd.read_csv(AUDIT_PATH)

data = data.reset_index(drop=True)
data["row_index"] = np.arange(len(data))

# Convert audit columns to numeric
numeric_columns = [
    "row_index",
    "actual",
    "false_positive_count",
    "false_negative_count",
    "prediction_count",
    "error_rate",
    "mean_probability",
    "mean_threshold"
]

for col in numeric_columns:
    audit[col] = pd.to_numeric(
        audit[col], errors="raise"
    )

# ==================================================
# 3. VALIDATE AND JOIN
# ==================================================

if len(data) != len(audit):
    raise ValueError(
        f"Row mismatch: dataset={len(data)}, audit={len(audit)}"
    )

if audit["row_index"].duplicated().any():
    raise ValueError("Duplicate row_index found in audit.")

df = audit.merge(
    data,
    on="row_index",
    how="left",
    validate="one_to_one",
    suffixes=("_audit", "")
)

if df[TARGET].isna().any():
    raise ValueError("Missing target values after joining.")

if not (
    df["actual"].astype(int)
    == df[TARGET].astype(int)
).all():
    raise ValueError(
        "Audit actual labels do not match original dataset."
    )

print("Dataset successfully joined.")
print("Total respondents:", len(df))


# ==================================================
# 4. PREPARE AGE
# ==================================================

df["Age"] = pd.to_numeric(
    df["Age"], errors="coerce"
)

if df["Age"].isna().any():
    raise ValueError("Age contains missing or invalid values.")

print("\nAge range:")
print("Minimum:", df["Age"].min())
print("Maximum:", df["Age"].max())


# ==================================================
# 5. CREATE AGE GROUPS
# ==================================================

bins = [0, 24, 34, 44, 100]

labels = [
    "18-24",
    "25-34",
    "35-44",
    "45+"
]

df["age_band"] = pd.cut(
    df["Age"],
    bins=bins,
    labels=labels,
    right=True,
    include_lowest=True
)

if df["age_band"].isna().any():
    raise ValueError(
        "Some ages fall outside configured age bands."
    )


# ==================================================
# 6. IDENTIFY RESPONDENT ERROR STATUS
# ==================================================

df["has_false_positive"] = (
    df["false_positive_count"] > 0
)

df["has_false_negative"] = (
    df["false_negative_count"] > 0
)

df["has_error"] = (
    df["has_false_positive"]
    | df["has_false_negative"]
)


# ==================================================
# 7. AGE-WISE ERROR ANALYSIS
# ==================================================

results = []

for (group_name, age_band, actual), subset in df.groupby(
    [GROUP, "age_band", TARGET],
    observed=True
):

    total = len(subset)

    fp_respondents = int(
        subset["has_false_positive"].sum()
    )

    fn_respondents = int(
        subset["has_false_negative"].sum()
    )

    respondents_with_errors = int(
        subset["has_error"].sum()
    )

    results.append({

        "group": group_name,

        "age_band": str(age_band),

        "actual_label": int(actual),

        "respondents": total,

        "respondents_with_errors": respondents_with_errors,

        "false_positive_respondents": fp_respondents,

        "false_negative_respondents": fn_respondents,

        "false_positive_events": int(
            subset["false_positive_count"].sum()
        ),

        "false_negative_events": int(
            subset["false_negative_count"].sum()
        ),

        "respondent_error_percentage": round(
            respondents_with_errors / total * 100, 2
        ),

        "false_positive_percentage": round(
            fp_respondents / total * 100, 2
        ),

        "false_negative_percentage": round(
            fn_respondents / total * 100, 2
        )
    })


summary = pd.DataFrame(results)


# ==================================================
# 8. SAVE AGE-STRATIFIED ERROR SUMMARY
# ==================================================

summary_path = (
    REPORT_DIR / "age_stratified_error_summary.csv"
)

summary.to_csv(
    summary_path,
    index=False
)


# ==================================================
# 9. AGE DISTRIBUTION BY GROUP
# ==================================================

age_distribution = (
    df.groupby(
        [GROUP, "age_band"],
        observed=True
    )
    .agg(
        respondents=("row_index", "count"),
        mean_age=("Age", "mean"),
        median_age=("Age", "median")
    )
    .reset_index()
)

distribution_path = (
    REPORT_DIR / "age_distribution_by_group.csv"
)

age_distribution.to_csv(
    distribution_path,
    index=False
)


# ==================================================
# 10. OVERALL ERROR SUMMARY BY AGE
# ==================================================

overall_age_summary = (
    df.groupby(
        "age_band",
        observed=True
    )
    .agg(
        respondents=("row_index", "count"),
        respondents_with_errors=("has_error", "sum"),
        false_positive_respondents=(
            "has_false_positive", "sum"
        ),
        false_negative_respondents=(
            "has_false_negative", "sum"
        )
    )
    .reset_index()
)

overall_age_summary["error_percentage"] = (
    overall_age_summary["respondents_with_errors"]
    / overall_age_summary["respondents"] * 100
).round(2)

overall_path = (
    REPORT_DIR / "overall_age_error_summary.csv"
)

overall_age_summary.to_csv(
    overall_path,
    index=False
)


# ==================================================
# 11. SAVE JSON REPORT
# ==================================================

report = {

    "experiment": "Age-stratified error analysis",

    "source_rows": int(len(df)),

    "age_range": {
        "minimum": float(df["Age"].min()),
        "maximum": float(df["Age"].max())
    },

    "age_bands": labels,

    "group_summary": summary.to_dict(
        orient="records"
    ),

    "overall_age_summary": overall_age_summary.to_dict(
        orient="records"
    ),

    "warning": (
        "These are descriptive respondent-level error summaries. "
        "Repeated prediction events are not independent respondents. "
        "The findings do not establish causation or clinical validity."
    )
}

json_path = (
    REPORT_DIR / "age_stratified_error_analysis.json"
)

with open(
    json_path,
    "w",
    encoding="utf-8"
) as file:

    json.dump(
        report,
        file,
        indent=4
    )


# ==================================================
# 12. DISPLAY RESULTS
# ==================================================

print("\n========== AGE-STRATIFIED ERROR ANALYSIS ==========")

print("\nGROUP-WISE AGE ERROR SUMMARY")

print(
    summary.to_string(index=False)
)

print("\nAGE DISTRIBUTION BY GROUP")

print(
    age_distribution.to_string(index=False)
)

print("\nOVERALL AGE ERROR SUMMARY")

print(
    overall_age_summary.to_string(index=False)
)


# ==================================================
# 13. COMPLETION
# ==================================================

print("\n========== EXPERIMENT COMPLETE ==========")

print("Generated files:")

print(summary_path)
print(distribution_path)
print(overall_path)
print(json_path)

print("\nOriginal dataset and model were not modified.")

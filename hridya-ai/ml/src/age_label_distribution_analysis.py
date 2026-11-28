
from pathlib import Path
import pandas as pd
import numpy as np
import json
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
REPORT_DIR = ROOT / "ml/reports"

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

# Load dataset
df = pd.read_csv(DATA_PATH, low_memory=False)

df["Age"] = pd.to_numeric(df["Age"], errors="raise")
df[TARGET] = pd.to_numeric(df[TARGET], errors="raise").astype(int)

# Validate labels
if not set(df[TARGET].unique()).issubset({0, 1}):
    raise ValueError("Target must contain only 0 and 1.")

# Age groups
bins = [0, 24, 34, 44, 100]
labels = ["18-24", "25-34", "35-44", "45+"]

df["age_band"] = pd.cut(
    df["Age"],
    bins=bins,
    labels=labels,
    right=True,
    include_lowest=True
)

if df["age_band"].isna().any():
    raise ValueError("Some ages are outside configured age bands.")

# Wilson confidence interval
def wilson_interval(successes, total, confidence=0.95):

    if total == 0:
        return np.nan, np.nan

    z = norm.ppf(1 - (1 - confidence) / 2)
    p = successes / total

    denominator = 1 + z**2 / total

    center = (
        p + z**2 / (2 * total)
    ) / denominator

    margin = (
        z * np.sqrt(
            p * (1 - p) / total
            + z**2 / (4 * total**2)
        )
    ) / denominator

    return center - margin, center + margin


# Group-wise label prevalence
results = []

for (group, age_band), subset in df.groupby(
    [GROUP, "age_band"],
    observed=True
):

    total = len(subset)
    positive = int(subset[TARGET].sum())
    negative = total - positive

    rate = positive / total

    lower, upper = wilson_interval(
        positive, total
    )

    results.append({

        "group": group,
        "age_band": str(age_band),
        "respondents": total,
        "positive_labels": positive,
        "negative_labels": negative,
        "positive_rate": round(rate * 100, 2),
        "negative_rate": round(
            negative / total * 100, 2
        ),
        "ci_95_lower": round(lower * 100, 2),
        "ci_95_upper": round(upper * 100, 2)
    })


summary = pd.DataFrame(results)

# Save CSV
csv_path = (
    REPORT_DIR / "age_label_distribution.csv"
)

summary.to_csv(csv_path, index=False)

# Overall group prevalence
group_summary = (
    df.groupby(GROUP)
    .agg(
        respondents=(TARGET, "size"),
        positive_labels=(TARGET, "sum")
    )
    .reset_index()
)

group_summary["positive_rate"] = (
    group_summary["positive_labels"]
    / group_summary["respondents"] * 100
).round(2)

group_summary.to_csv(
    REPORT_DIR / "group_label_distribution.csv",
    index=False
)

# JSON report
report = {
    "dataset_rows": int(len(df)),
    "age_label_distribution": summary.to_dict(
        orient="records"
    ),
    "group_label_distribution": group_summary.to_dict(
        orient="records"
    ),
    "warning": (
        "These are survey-label prevalence estimates, "
        "not clinical prevalence estimates or diagnoses."
    )
}

json_path = (
    REPORT_DIR / "age_label_distribution.json"
)

with open(json_path, "w", encoding="utf-8") as f:
    json.dump(report, f, indent=4)

# Print
print("\nAGE-WISE LABEL DISTRIBUTION")
print(summary.to_string(index=False))

print("\nGROUP-WISE LABEL DISTRIBUTION")
print(group_summary.to_string(index=False))

print("\nSaved:", csv_path)
print("Saved:", json_path)

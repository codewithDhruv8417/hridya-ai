
from pathlib import Path
import json

import numpy as np
import pandas as pd

from scipy.stats import mannwhitneyu, chi2_contingency

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"
AUDIT_PATH = ROOT / "ml/reports/false_prediction_rows.csv"
REPORT_DIR = ROOT / "ml/reports"

TARGET = "Depression_Risk"
GROUP = "Working Professional or Student"

REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ==================================================
# STATISTICAL HELPERS
# ==================================================

def hedges_g(a, b):
    """Effect size for two independent numeric samples."""

    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)

    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]

    n1, n2 = len(a), len(b)

    if n1 < 2 or n2 < 2:
        return np.nan

    pooled_variance = (
        ((n1 - 1) * np.var(a, ddof=1))
        + ((n2 - 1) * np.var(b, ddof=1))
    ) / (n1 + n2 - 2)

    if pooled_variance <= 0:
        return 0.0

    d = (np.mean(a) - np.mean(b)) / np.sqrt(pooled_variance)

    correction = 1 - (3 / (4 * (n1 + n2) - 9))

    return float(correction * d)


def cramers_v(table):
    """Bias-uncorrected Cramer's V."""

    observed = np.asarray(table)

    if observed.size == 0:
        return np.nan

    n = observed.sum()
    rows, cols = observed.shape

    if n == 0 or min(rows - 1, cols - 1) <= 0:
        return np.nan

    chi2 = chi2_contingency(
        observed,
        correction=False
    )[0]

    return float(
        np.sqrt(chi2 / (n * min(rows - 1, cols - 1)))
    )


def benjamini_hochberg(p_values):
    """Benjamini-Hochberg adjusted p-values."""

    p = np.asarray(p_values, dtype=float)
    adjusted = np.full(len(p), np.nan)

    valid = np.isfinite(p)

    if not valid.any():
        return adjusted

    valid_p = p[valid]
    order = np.argsort(valid_p)

    ranked = valid_p[order]
    m = len(ranked)

    adjusted_sorted = ranked * m / np.arange(1, m + 1)
    adjusted_sorted = np.minimum.accumulate(
        adjusted_sorted[::-1]
    )[::-1]

    adjusted_valid = np.empty(m)
    adjusted_valid[order] = np.minimum(adjusted_sorted, 1.0)

    adjusted[valid] = adjusted_valid

    return adjusted


# ==================================================
# LOAD AND VALIDATE
# ==================================================

print("Loading data...")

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
    "false_negative_count"
]:
    audit[col] = pd.to_numeric(
        audit[col], errors="raise"
    )

merged = audit.merge(
    data,
    on="row_index",
    how="left",
    validate="one_to_one",
    suffixes=("_audit", "")
)

if len(merged) != len(data):
    raise ValueError("Dataset and audit row counts do not match.")

if not (
    merged["actual"].astype(int)
    == merged[TARGET].astype(int)
).all():
    raise ValueError("Audit labels do not match original labels.")


# ==================================================
# DEFINE COMPARISONS
# ==================================================

feature_columns = [
    col for col in data.columns
    if col not in [TARGET, "row_index", GROUP]
]

comparisons = []

for group_name, group_data in merged.groupby(GROUP):

    # False positives versus true negatives
    comparisons.append((
        group_name,
        "False Positives vs True Negatives",
        group_data[
            (group_data[TARGET] == 0)
            & (group_data["false_positive_count"] > 0)
        ],
        group_data[
            (group_data[TARGET] == 0)
            & (group_data["false_positive_count"] == 0)
        ]
    ))

    # False negatives versus true positives
    comparisons.append((
        group_name,
        "False Negatives vs True Positives",
        group_data[
            (group_data[TARGET] == 1)
            & (group_data["false_negative_count"] > 0)
        ],
        group_data[
            (group_data[TARGET] == 1)
            & (group_data["false_negative_count"] == 0)
        ]
    ))


# ==================================================
# RUN FEATURE TESTS
# ==================================================

results = []

for group_name, comparison_name, error_data, correct_data in comparisons:

    print(
        f"\nAnalyzing: {group_name} | {comparison_name}"
    )

    for feature in feature_columns:

        error_values = error_data[feature]
        correct_values = correct_data[feature]

        # ------------------------------------------
        # NUMERIC FEATURES
        # ------------------------------------------

        if pd.api.types.is_numeric_dtype(data[feature]):

            a = pd.to_numeric(
                error_values, errors="coerce"
            ).dropna().to_numpy()

            b = pd.to_numeric(
                correct_values, errors="coerce"
            ).dropna().to_numpy()

            if len(a) < 2 or len(b) < 2:
                continue

            try:
                p_value = mannwhitneyu(
                    a, b, alternative="two-sided"
                ).pvalue
            except ValueError:
                p_value = np.nan

            effect = hedges_g(a, b)

            results.append({
                "group": group_name,
                "comparison": comparison_name,
                "feature": feature,
                "feature_type": "numeric",
                "error_n": len(a),
                "correct_n": len(b),
                "error_mean": float(np.mean(a)),
                "correct_mean": float(np.mean(b)),
                "error_median": float(np.median(a)),
                "correct_median": float(np.median(b)),
                "effect_size": effect,
                "effect_measure": "Hedges_g",
                "p_value": float(p_value)
                if np.isfinite(p_value) else np.nan
            })

        # ------------------------------------------
        # CATEGORICAL FEATURES
        # ------------------------------------------

        else:

            a = error_values.astype("string").fillna(
                "Missing"
            )

            b = correct_values.astype("string").fillna(
                "Missing"
            )

            combined = pd.concat([a, b])

            categories = combined.unique()

            if len(categories) < 2:
                continue

            error_counts = (
                a.value_counts()
                .reindex(categories, fill_value=0)
            )

            correct_counts = (
                b.value_counts()
                .reindex(categories, fill_value=0)
            )

            table = np.vstack([
                error_counts.to_numpy(),
                correct_counts.to_numpy()
            ])

            # Remove categories absent in both groups
            table = table[:, table.sum(axis=0) > 0]

            if table.shape[1] < 2:
                continue

            try:
                chi2, p_value, _, expected = chi2_contingency(
                    table,
                    correction=False
                )

                effect = cramers_v(table)

            except ValueError:
                p_value = np.nan
                effect = np.nan

            results.append({
                "group": group_name,
                "comparison": comparison_name,
                "feature": feature,
                "feature_type": "categorical",
                "error_n": int(len(a)),
                "correct_n": int(len(b)),
                "effect_size": effect,
                "effect_measure": "Cramers_V",
                "p_value": float(p_value)
                if np.isfinite(p_value) else np.nan,
                "minimum_expected_count": float(
                    expected.min()
                ) if "expected" in locals() else np.nan
            })


# ==================================================
# MULTIPLE TESTING CORRECTION
# ==================================================

results_df = pd.DataFrame(results)

if results_df.empty:
    raise RuntimeError("No valid statistical comparisons generated.")

results_df["adjusted_p_value"] = np.nan

for _, indices in results_df.groupby(
    ["group", "comparison"]
).groups.items():

    results_df.loc[
        indices, "adjusted_p_value"
    ] = benjamini_hochberg(
        results_df.loc[indices, "p_value"].to_numpy()
    )

results_df["significant_after_bh"] = (
    results_df["adjusted_p_value"] < 0.05
)


# ==================================================
# SAVE RESULTS
# ==================================================

output_path = (
    REPORT_DIR / "statistical_error_analysis.csv"
)

results_df.to_csv(output_path, index=False)

summary = {
    "total_tests": int(len(results_df)),
    "significant_tests_after_bh": int(
        results_df["significant_after_bh"].sum()
    ),
    "groups": {}
}

for (group_name, comparison_name), subset in results_df.groupby(
    ["group", "comparison"]
):

    significant = subset[
        subset["significant_after_bh"]
    ].sort_values("adjusted_p_value")

    key = f"{group_name} | {comparison_name}"

    summary["groups"][key] = {
        "tests": int(len(subset)),
        "significant_after_bh": int(len(significant)),
        "top_features": significant[
            [
                "feature",
                "effect_measure",
                "effect_size",
                "p_value",
                "adjusted_p_value"
            ]
        ].head(10).to_dict(orient="records")
    }

json_path = (
    REPORT_DIR / "statistical_error_analysis.json"
)

with open(json_path, "w", encoding="utf-8") as file:
    json.dump(summary, file, indent=4)

# ==================================================
# DISPLAY TOP RESULTS
# ==================================================

print("\n========== STATISTICAL ERROR ANALYSIS ==========")

for key, values in summary["groups"].items():

    print(f"\n{key}")
    print("Tests:", values["tests"])
    print(
        "Significant after BH:",
        values["significant_after_bh"]
    )

    for item in values["top_features"]:

        print(
            f"{item['feature']}: "
            f"effect={item['effect_size']:.4f}, "
            f"adjusted_p={item['adjusted_p_value']:.6f}"
        )

print("\nSaved:", output_path)
print("Saved:", json_path)
print("\nAnalysis completed.")

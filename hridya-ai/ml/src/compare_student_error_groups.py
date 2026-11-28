"""
Statistical comparison of student false positives vs stable true negatives.

Input:
  ml/reports/student_oof_predictions.csv

Groups:
  False positive: target == 0 and positive prediction frequency >= 0.60
  True negative:  target == 0 and positive prediction frequency < 0.60

Outputs:
  ml/reports/student_error_group_comparison.json

This is exploratory analysis, not causal or clinical evidence.
"""

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu, chi2_contingency

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
INPUT_PATH = ROOT / "ml" / "reports" / "student_oof_predictions.csv"
OUTPUT_PATH = ROOT / "ml" / "reports" / "student_error_group_comparison.json"

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"
PREDICTION_FREQUENCY = "OOF_Positive_Prediction_Frequency"


def benjamini_hochberg(p_values):
    """Return Benjamini-Hochberg adjusted p-values in original order."""
    p_values = np.asarray(p_values, dtype=float)
    n = len(p_values)
    order = np.argsort(p_values)
    ranked = p_values[order]
    adjusted = np.empty(n, dtype=float)

    running_min = 1.0
    for i in range(n - 1, -1, -1):
        rank = i + 1
        running_min = min(running_min, ranked[i] * n / rank)
        adjusted[order[i]] = min(running_min, 1.0)

    return adjusted.tolist()


def numeric_effect_size(fp_values, tn_values):
    """Hedges' g, with pooled standard deviation."""
    fp_values = np.asarray(fp_values, dtype=float)
    tn_values = np.asarray(tn_values, dtype=float)

    n1, n2 = len(fp_values), len(tn_values)
    if n1 < 2 or n2 < 2:
        return None

    var1 = np.var(fp_values, ddof=1)
    var2 = np.var(tn_values, ddof=1)
    pooled_var = ((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2)

    if pooled_var <= 0:
        return 0.0

    pooled_sd = np.sqrt(pooled_var)
    cohen_d = (np.mean(fp_values) - np.mean(tn_values)) / pooled_sd

    # Small-sample correction.
    correction = 1 - (3 / (4 * (n1 + n2) - 9))
    return float(correction * cohen_d)


def cramers_v(contingency):
    chi2 = chi2_contingency(contingency, correction=False)[0]
    n = contingency.to_numpy().sum()
    rows, cols = contingency.shape
    denominator = n * min(rows - 1, cols - 1)
    return float(np.sqrt(chi2 / denominator)) if denominator > 0 else 0.0


def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Input not found: {INPUT_PATH}\n"
            "Run analyze_student_false_positives.py first."
        )

    data = pd.read_csv(INPUT_PATH)

    required = [TARGET, GROUP_COLUMN, PREDICTION_FREQUENCY]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    students = data[
        data[GROUP_COLUMN].astype(str).str.contains("student", case=False, na=False)
    ].copy()

    # Compare only actual negative-label students.
    students = students[students[TARGET].astype(int) == 0].copy()

    students["Error_Group"] = np.where(
        students[PREDICTION_FREQUENCY] >= 0.60,
        "False Positive",
        "True Negative",
    )

    fp = students[students["Error_Group"] == "False Positive"]
    tn = students[students["Error_Group"] == "True Negative"]

    if len(fp) < 2 or len(tn) < 2:
        raise ValueError("Not enough records in both comparison groups.")

    excluded = {
        TARGET,
        GROUP_COLUMN,
        "OOF_Mean_Calibrated_Probability",
        PREDICTION_FREQUENCY,
        "OOF_Mean_Selected_Threshold",
        "OOF_Repeated_False_Positive",
        "Error_Group",
    }
    feature_columns = [column for column in students.columns if column not in excluded]

    numeric_results = {}
    categorical_results = {}
    p_value_locations = []

    for column in feature_columns:
        combined_numeric = pd.to_numeric(students[column], errors="coerce")
        is_numeric = (
            pd.api.types.is_numeric_dtype(students[column])
            or combined_numeric.notna().sum() > 0
            and combined_numeric.notna().mean() > 0.90
        )

        if is_numeric:
            fp_values = pd.to_numeric(fp[column], errors="coerce").dropna()
            tn_values = pd.to_numeric(tn[column], errors="coerce").dropna()

            if len(fp_values) < 2 or len(tn_values) < 2:
                continue

            test = mannwhitneyu(fp_values, tn_values, alternative="two-sided")
            p_value = float(test.pvalue)

            numeric_results[column] = {
                "false_positive_n": int(len(fp_values)),
                "true_negative_n": int(len(tn_values)),
                "false_positive_mean": float(fp_values.mean()),
                "true_negative_mean": float(tn_values.mean()),
                "false_positive_median": float(fp_values.median()),
                "true_negative_median": float(tn_values.median()),
                "hedges_g": numeric_effect_size(fp_values, tn_values),
                "mann_whitney_p_value": p_value,
            }
            p_value_locations.append(("numeric", column, p_value))

        else:
            fp_values = fp[column].fillna("<MISSING>").astype(str)
            tn_values = tn[column].fillna("<MISSING>").astype(str)

            categories = sorted(set(fp_values) | set(tn_values))
            contingency = pd.DataFrame(
                {
                    "False Positive": [
                        int((fp_values == category).sum()) for category in categories
                    ],
                    "True Negative": [
                        int((tn_values == category).sum()) for category in categories
                    ],
                },
                index=categories,
            )

            # Skip categories with no variation.
            if contingency.shape[0] < 2:
                continue

            chi2, p_value, dof, expected = chi2_contingency(
                contingency, correction=False
            )
            p_value = float(p_value)

            fp_percentages = (
                contingency["False Positive"] / len(fp) * 100
            ).round(2).to_dict()
            tn_percentages = (
                contingency["True Negative"] / len(tn) * 100
            ).round(2).to_dict()

            categorical_results[column] = {
                "category_counts": {
                    str(category): {
                        "false_positive_count": int(contingency.loc[category, "False Positive"]),
                        "true_negative_count": int(contingency.loc[category, "True Negative"]),
                        "false_positive_percent": float(fp_percentages[category]),
                        "true_negative_percent": float(tn_percentages[category]),
                    }
                    for category in categories
                },
                "chi_square": float(chi2),
                "degrees_of_freedom": int(dof),
                "cramers_v": cramers_v(contingency),
                "chi_square_p_value": p_value,
                "small_expected_cell_warning": bool((expected < 5).any()),
            }
            p_value_locations.append(("categorical", column, p_value))

    adjusted = benjamini_hochberg([item[2] for item in p_value_locations])
    for (kind, column, _), adjusted_p in zip(p_value_locations, adjusted):
        target = numeric_results if kind == "numeric" else categorical_results
        target[column]["adjusted_p_value_bh"] = float(adjusted_p)

    report = {
        "experiment": "Student false-positive vs true-negative feature comparison",
        "input_file": str(INPUT_PATH),
        "group_definition": {
            "false_positive": "target == 0 and OOF positive prediction frequency >= 0.60",
            "true_negative": "target == 0 and OOF positive prediction frequency < 0.60",
        },
        "sample_sizes": {
            "false_positives": int(len(fp)),
            "true_negatives": int(len(tn)),
        },
        "numeric_feature_comparisons": numeric_results,
        "categorical_feature_comparisons": categorical_results,
        "statistical_notes": [
            "Mann-Whitney U tests compare numeric feature distributions.",
            "Hedges' g is a standardized mean difference; its sign is FP minus TN.",
            "Chi-square tests compare categorical distributions; Cramer's V is an effect size.",
            "Benjamini-Hochberg correction is applied across all feature-level tests.",
            "Exploratory associations do not establish causality, clinical meaning, or model feature importance.",
            "Small expected cell counts make chi-square p-values less reliable.",
        ],
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("STUDENT ERROR-GROUP COMPARISON")
    print(f"False positives: {len(fp)}")
    print(f"True negatives: {len(tn)}")

    print("\nNUMERIC FEATURES (FP vs TN)")
    for column, result in numeric_results.items():
        print(
            f"{column}: mean {result['false_positive_mean']:.3f} vs "
            f"{result['true_negative_mean']:.3f}; "
            f"Hedges g={result['hedges_g']:.3f}; "
            f"p={result['mann_whitney_p_value']:.4g}; "
            f"BH-adjusted p={result['adjusted_p_value_bh']:.4g}"
        )

    print("\nCATEGORICAL FEATURES")
    for column, result in categorical_results.items():
        print(
            f"{column}: Cramer's V={result['cramers_v']:.3f}; "
            f"p={result['chi_square_p_value']:.4g}; "
            f"BH-adjusted p={result['adjusted_p_value_bh']:.4g}; "
            f"small expected cell={result['small_expected_cell_warning']}"
        )
        for category, counts in result["category_counts"].items():
            print(
                f"  {category}: FP {counts['false_positive_percent']:.1f}% "
                f"vs TN {counts['true_negative_percent']:.1f}%"
            )

    print(f"\nReport saved to: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

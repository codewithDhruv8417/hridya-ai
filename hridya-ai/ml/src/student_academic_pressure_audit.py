"""
Student Academic Pressure vs dataset-label audit.

This is a descriptive data audit, not model training.
It reports sample counts and positive-label rates by academic pressure level.
Wilson 95% confidence intervals are included to show uncertainty.

No model or dataset is modified.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "ml" / "datasets" / "depression_risk_selected_features.csv"
REPORT_PATH = ROOT / "ml" / "reports" / "student_academic_pressure_label_audit.json"

TARGET = "Depression_Risk"
GROUP_COLUMN = "Working Professional or Student"
FEATURE = "Academic Pressure"


def wilson_interval(successes, total, z=1.96):
    if total == 0:
        return None, None

    p = successes / total
    denominator = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denominator
    margin = (
        z
        * np.sqrt(
            (p * (1 - p) / total)
            + (z**2 / (4 * total**2))
        )
        / denominator
    )

    return float(max(0, center - margin)), float(min(1, center + margin))


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")

    data = pd.read_csv(DATA_PATH)

    required = [TARGET, GROUP_COLUMN, FEATURE]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"Missing columns: {missing}")

    students = data[
        data[GROUP_COLUMN].astype(str).str.contains(
            "student", case=False, na=False
        )
    ].copy()

    students[TARGET] = pd.to_numeric(students[TARGET], errors="coerce")
    students[FEATURE] = pd.to_numeric(students[FEATURE], errors="coerce")

    students = students.dropna(subset=[TARGET, FEATURE])
    students[TARGET] = students[TARGET].astype(int)

    rows = []
    for level in sorted(students[FEATURE].unique()):
        subset = students[students[FEATURE] == level]
        total = len(subset)
        positives = int((subset[TARGET] == 1).sum())
        negatives = int((subset[TARGET] == 0).sum())
        rate = positives / total if total else 0.0
        low, high = wilson_interval(positives, total)

        rows.append({
            "academic_pressure": float(level),
            "total_students": int(total),
            "negative_labels": negatives,
            "positive_labels": positives,
            "positive_label_rate": float(rate),
            "positive_rate_ci_95_low": low,
            "positive_rate_ci_95_high": high,
        })

    overall_total = len(students)
    overall_positive = int((students[TARGET] == 1).sum())
    overall_rate = (
        overall_positive / overall_total if overall_total else 0.0
    )
    overall_low, overall_high = wilson_interval(
        overall_positive, overall_total
    )

    report = {
        "experiment": "Student Academic Pressure vs dataset-label audit",
        "source_file": str(DATA_PATH),
        "student_sample_size": int(overall_total),
        "student_positive_labels": overall_positive,
        "student_negative_labels": int(
            (students[TARGET] == 0).sum()
        ),
        "overall_positive_label_rate": float(overall_rate),
        "overall_positive_rate_ci_95": {
            "low": overall_low,
            "high": overall_high,
        },
        "by_academic_pressure": rows,
        "warning": (
            "These are descriptive associations with dataset labels. "
            "They do not establish causality, clinical risk, or label correctness. "
            "Confidence intervals do not account for dataset sampling bias."
        ),
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("STUDENT ACADEMIC PRESSURE LABEL AUDIT")
    print(f"Students with usable values: {overall_total}")
    print(f"Overall positive label rate: {overall_rate:.3f}")
    print(
        f"Overall 95% Wilson CI: "
        f"{overall_low:.3f} to {overall_high:.3f}"
    )

    print("\nBY ACADEMIC PRESSURE")
    for row in rows:
        print(
            f"Pressure {row['academic_pressure']:g}: "
            f"n={row['total_students']}, "
            f"positive={row['positive_labels']}, "
            f"negative={row['negative_labels']}, "
            f"positive rate={row['positive_label_rate']:.3f}, "
            f"95% CI="
            f"{row['positive_rate_ci_95_low']:.3f}-"
            f"{row['positive_rate_ci_95_high']:.3f}"
        )

    print(f"\nReport saved to: {REPORT_PATH}")
    print("Dataset and model were not modified.")


if __name__ == "__main__":
    main()

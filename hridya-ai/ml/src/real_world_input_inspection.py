
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = ROOT / "ml/datasets/depression_risk_selected_features.csv"

df = pd.read_csv(DATA_PATH)

features = [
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

print("\n========== NUMERIC FEATURE RANGES ==========\n")

for col in features:
    if pd.api.types.is_numeric_dtype(df[col]):
        print(f"\n{col}")
        print("Minimum:", df[col].min())
        print("Maximum:", df[col].max())
        print("Median:", df[col].median())
        print("Missing:", df[col].isna().sum())

print("\n========== CATEGORICAL VALUES ==========\n")

for col in features:
    if not pd.api.types.is_numeric_dtype(df[col]):
        print(f"\n{col}")
        print(df[col].value_counts(dropna=False).to_string())

print("\n========== GROUP-WISE MISSINGNESS ==========\n")

for group, subset in df.groupby(
    "Working Professional or Student",
    dropna=False
):
    print(f"\nGroup: {group}")

    for col in features:
        print(f"{col}: {subset[col].isna().sum()} missing")

print("\nInspection complete.")

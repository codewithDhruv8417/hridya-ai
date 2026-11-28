
import pandas as pd

DATA_PATH = "ml/datasets/depression_risk_selected_features.csv"

df = pd.read_csv(DATA_PATH)

target = "Depression_Risk"
group_col = "Working Professional or Student"

print("\n===== OVERALL LABEL DISTRIBUTION =====")
print(df[target].value_counts(normalize=True).round(3))

print("\n===== NUMERIC FEATURE AUDIT =====")

numeric_features = [
    "Age",
    "Work/Study Hours",
    "Academic Pressure",
    "Work Pressure",
    "Study Satisfaction",
    "Job Satisfaction",
    "CGPA",
    "Financial Stress"
]

for feature in numeric_features:
    if feature not in df.columns:
        continue

    print(f"\n{feature}")
    print(
        df.groupby(feature, dropna=False)[target]
        .agg(["count", "mean"])
        .round(3)
    )

print("\n===== CATEGORICAL FEATURE AUDIT =====")

categorical_features = [
    "Dietary Habits",
    "Sleep Duration",
    "Family History of Mental Illness",
    group_col
]

for feature in categorical_features:
    if feature not in df.columns:
        continue

    print(f"\n{feature}")
    print(
        df.groupby(feature, dropna=False)[target]
        .agg(["count", "mean"])
        .round(3)
    )

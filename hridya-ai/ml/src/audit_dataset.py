"""Inspect raw Hridya AI datasets before combining or training them.

Run from the repository's inner project directory:
    python ml/src/audit_dataset.py
"""
from pathlib import Path
import pandas as pd

DATA_DIR = Path("ml/datasets")
TARGET = "Depression"


def main():
    if not DATA_DIR.exists():
        raise FileNotFoundError(
            f"{DATA_DIR} does not exist. Run ml/src/download_data.py first."
        )

    csv_files = sorted(
        p for p in DATA_DIR.glob("*.csv")
        if not p.name.startswith("cleaned_")
    )
    if not csv_files:
        raise FileNotFoundError(f"No raw CSV files found in {DATA_DIR}.")

    for path in csv_files:
        print("\n" + "=" * 80)
        print(f"DATASET: {path.name}")
        df = pd.read_csv(path, low_memory=False)
        print(f"Shape: {df.shape}")
        print(f"Columns ({len(df.columns)}): {list(df.columns)}")

        if TARGET not in df.columns:
            print(f"ERROR: target column {TARGET!r} is missing.")
            continue

        target = df[TARGET].astype("string").str.strip()
        print("\nTarget value counts (including missing):")
        print(target.value_counts(dropna=False).to_string())
        print("\nUnique target labels:")
        print(sorted(target.dropna().unique().tolist(), key=str))

        print("\nMissing values in target:", int(target.isna().sum()))
        print("Duplicate rows:", int(df.duplicated().sum()))

    print("\n" + "=" * 80)
    print("IMPORTANT:")
    print("- Do not combine datasets until you verify their target labels mean the same thing.")
    print("- If target labels differ, document and explicitly map their meaning first.")
    print("- Share this output before training if a dataset has more than two target labels.")


if __name__ == "__main__":
    main()

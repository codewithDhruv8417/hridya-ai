
from pathlib import Path
import joblib

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "ml" / "models" / "hridya_screening_model.joblib"

print("Loading original model...")
model = joblib.load(MODEL_PATH)

print("\n========== MODEL TYPE ==========")
print(type(model))

print("\n========== MODEL STRUCTURE ==========")
print(model)

if hasattr(model, "steps"):
    print("\n========== PIPELINE STEPS ==========")
    for name, step in model.steps:
        print(f"\nStep: {name}")
        print("Type:", type(step))
        if hasattr(step, "transformers"):
            print("Transformers:")
            for transformer in step.transformers:
                print(transformer)
        if hasattr(step, "get_params"):
            print("Parameters:", step.get_params(deep=False))

print("\n========== FEATURE INFORMATION ==========")
if hasattr(model, "feature_names_in_"):
    print("Input features:", list(model.feature_names_in_))

print("\nInspection complete. Original model was not modified.")


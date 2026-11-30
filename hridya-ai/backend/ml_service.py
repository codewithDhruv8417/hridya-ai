"""
Hridya AI custom 12-feature model service.

Role-specific values are None when they are not applicable, matching the
missing-value pattern in the supplied depression_risk_selected_features.csv.
"""
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "ml" / "models" / "hridya_screening_model.joblib"

EXPECTED_FEATURES = [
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
    "Working Professional or Student",
]

CATEGORIES = {
    "Dietary Habits": {"Healthy", "Moderate", "Unhealthy"},
    "Sleep Duration": {
        "Less than 5 hours", "5-6 hours", "7-8 hours", "More than 8 hours"
    },
    "Family History of Mental Illness": {"Yes", "No"},
    "Working Professional or Student": {"Student", "Working Professional"},
}

NUMERIC_RANGES = {
    "Age": (18, 60),
    "Work/Study Hours": (0, 12),
    "Academic Pressure": (1, 5),
    "Work Pressure": (1, 5),
    "Study Satisfaction": (1, 5),
    "Job Satisfaction": (1, 5),
    "CGPA": (0, 10),
    "Financial Stress": (1, 5),
}

ROLE_FIELDS = {
    "Student": {
        "required": ["Academic Pressure", "Study Satisfaction", "CGPA"],
        "not_applicable": ["Work Pressure", "Job Satisfaction"],
    },
    "Working Professional": {
        "required": ["Work Pressure", "Job Satisfaction"],
        "not_applicable": ["Academic Pressure", "Study Satisfaction", "CGPA"],
    },
}


class MLModelService:
    def __init__(self) -> None:
        self.model = None
        self.load_error = None
        self.load_model()

    def load_model(self) -> None:
        if not MODEL_PATH.exists():
            self.load_error = f"Model file not found: {MODEL_PATH}"
            print(self.load_error)
            return

        try:
            loaded = joblib.load(MODEL_PATH)
            model_features = getattr(loaded, "feature_names_in_", None)

            if model_features is not None and list(model_features) != EXPECTED_FEATURES:
                raise ValueError(
                    "Model feature schema does not match the current 12-feature "
                    f"schema. Found: {list(model_features)}"
                )

            if not hasattr(loaded, "predict") or not hasattr(loaded, "predict_proba"):
                raise ValueError("Model artifact must support predict() and predict_proba().")

            self.model = loaded
            self.load_error = None
            print(f"Custom 12-feature ML model loaded from: {MODEL_PATH}")

        except Exception as error:
            self.model = None
            self.load_error = str(error)
            print(f"Failed to load custom ML model: {error}")

    @staticmethod
    def _is_missing(value: Any) -> bool:
        return value is None or (isinstance(value, str) and not value.strip())

    def missing_features(self, answers: dict) -> list[str]:
        role = answers.get("Working Professional or Student")
        if role not in ROLE_FIELDS:
            return ["Working Professional or Student"]

        required = [
            "Age",
            "Work/Study Hours",
            "Financial Stress",
            "Dietary Habits",
            "Sleep Duration",
            "Family History of Mental Illness",
        ] + ROLE_FIELDS[role]["required"]

        return [name for name in required if self._is_missing(answers.get(name))]

    def _validate_and_build_frame(self, answers: dict) -> pd.DataFrame:
        if not isinstance(answers, dict):
            raise ValueError("Input features must be supplied as a dictionary.")

        unknown = set(answers) - set(EXPECTED_FEATURES)
        if unknown:
            raise ValueError(f"Unexpected feature names: {sorted(unknown)}")

        missing = self.missing_features(answers)
        if missing:
            raise ValueError("Missing required features: " + ", ".join(missing))

        role = answers["Working Professional or Student"]
        normalized = {}

        for feature in EXPECTED_FEATURES:
            value = answers.get(feature)

            if feature in ROLE_FIELDS[role]["not_applicable"]:
                normalized[feature] = None
                continue

            if feature in NUMERIC_RANGES:
                if value is None:
                    normalized[feature] = None
                    continue
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    raise ValueError(f"{feature} must be numeric.")

                low, high = NUMERIC_RANGES[feature]
                if not low <= number <= high:
                    raise ValueError(f"{feature} must be between {low} and {high}.")
                normalized[feature] = number
                continue

            allowed = CATEGORIES.get(feature)
            if allowed is not None:
                if not isinstance(value, str) or value not in allowed:
                    raise ValueError(
                        f"{feature} must be one of: {', '.join(sorted(allowed))}."
                    )
                normalized[feature] = value
                continue

            normalized[feature] = value

        return pd.DataFrame(
            [[normalized[name] for name in EXPECTED_FEATURES]],
            columns=EXPECTED_FEATURES,
        )

    def predict(self, answers: dict) -> dict:
        if self.model is None:
            raise RuntimeError(self.load_error or "ML model is not loaded.")

        input_df = self._validate_and_build_frame(answers)
        prediction = int(self.model.predict(input_df)[0])
        probabilities = self.model.predict_proba(input_df)[0]
        classes = list(self.model.classes_)

        if 1 not in classes:
            raise RuntimeError("Loaded model does not contain target class 1.")

        probability = float(probabilities[classes.index(1)])
        return {
            "prediction": prediction,
            "risk_probability": probability,
        }


ml_service = MLModelService()

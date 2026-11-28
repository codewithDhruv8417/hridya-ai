
from pathlib import Path
import joblib
import pandas as pd
import numpy as np
from datetime import datetime

# =====================================================
# PATHS
# =====================================================

ROOT = Path(__file__).resolve().parents[2]

MODEL_PATH = ROOT / "ml/models/hridya_screening_model.joblib"
REPORT_DIR = ROOT / "ml/reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_PATH = REPORT_DIR / "custom_user_predictions.csv"

model = joblib.load(MODEL_PATH)

FEATURES = [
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

# =====================================================
# INPUT HELPERS
# =====================================================

def get_integer(prompt, minimum, maximum):

    while True:
        try:
            value = int(input(prompt))

            if minimum <= value <= maximum:
                return value

            print(f"Enter a value between {minimum} and {maximum}.")

        except ValueError:
            print("Please enter a valid whole number.")


def get_float(prompt, minimum, maximum):

    while True:
        try:
            value = float(input(prompt))

            if minimum <= value <= maximum:
                return value

            print(f"Enter a value between {minimum} and {maximum}.")

        except ValueError:
            print("Please enter a valid number.")


def get_choice(prompt, options):

    print(f"\n{prompt}")

    for index, option in enumerate(options, start=1):
        print(f"{index}. {option}")

    while True:
        try:
            choice = int(input("Enter choice: "))

            if 1 <= choice <= len(options):
                return options[choice - 1]

            print("Invalid choice. Try again.")

        except ValueError:
            print("Enter a valid option number.")


# =====================================================
# COLLECT USER INPUT
# =====================================================

def collect_user_input():

    print("\n========== HRIDYA AI ==========")
    print("Experimental Survey-Risk Screening")
    print("This is not a medical diagnosis.\n")

    data = {}

    data["Age"] = get_integer(
        "Enter your age (18-60): ", 18, 60
    )

    data["Working Professional or Student"] = get_choice(
        "Select your category:",
        ["Student", "Working Professional"]
    )

    data["Work/Study Hours"] = get_integer(
        "Daily work/study hours (0-12): ", 0, 12
    )

    if data["Working Professional or Student"] == "Student":

        data["Academic Pressure"] = get_integer(
            "Academic pressure (1-5): ", 1, 5
        )

        data["Study Satisfaction"] = get_integer(
            "Study satisfaction (1-5): ", 1, 5
        )

        data["CGPA"] = get_float(
            "Enter CGPA (5.03-10): ", 5.03, 10
        )

        # Not applicable to students
        data["Work Pressure"] = np.nan
        data["Job Satisfaction"] = np.nan

    else:

        data["Work Pressure"] = get_integer(
            "Work pressure (1-5): ", 1, 5
        )

        data["Job Satisfaction"] = get_integer(
            "Job satisfaction (1-5): ", 1, 5
        )

        # Not applicable to professionals
        data["Academic Pressure"] = np.nan
        data["Study Satisfaction"] = np.nan
        data["CGPA"] = np.nan

    data["Financial Stress"] = get_integer(
        "Financial stress (1-5): ", 1, 5
    )

    data["Dietary Habits"] = get_choice(
        "Select your dietary habits:",
        ["Healthy", "Moderate", "Unhealthy"]
    )

    data["Sleep Duration"] = get_choice(
        "Select your sleep duration:",
        [
            "Less than 5 hours",
            "5-6 hours",
            "7-8 hours",
            "More than 8 hours"
        ]
    )

    data["Family History of Mental Illness"] = get_choice(
        "Family history of mental illness:",
        ["Yes", "No"]
    )

    return data


# =====================================================
# PREDICTION
# =====================================================

def predict_user(data):

    X = pd.DataFrame(
        [[data[feature] for feature in FEATURES]],
        columns=FEATURES
    )

    probability = float(
        model.predict_proba(X)[0][1]
    )

    prediction = int(
        model.predict(X)[0]
    )

    return prediction, probability


# =====================================================
# DISPLAY RESULT
# =====================================================

def display_result(prediction, probability):

    print("\n========== HRIDYA AI RESULT ==========")

    print(f"Model probability: {probability * 100:.2f}%")

    print(
        "Predicted survey label:",
        prediction
    )

    if prediction == 1:
        print(
            "The model assigned this response to "
            "the positive survey-label category."
        )
    else:
        print(
            "The model assigned this response to "
            "the negative survey-label category."
        )

    print("\nIMPORTANT:")
    print(
        "This is an experimental prediction based on "
        "survey data, not a depression diagnosis."
    )

    print(
        "It should not be used to make treatment "
        "or other clinical decisions."
    )


# =====================================================
# SAVE PREDICTION
# =====================================================

def save_result(data, prediction, probability):

    record = data.copy()

    record["Predicted_Survey_Label"] = prediction
    record["Model_Probability"] = probability
    record["Timestamp"] = datetime.now().isoformat()

    result_df = pd.DataFrame([record])

    if OUTPUT_PATH.exists():
        result_df.to_csv(
            OUTPUT_PATH,
            mode="a",
            header=False,
            index=False
        )
    else:
        result_df.to_csv(
            OUTPUT_PATH,
            index=False
        )

    print("\nPrediction saved successfully.")
    print("File:", OUTPUT_PATH)


# =====================================================
# MAIN PROGRAM
# =====================================================

def main():

    while True:

        data = collect_user_input()

        try:
            prediction, probability = predict_user(data)

            display_result(prediction, probability)

            save_result(data, prediction, probability)

        except Exception as error:
            print("\nPrediction failed:", error)

        again = get_choice(
            "\nDo you want to test another user?",
            ["Yes", "No"]
        )

        if again == "No":
            print("\nThank you for testing Hridya AI!")
            break


if __name__ == "__main__":
    main()

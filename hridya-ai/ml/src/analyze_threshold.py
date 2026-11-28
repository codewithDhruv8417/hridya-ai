
# ml/src/analyze_threshold.py

import pandas as pd
import joblib

from sklearn.base import clone
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_predict
from sklearn.metrics import (
    f1_score,
    precision_score,
    recall_score,
    confusion_matrix,
    classification_report
)

DATA = "ml/datasets/depression_risk_selected_features.csv"
MODEL = "ml/models/hridya_screening_model.joblib"

df = pd.read_csv(DATA)

X = df.drop(columns=["Depression_Risk"])
y = df["Depression_Risk"].astype(int)

X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.20,
    random_state=42,
    stratify=y
)

model = joblib.load(MODEL)

cv = StratifiedKFold(
    n_splits=3,
    shuffle=True,
    random_state=42
)

# Generate out-of-fold probabilities from training data.
oof_probabilities = cross_val_predict(
    clone(model),
    X_train,
    y_train,
    cv=cv,
    method="predict_proba",
    n_jobs=-1
)[:, 1]

# Select threshold using training cross-validation predictions.
thresholds = [i / 100 for i in range(20, 81, 5)]

scores = []

for threshold in thresholds:
    predictions = (oof_probabilities >= threshold).astype(int)

    scores.append({
        "threshold": threshold,
        "macro_f1": f1_score(
            y_train, predictions, average="macro"
        ),
        "class_1_precision": precision_score(
            y_train, predictions, zero_division=0
        ),
        "class_1_recall": recall_score(
            y_train, predictions, zero_division=0
        )
    })

scores_df = pd.DataFrame(scores)

print("\nTRAINING CROSS-VALIDATION THRESHOLD RESULTS")
print(scores_df.round(3).to_string(index=False))

best_row = scores_df.loc[scores_df["macro_f1"].idxmax()]
best_threshold = float(best_row["threshold"])

print("\nSelected threshold:", best_threshold)

# Evaluate the original and selected thresholds on the test set.
test_probabilities = model.predict_proba(X_test)[:, 1]

for threshold in [0.50, best_threshold]:

    predictions = (
        test_probabilities >= threshold
    ).astype(int)

    print("\n" + "=" * 55)
    print("TEST RESULTS - THRESHOLD:", threshold)
    print("=" * 55)

    print("Confusion matrix:")
    print(confusion_matrix(y_test, predictions))

    print(classification_report(
        y_test,
        predictions,
        labels=[0, 1],
        target_names=["Class 0", "Class 1"],
        zero_division=0
    ))

    results = pd.DataFrame({
        "group": X_test["Working Professional or Student"],
        "actual": y_test,
        "predicted": predictions
    })

    for group, data in results.groupby("group"):
        print("\nGroup:", group)
        print(confusion_matrix(
            data["actual"],
            data["predicted"],
            labels=[0, 1]
        ))

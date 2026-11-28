# Hridya AI — Custom ML Model Track

This branch adds a training path that does not use Random Forest or XGBoost.

## Why this branch is separate

The current notebook reports four encoded target classes, but the model's reports show zero recall for two classes. The source data must be audited before the labels can be treated as a binary depression target. This training script intentionally stops if the target is not an explicitly recognized binary No/Yes label. Do not guess what numeric classes mean.

## Step 1: Download and audit the source datasets

From the inner project directory (the directory containing `backend/`, `ml/`, and `requirements.txt`):

```bash
python ml/src/download_data.py
python ml/src/audit_dataset.py
```

Inspect each CSV's target values independently. Do not combine sources until the target labels and feature definitions are confirmed to have the same meaning.

## Step 2: Train, tune, and compare

After confirming that the selected CSV has a binary `Depression` target with clear No/Yes meanings:

```bash
python ml/src/train_custom_ensemble.py --data ml/datasets/your_verified_dataset.csv
```

If the verified data is saved under the existing cleaned filename, the `--data` argument can be omitted.

## Algorithms and tuning

- Logistic Regression: tune regularization strength (`C`) and class weighting.
- Decision Tree: tune depth, split size, leaf size, criterion, and class weighting.
- Soft Voting: combine the tuned Logistic Regression and Decision Tree probability outputs.

Hyperparameter search uses stratified 3-fold cross-validation on the training partition. A separate stratified 20% test partition is held out and used only for final evaluation.

Preprocessing is part of each scikit-learn Pipeline:
- Numeric: median imputation and standard scaling.
- Categorical: most-frequent imputation and one-hot encoding.
- Unknown categories at prediction time are handled safely.

The selected pipeline is chosen by test macro-F1, not accuracy alone.

## Outputs

- `ml/models/hridya_screening_model.joblib`: selected fitted preprocessing + model Pipeline.
- `ml/reports/custom_model_evaluation.json`: class-wise metrics, confusion matrices, tuning parameters, and selected model.

## Backend integration warning

The saved artifact is a scikit-learn Pipeline and expects a pandas DataFrame with the original feature column names and raw category values. The current backend sends integer-encoded categories and assumes probability column index 1. Do not connect this artifact to that endpoint until the Pydantic request schema, frontend payload, feature names, and positive-class probability lookup are aligned. The existing model artifact is not overwritten by this branch until the training script is run.

## Responsible-use note

This is an educational/research screening prototype. It must not diagnose depression, replace a qualified clinician, or be used to make treatment or emergency decisions. Validate dataset provenance, label definitions, subgroup performance, calibration, privacy, and clinical suitability before any real-world use.

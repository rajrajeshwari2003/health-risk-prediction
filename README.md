# VitalScan AI: heart, kidney and diabetes risk prediction

Predicts the risk of **heart disease, chronic kidney disease and diabetes** from routine clinical values.
Each disease has its own Logistic Regression and Random Forest model, trained with a **leak-free pipeline**
and evaluated once on a held-out test set. A **FastAPI** backend serves the models to an HTML/JavaScript
web form.

![Test ROC-AUC per disease](reports/test_roc_auc.png)

## Results (held-out 20% test set, never used for training or tuning)

| Disease | Best model | Test ROC-AUC | Test accuracy | Recall | 5-fold CV ROC-AUC (train) |
|---|---|---|---|---|---|
| Kidney disease | Random Forest | **0.961** | 90.3% | 90.6% | 0.977 ± 0.023 |
| Heart disease | Logistic Regression | **0.906** | 85.2% | 84.8% | 0.931 ± 0.034 |
| Diabetes | Random Forest | **0.828** | 72.7% | 77.8% | 0.838 ± 0.023 |

Full numbers for both models and the API's averaged ensemble are in [`reports/metrics.csv`](reports/metrics.csv).

## Why these numbers are lower than in my first version (and more trustworthy)

My original notebooks reported up to 89–97% accuracy, but they had two **data-leakage** problems:

1. **SMOTE before the train/test split.** Synthetic samples generated from test patients ended up in
   training. Now SMOTE sits *inside* the pipeline, so it runs only on training folds during
   cross-validation and never touches validation or test data.
2. **Duplicate patients.** `heart.csv` has 1,025 rows, but only **302 are unique**: each patient appears about 3 times,
   so copies of the same patient were in both train and test. Duplicates are now removed before splitting.

I also treat physically impossible zeros in the diabetes data (glucose, BMI or insulin = 0) as missing values,
filled by a median imputer that is fitted on training data only.

## How it works

```
raw data ─► clean (dedupe, zeros → missing, fix kidney file)
         ─► stratified 80/20 train/test split (test set locked away)
         ─► Pipeline: median impute → scale (+ one-hot for heart categories) → SMOTE → classifier
         ─► 5-fold stratified GridSearchCV on ROC-AUC (Logistic Regression C; Random Forest depth/leaf size)
         ─► evaluate once on test set → save pipelines to models/
FastAPI  ─► loads the pipelines, averages LR + RF probabilities, serves /predict/{diabetes,heart,kidney}
```

| Dataset | Rows used | Positive rate | Features (same as the web form) |
|---|---|---|---|
| Diabetes (Pima) | 768 | 34.9% | glucose, BMI, age, insulin |
| Heart disease | 302 unique | 54.3% | 13 clinical features (5 numeric, 8 categorical) |
| Chronic kidney disease | 360 labelled | 73.9% | age, blood pressure, blood glucose, blood urea, serum creatinine, hemoglobin |

## Run it

```bash
pip install -r requirements.txt
python train.py           # trains all 6 models, writes reports/ and models/
python backend/app.py     # API + website at http://localhost:8000
pytest -q                 # API tests
```

API example:

```bash
curl -X POST http://localhost:8000/predict/kidney -H "Content-Type: application/json" \
     -d '{"age": 60, "bp": 100, "bgr": 250, "bu": 120, "sc": 6.0, "hemo": 8.0}'
```

## Project structure

| Path | Purpose |
|---|---|
| `train.py` | Leak-free training, cross-validation, test evaluation, charts |
| `backend/app.py` | FastAPI prediction endpoints; also serves the website |
| `frontend_web/` | HTML/CSS/JavaScript patient form and results page |
| `tests/test_api.py` | API tests (valid probabilities, sensible risk ordering, bad input) |
| `*_disease.ipynb`, `diabetes_analysis.ipynb` | Original EDA notebooks (visualisations). Their modelling cells are superseded by `train.py` |

## Limitations

- Small datasets (302 heart patients, 61 in the test set), so test scores vary by a few points; the cross-validation
  standard deviation shows this.
- This is an educational project, not a medical device. Predictions must not replace a doctor's diagnosis.

## Author

**Rajrajeshwari Khatawate** · [GitHub](https://github.com/rajrajeshwari2003) · [LinkedIn](https://www.linkedin.com/in/rajrajeshwari-khatawate-/) · [Portfolio](https://rajrajeshwari2003.github.io)

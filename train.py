"""Leak-free training for VitalScan's three disease models.

For each disease:
  1. clean the data (drop duplicate patients, treat impossible zeros as missing)
  2. split into train / test FIRST (stratified, 80/20)
  3. pipeline: impute -> scale / one-hot -> SMOTE -> model, so SMOTE and scaling only
     ever see training rows (SMOTE runs inside each CV fold, never on validation/test data)
  4. tune Logistic Regression and Random Forest with 5-fold stratified GridSearchCV (ROC-AUC)
  5. evaluate once on the untouched test set and save the fitted pipelines

Run:  python train.py
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from imblearn.over_sampling import SMOTE
from imblearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.model_selection import GridSearchCV, StratifiedKFold, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).parent
MODELS = ROOT / "models"
REPORTS = ROOT / "reports"
SEED = 42


# ---------------------------------------------------------------- data loading
def load_diabetes() -> pd.DataFrame:
    df = pd.read_csv(ROOT / "diabetes.csv")
    # A glucose, BMI or insulin reading of 0 is physically impossible: it means "not measured"
    for col in ["Glucose", "BMI", "Insulin"]:
        df[col] = df[col].replace(0, np.nan)
    return df.rename(columns={"Outcome": "target"})


def load_heart() -> pd.DataFrame:
    df = pd.read_csv(ROOT / "heart.csv")
    # The file repeats the same 302 patients ~3 times; duplicates would leak across train/test
    return df.drop_duplicates().reset_index(drop=True)


def load_kidney() -> pd.DataFrame:
    # Every line of this file is wrapped in quotes, so it parses as a single column; split it
    raw = pd.read_csv(ROOT / "kidney.csv")
    header = raw.columns[0]
    df = raw[header].astype(str).str.split(",", expand=True)
    df.columns = [c.strip().lower() for c in header.split(",")]
    df = df.replace({"": np.nan, "nan": np.nan})
    for col in ["age", "bp", "bgr", "bu", "sc", "hemo"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    label = df["classification"].str.strip().str.lower()
    df["target"] = label.map({"ckd": 1, "notckd": 0})
    return df.dropna(subset=["target"]).astype({"target": int}).reset_index(drop=True)


# Feature lists match the inputs the FastAPI backend / web form already collect
DISEASES = {
    "diabetes": dict(load=load_diabetes, numeric=["Glucose", "BMI", "Age", "Insulin"], categorical=[]),
    "heart": dict(
        load=load_heart,
        numeric=["age", "resting_blood_pressure", "cholestoral", "Max_heart_rate", "oldpeak"],
        categorical=["sex", "chest_pain_type", "fasting_blood_sugar", "rest_ecg",
                     "exercise_induced_angina", "slope", "vessels_colored_by_flourosopy", "thalassemia"],
    ),
    "kidney": dict(load=load_kidney, numeric=["age", "bp", "bgr", "bu", "sc", "hemo"], categorical=[]),
}


# ---------------------------------------------------------------- modelling
def preprocessor(numeric: list[str], categorical: list[str]) -> ColumnTransformer:
    parts = [("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), numeric)]
    if categorical:
        parts.append(("cat", make_pipeline(SimpleImputer(strategy="most_frequent"),
                                           OneHotEncoder(handle_unknown="ignore")), categorical))
    return ColumnTransformer(parts)


CANDIDATES = {
    "lr": (LogisticRegression(max_iter=5000), {"clf__C": [0.01, 0.1, 1, 10]}),
    "rf": (RandomForestClassifier(random_state=SEED, n_jobs=-1),
           {"clf__n_estimators": [200], "clf__max_depth": [4, 8, None], "clf__min_samples_leaf": [1, 5]}),
}


def test_metrics(y: pd.Series, proba: np.ndarray) -> dict:
    pred = (proba >= 0.5).astype(int)
    return {
        "accuracy": round(accuracy_score(y, pred), 4),
        "roc_auc": round(roc_auc_score(y, proba), 4),
        "recall": round(recall_score(y, pred), 4),
        "precision": round(precision_score(y, pred), 4),
        "f1": round(f1_score(y, pred), 4),
    }


def train_disease(name: str, cfg: dict) -> dict:
    df = cfg["load"]()
    features = cfg["numeric"] + cfg["categorical"]
    X, y = df[features], df["target"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)

    result = {"rows": len(df), "positive_rate": round(float(y.mean()), 4),
              "train_rows": len(X_tr), "test_rows": len(X_te), "models": {}}
    probas = {}
    for key, (estimator, grid) in CANDIDATES.items():
        pipe = Pipeline([("prep", preprocessor(cfg["numeric"], cfg["categorical"])),
                         ("smote", SMOTE(random_state=SEED)),
                         ("clf", estimator)])
        search = GridSearchCV(pipe, grid, scoring="roc_auc", cv=cv, n_jobs=-1)
        search.fit(X_tr, y_tr)
        best = search.best_estimator_
        probas[key] = best.predict_proba(X_te)[:, 1]
        i = search.best_index_
        result["models"][key] = {
            "best_params": {k.replace("clf__", ""): v for k, v in search.best_params_.items()},
            "cv_roc_auc_mean": round(float(search.cv_results_["mean_test_score"][i]), 4),
            "cv_roc_auc_std": round(float(search.cv_results_["std_test_score"][i]), 4),
            "test": test_metrics(y_te, probas[key]),
        }
        joblib.dump(best, MODELS / f"{name}_{key}.joblib")

    # The API averages both models' probabilities, so report that ensemble too
    ens = (probas["lr"] + probas["rf"]) / 2
    result["ensemble_test"] = test_metrics(y_te, ens)
    result["confusion_matrix_ensemble"] = confusion_matrix(y_te, (ens >= 0.5).astype(int)).tolist()
    return result


def plot(results: dict) -> None:
    names = list(results)
    x = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(7, 3.8))
    series = [("Logistic Regression", lambda r: r["models"]["lr"]["test"]["roc_auc"], "#60a5fa"),
              ("Random Forest", lambda r: r["models"]["rf"]["test"]["roc_auc"], "#4f46e5"),
              ("Ensemble (API)", lambda r: r["ensemble_test"]["roc_auc"], "#16a34a")]
    for j, (label, get, color) in enumerate(series):
        vals = [get(results[n]) for n in names]
        bars = ax.bar(x + (j - 1) * 0.26, vals, 0.26, label=label, color=color)
        ax.bar_label(bars, labels=[f"{v:.2f}" for v in vals], fontsize=7, padding=1)
    ax.set_xticks(x, [n.capitalize() for n in names])
    ax.set_ylim(0.5, 1.12)
    ax.set_ylabel("Test ROC-AUC")
    ax.set_title("VitalScan: held-out test ROC-AUC (leak-free pipeline)")
    ax.legend(fontsize=7, loc="upper left", ncol=3, frameon=False)
    fig.tight_layout()
    fig.savefig(REPORTS / "test_roc_auc.png", dpi=150)
    plt.close(fig)


def main() -> None:
    MODELS.mkdir(exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    results = {name: train_disease(name, cfg) for name, cfg in DISEASES.items()}
    (REPORTS / "metrics.json").write_text(json.dumps(results, indent=2))
    rows = []
    for name, r in results.items():
        for key, label in (("lr", "Logistic Regression"), ("rf", "Random Forest")):
            m = r["models"][key]
            rows.append({"disease": name, "model": label, "cv_roc_auc": m["cv_roc_auc_mean"],
                         "cv_std": m["cv_roc_auc_std"], **{f"test_{k}": v for k, v in m["test"].items()}})
        rows.append({"disease": name, "model": "Ensemble (API)",
                     **{f"test_{k}": v for k, v in r["ensemble_test"].items()}})
    table = pd.DataFrame(rows)
    table.to_csv(REPORTS / "metrics.csv", index=False)
    plot(results)
    with pd.option_context("display.width", 200):
        print(table.to_string(index=False))
    for name, r in results.items():
        print(name, {k: r[k] for k in ("rows", "positive_rate", "train_rows", "test_rows")})


if __name__ == "__main__":
    main()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import joblib
import os

import pandas as pd

app = FastAPI(title="Health Prediction API", description="API for Diabates, Heart, and Kidney Disease Prediction")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Relative paths since we will run from the root project folder
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Each model is a full scikit-learn pipeline (imputer + scaler/encoder + classifier) trained by
# train.py, so it takes raw feature values in a DataFrame; no separate scaler is needed.
def load_model(filename):
    path = os.path.join(BASE_DIR, "models", filename)
    if os.path.exists(path):
        return joblib.load(path)
    print(f"Warning: {filename} not found. Run `python train.py` first.")
    return None

MODELS = {d: (load_model(f"{d}_lr.joblib"), load_model(f"{d}_rf.joblib"))
          for d in ("diabetes", "heart", "kidney")}


class DiabetesInput(BaseModel):
    glucose: float
    bmi: float
    age: float
    insulin: float

class HeartInput(BaseModel):
    age: float
    resting_blood_pressure: float
    cholestoral: float
    max_heart_rate: float
    oldpeak: float
    sex: str
    chest_pain_type: str
    fasting_blood_sugar: str
    rest_ecg: str
    exercise_induced_angina: str
    slope: str
    vessels_colored_by_flourosopy: str
    thalassemia: str

class KidneyInput(BaseModel):
    age: float
    bp: float
    bgr: float
    bu: float
    sc: float
    hemo: float


def get_prediction(disease: str, features: dict):
    lr_model, rf_model = MODELS[disease]
    if lr_model is None or rf_model is None:
        raise HTTPException(status_code=500, detail="Models not loaded properly.")

    row = pd.DataFrame([features])

    # probability of the positive class (disease present)
    lr_prob = float(lr_model.predict_proba(row)[0][1])
    rf_prob = float(rf_model.predict_proba(row)[0][1])
    
    # ensemble is simple average
    ensemble_prob = (lr_prob + rf_prob) / 2
    prediction = int(ensemble_prob > 0.5)
    
    return {
        "prediction": prediction,
        "ensemble_probability": ensemble_prob,
        "lr_probability": lr_prob,
        "rf_probability": rf_prob
    }


@app.post("/predict/diabetes")
def predict_diabetes(data: DiabetesInput):
    # 0 means "not measured" for these readings, exactly as in training (the imputer fills it)
    nan = float("nan")
    features = {"Glucose": data.glucose or nan, "BMI": data.bmi or nan,
                "Age": data.age, "Insulin": data.insulin or nan}
    return get_prediction("diabetes", features)

@app.post("/predict/heart")
def predict_heart(data: HeartInput):
    # Raw values; the pipeline one-hot encodes the categories (unknown categories are ignored)
    features = {
        "age": data.age, "resting_blood_pressure": data.resting_blood_pressure,
        "cholestoral": data.cholestoral, "Max_heart_rate": data.max_heart_rate, "oldpeak": data.oldpeak,
        "sex": data.sex, "chest_pain_type": data.chest_pain_type,
        "fasting_blood_sugar": data.fasting_blood_sugar, "rest_ecg": data.rest_ecg,
        "exercise_induced_angina": data.exercise_induced_angina, "slope": data.slope,
        "vessels_colored_by_flourosopy": data.vessels_colored_by_flourosopy,
        "thalassemia": data.thalassemia,
    }
    return get_prediction("heart", features)


@app.post("/predict/kidney")
def predict_kidney(data: KidneyInput):
    features = {"age": data.age, "bp": data.bp, "bgr": data.bgr, "bu": data.bu,
                "sc": data.sc, "hemo": data.hemo}
    return get_prediction("kidney", features)

frontend_path = os.path.join(BASE_DIR, "frontend_web")
if os.path.exists(frontend_path):
    app.mount("/", StaticFiles(directory=frontend_path, html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

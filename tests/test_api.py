"""API tests: every endpoint returns valid probabilities, and clearly high-risk inputs score
higher than clearly low-risk ones. Run after `python train.py`."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import app  # noqa: E402

client = TestClient(app)


def post(disease, payload):
    r = client.post(f"/predict/{disease}", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    for k in ("lr_probability", "rf_probability", "ensemble_probability"):
        assert 0.0 <= body[k] <= 1.0
    assert body["prediction"] == int(body["ensemble_probability"] > 0.5)
    return body["ensemble_probability"]


def test_diabetes_risk_ordering():
    low = post("diabetes", {"glucose": 85, "bmi": 22, "age": 25, "insulin": 60})
    high = post("diabetes", {"glucose": 190, "bmi": 40, "age": 55, "insulin": 300})
    assert high > low


def test_diabetes_accepts_unmeasured_zero_values():
    post("diabetes", {"glucose": 120, "bmi": 0, "age": 40, "insulin": 0})


HEART_BASE = {"age": 55, "resting_blood_pressure": 130, "cholestoral": 240, "max_heart_rate": 150,
              "oldpeak": 1.0, "sex": "Male", "chest_pain_type": "Typical angina",
              "fasting_blood_sugar": "Lower than 120 mg/ml", "rest_ecg": "Normal",
              "exercise_induced_angina": "No", "slope": "Flat",
              "vessels_colored_by_flourosopy": "Zero", "thalassemia": "Normal"}


def test_heart_endpoint_and_unknown_category():
    post("heart", HEART_BASE)
    post("heart", {**HEART_BASE, "chest_pain_type": "Something new"})  # ignored, not a crash


def test_kidney_risk_ordering():
    healthy = post("kidney", {"age": 40, "bp": 70, "bgr": 100, "bu": 30, "sc": 0.9, "hemo": 15.5})
    sick = post("kidney", {"age": 60, "bp": 100, "bgr": 250, "bu": 120, "sc": 6.0, "hemo": 8.0})
    assert sick > healthy


def test_rejects_bad_input():
    assert client.post("/predict/kidney", json={"age": "abc"}).status_code == 422


@pytest.mark.parametrize("path", ["/", "/index.html"])
def test_frontend_served(path):
    assert client.get(path).status_code == 200

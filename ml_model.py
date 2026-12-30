from pathlib import Path
from functools import lru_cache

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier


FEATURES = [
    "attendance_percentage",
    "internal_marks",
    "assignment_completion",
    "previous_average",
    "subject_average",
    "recent_performance_trend",
]
CLASSES = ["LOW", "MEDIUM", "HIGH"]
MODEL_PATH = Path(__file__).resolve().parent / "risk_model.joblib"


def _demo_training_data(seed=42, rows=900):
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({
        "attendance_percentage": rng.uniform(35, 100, rows),
        "internal_marks": rng.uniform(30, 100, rows),
        "assignment_completion": rng.uniform(25, 100, rows),
        "previous_average": rng.uniform(30, 100, rows),
        "subject_average": rng.uniform(30, 100, rows),
        "recent_performance_trend": rng.uniform(-30, 25, rows),
    })
    risk_signal = (
        (100 - frame.attendance_percentage) * 0.25
        + (100 - frame.internal_marks) * 0.20
        + (100 - frame.assignment_completion) * 0.15
        + (100 - frame.previous_average) * 0.15
        + (100 - frame.subject_average) * 0.15
        + (-frame.recent_performance_trend).clip(lower=0) * 0.35
    )
    risk_signal += rng.normal(0, 4, rows)
    labels = np.select([risk_signal >= 55, risk_signal >= 31], ["HIGH", "MEDIUM"], default="LOW")
    return frame[FEATURES], labels


def train_model(model_path=MODEL_PATH):
    """Train and persist the hackathon Random Forest prototype."""
    training_features, labels = _demo_training_data()
    model = RandomForestClassifier(
        n_estimators=180,
        max_depth=10,
        min_samples_leaf=3,
        class_weight="balanced",
        random_state=42,
    )
    model.fit(training_features, labels)
    artifact = {"model": model, "features": FEATURES, "classes": CLASSES, "prototype": True}
    joblib.dump(artifact, model_path)
    return artifact


@lru_cache(maxsize=4)
def _load_artifact(model_path=MODEL_PATH):
    model_path = Path(model_path)
    if not model_path.exists():
        return train_model(model_path)
    return joblib.load(model_path)


def _student_features(student):
    marks = sorted(student.marks, key=lambda item: item.id)
    submitted = sum(assignment.status == "submitted" for assignment in student.assignments)
    assignment_completion = submitted / len(student.assignments) * 100 if student.assignments else 0
    percentages = [mark.percentage for mark in marks]
    midpoint = max(1, len(percentages) // 2)
    previous_average = float(np.mean(percentages[:midpoint])) if percentages else 0
    current_average = float(np.mean(percentages[midpoint:])) if len(percentages) > 1 else previous_average
    return {
        "attendance_percentage": float(student.attendance),
        "internal_marks": float(student.average_grade),
        "assignment_completion": float(assignment_completion),
        "previous_average": previous_average,
        "subject_average": float(student.average_grade),
        "recent_performance_trend": current_average - previous_average,
    }


def calculate_risk_score(features):
    """Return a transparent 0-100 heuristic score used beside the model output."""
    values = features if isinstance(features, dict) else _student_features(features)
    score = (
        (100 - values["attendance_percentage"]) * 0.25
        + (100 - values["internal_marks"]) * 0.20
        + (100 - values["assignment_completion"]) * 0.15
        + (100 - values["previous_average"]) * 0.15
        + (100 - values["subject_average"]) * 0.15
        + max(0, -values["recent_performance_trend"]) * 0.35
    )
    return round(float(np.clip(score, 0, 100)))


def predict_risk(student_or_features, model_path=MODEL_PATH):
    """Predict LOW, MEDIUM, or HIGH risk for a student or feature dictionary."""
    features = student_or_features if isinstance(student_or_features, dict) else _student_features(student_or_features)
    artifact = _load_artifact(model_path)
    values = pd.DataFrame([features], columns=FEATURES)
    model = artifact["model"]
    probabilities = model.predict_proba(values)[0]
    probability_by_class = dict(zip(model.classes_, probabilities))
    level = str(model.predict(values)[0])
    score = round(sum(probability_by_class.get(label, 0) * weight for label, weight in {"LOW": 0, "MEDIUM": 50, "HIGH": 100}.items()))
    score = round((score + calculate_risk_score(features)) / 2)
    explanation_values = {
        "Attendance": 100 - features["attendance_percentage"],
        "Internal marks": 100 - features["internal_marks"],
        "Assignment completion": 100 - features["assignment_completion"],
        "Previous average": 100 - features["previous_average"],
        "Subject average": 100 - features["subject_average"],
        "Recent trend": max(0, -features["recent_performance_trend"]),
    }
    drivers = sorted(explanation_values.items(), key=lambda item: item[1], reverse=True)[:2]
    explanation = "Prototype signal: " + ", ".join(f"{name} ({value:.0f} points from ideal)" for name, value in drivers) + "."
    return {
        "level": level,
        "score": score,
        "probability": round(float(probability_by_class.get(level, 0)), 3),
        "features": {key: round(value, 2) for key, value in features.items()},
        "explanation": explanation,
        "prototype": True,
        "model": "Random Forest classifier trained on demo data",
    }


def explain_risk(student):
    """Build a factual, non-diagnostic explanation from the student's stored signals."""
    features = _student_features(student)
    prediction = predict_risk(student)
    factors = []
    actions = []

    if features["attendance_percentage"] < 75:
        factors.append({"name": "Attendance", "detail": f"Recorded attendance is {features['attendance_percentage']:.0f}%."})
        actions.append("Protect attendance in the next classes and contact your faculty advisor if a barrier is affecting your presence.")
    if features["internal_marks"] < 70:
        factors.append({"name": "Internal marks", "detail": f"Current internal marks average {features['internal_marks']:.0f}%."})
        actions.append("Review the lowest-scoring assessment and turn its feedback into one focused practice task.")
    if features["assignment_completion"] < 80:
        factors.append({"name": "Assignment completion", "detail": f"Completed assignments represent {features['assignment_completion']:.0f}% of recorded assignments."})
        actions.append("Choose the nearest pending assignment and schedule one specific completion block.")
    if features["recent_performance_trend"] < -2:
        factors.append({"name": "Recent performance trend", "detail": f"Recent performance is {abs(features['recent_performance_trend']):.1f} points below the earlier average."})
        actions.append("Compare your recent assessment errors with an earlier assessment and ask for targeted feedback.")
    if not factors:
        factors.append({"name": "No dominant negative signal", "detail": "The stored attendance, marks, assignment, and trend signals are currently stable."})
        actions.append("Keep your current routine and review the next assessment before its due date.")

    factor_names = [factor["name"].lower() for factor in factors]
    if len(factor_names) == 1:
        factor_text = factor_names[0]
    elif len(factor_names) == 2:
        factor_text = f"{factor_names[0]} and {factor_names[1]}"
    else:
        factor_text = ", ".join(factor_names[:-1]) + f", and {factor_names[-1]}"
    explanation = f"Your current risk level is mainly influenced by {factor_text}."
    return {
        "risk_level": prediction["level"],
        "risk_score": prediction["score"],
        "explanation": explanation,
        "main_factors": factors,
        "recommended_actions": actions,
        "features": prediction["features"],
        "prototype": True,
        "disclaimer": "Hackathon prototype using this student's stored academic data and demo-trained model. It is not a guaranteed academic prediction or a medical assessment.",
    }


class StudentRiskModel:
    """Compatibility wrapper used by existing dashboard and recommendation routes."""

    features = FEATURES

    def predict(self, student):
        return predict_risk(student)

    def feature_impact(self, student):
        features = _student_features(student)
        impacts = {
            "Attendance": max(0, round(100 - features["attendance_percentage"])),
            "Internal marks": max(0, round(100 - features["internal_marks"])),
            "Assignment completion": max(0, round(100 - features["assignment_completion"])),
            "Recent trend": max(0, round(-features["recent_performance_trend"])),
        }
        return dict(sorted(impacts.items(), key=lambda item: item[1], reverse=True))

from statistics import mean

import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

from career_twin import build_career_twin
from recommendations import risk_model

METRICS = ("Attendance", "Internal Marks", "Assignment Completion", "Academic Performance", "Remedial Support", "Placement Skill Assessment")
ADJUSTMENTS = (-5, 0, 5, 10, 15, 20)


def _assignment_completion(student):
    if not student.assignments:
        return None
    return sum(item.status.lower() == "submitted" for item in student.assignments) / len(student.assignments) * 100


def _metric_value(student, metric):
    if metric == "Attendance":
        return float(student.attendance)
    if metric in {"Internal Marks", "Academic Performance"}:
        return float(student.average_grade)
    if metric == "Assignment Completion":
        return _assignment_completion(student)
    if metric == "Placement Skill Assessment":
        return float(build_career_twin(student).get("readiness_score"))
    return None


def prepare_simulation_data(students, metric):
    records = []
    for student in students:
        value = _metric_value(student, metric)
        if value is None:
            continue
        records.append({"student": student, "value": value, "performance": float(student.average_grade), "risk": float(risk_model.predict(student)["score"])})
    return records


def train_simulation_model(records):
    if len(records) < 10 or len({round(item["value"], 4) for item in records}) < 3:
        return {"model": None, "name": "Statistical fallback", "metrics": None, "limitation": "Insufficient historical data for reliable ML simulation."}
    x = np.array([[item["value"]] for item in records])
    performance = np.array([item["performance"] for item in records])
    risk = np.array([item["risk"] for item in records])
    x_train, x_test, p_train, p_test, r_train, r_test = train_test_split(x, performance, risk, test_size=0.25, random_state=42)
    performance_model = LinearRegression().fit(x_train, p_train)
    risk_model_fit = LinearRegression().fit(x_train, r_train)
    p_pred = np.clip(performance_model.predict(x_test), 0, 100)
    r_pred = np.clip(risk_model_fit.predict(x_test), 0, 100)
    metrics = {"performance_mae": round(float(mean_absolute_error(p_test, p_pred)), 2), "performance_rmse": round(float(mean_squared_error(p_test, p_pred) ** 0.5), 2), "performance_r2": round(float(r2_score(p_test, p_pred)), 3), "risk_mae": round(float(mean_absolute_error(r_test, r_pred)), 2), "risk_rmse": round(float(mean_squared_error(r_test, r_pred) ** 0.5), 2), "risk_r2": round(float(r2_score(r_test, r_pred)), 3)}
    return {"model": (performance_model, risk_model_fit), "name": "Linear Regression", "metrics": metrics, "limitation": "Estimates describe observed relationships in the selected records; they do not prove causation or guarantee outcomes."}


def _fallback_projection(records, simulated_values):
    values = np.array([item["value"] for item in records])
    performance = np.array([item["performance"] for item in records])
    risks = np.array([item["risk"] for item in records])
    if len(records) < 2 or np.ptp(values) == 0:
        return float(mean(performance)), float(mean(risks))
    slope_performance = float(np.cov(values, performance, ddof=0)[0, 1] / np.var(values))
    slope_risk = float(np.cov(values, risks, ddof=0)[0, 1] / np.var(values))
    current = float(mean(values))
    return float(np.clip(mean(performance) + slope_performance * (mean(simulated_values) - current), 0, 100)), float(np.clip(mean(risks) + slope_risk * (mean(simulated_values) - current), 0, 100))


def run_simulation(records, metric, adjustment, custom_value=None):
    if not records:
        return {"error": "Data unavailable for this metric in the selected scope."}
    current_values = [item["value"] for item in records]
    original_value = float(mean(current_values))
    simulated_value = float(custom_value) if custom_value is not None else original_value + float(adjustment)
    simulated_value = float(np.clip(simulated_value, 0, 100))
    delta = simulated_value - original_value
    simulated_values = [float(np.clip(value + delta, 0, 100)) for value in current_values]
    trained = train_simulation_model(records)
    if trained["model"]:
        performance_model, risk_model_fit = trained["model"]
        estimated_performance = float(np.clip(mean(performance_model.predict(np.array(simulated_values).reshape(-1, 1))), 0, 100))
        estimated_risk_score = float(np.clip(mean(risk_model_fit.predict(np.array(simulated_values).reshape(-1, 1))), 0, 100))
    else:
        estimated_performance, estimated_risk_score = _fallback_projection(records, simulated_values)
    current_risk_count = sum(item["risk"] >= 50 for item in records)
    estimated_risk_count = sum(1 for item in records if item["risk"] + (estimated_risk_score - mean(item["risk"] for item in records)) >= 50)
    direction = "increase" if delta > 0 else "decrease" if delta < 0 else "no change"
    explanation = f"The selected {metric.lower()} value would {direction} from {original_value:.1f}% to {simulated_value:.1f}%. The estimate uses the observed relationship between this metric and recorded average performance/risk scores in the selected records; it does not establish causation."
    return {"metric": metric, "original_value": round(original_value, 1), "simulated_value": round(simulated_value, 1), "adjustment": round(delta, 1), "current_risk": current_risk_count, "estimated_risk": estimated_risk_count, "current_performance": round(mean(item["performance"] for item in records), 1), "estimated_performance": round(estimated_performance, 1), "estimated_risk_score": round(estimated_risk_score, 1), "model": trained["name"], "model_metrics": trained["metrics"], "limitation": trained["limitation"], "data_used": {"students": len(records), "metric_records": len(records), "scope": "Selected admin scope"}, "explanation": explanation}


def generate_scenarios(records, metric, adjustments):
    return [run_simulation(records, metric, adjustment) for adjustment in adjustments]


def generate_explanation(simulation):
    explanation = simulation.get("explanation") or simulation.get("text") or "Data unavailable."
    return {
        "title": "AI What-If Explanation",
        "explanation": explanation,
        "text": explanation,
        "recommended_action": "Use this estimate to compare options, then validate the decision with administrators and relevant faculty.",
        "warning": "This simulation is an estimate based on historical data and should support, not replace, administrative decision-making.",
    }

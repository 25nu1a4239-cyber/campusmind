from datetime import date, timedelta
from statistics import mean

PROBLEM_TYPES = ("Declining performance", "Attendance decline", "Assignment completion decline", "Subject risk", "Department risk", "Early warning alert")
PRIORITIES = ("HIGH", "MEDIUM", "LOW")
STATUSES = ("PLANNED", "IN_PROGRESS", "COMPLETED", "OVERDUE", "CANCELLED")


def assignment_completion(student):
    if not student.assignments:
        return None
    return sum(item.status.lower() == "submitted" for item in student.assignments) / len(student.assignments) * 100


def calculate_scope_metrics(students):
    if not students:
        return {"students": 0, "attendance": None, "performance": None, "assignment_completion": None, "at_risk": 0}
    completion = [assignment_completion(student) for student in students]
    completion = [value for value in completion if value is not None]
    return {"students": len(students), "attendance": round(mean(student.attendance for student in students), 1), "performance": round(mean(student.average_grade for student in students), 1), "assignment_completion": round(mean(completion), 1) if completion else None, "at_risk": sum(1 for student in students if student.average_grade < 60 or student.attendance < 75)}


def priority_from_evidence(problem_type, metrics, alert=None):
    if alert:
        return {"CRITICAL": "HIGH", "HIGH": "HIGH", "MEDIUM": "MEDIUM", "INFORMATIONAL": "LOW"}.get(alert.severity, "MEDIUM"), f"Priority is based on the linked early-warning severity: {alert.severity}."
    if problem_type == "Attendance decline" and metrics.get("attendance") is not None and metrics["attendance"] < 70:
        return "HIGH", f"Priority is High because recorded attendance is {metrics['attendance']}%, below the 70% review threshold."
    if problem_type in {"Declining performance", "Subject risk", "Department risk"} and metrics.get("performance") is not None and metrics["performance"] < 60:
        return "HIGH", f"Priority is High because recorded average performance is {metrics['performance']}%."
    if metrics.get("at_risk", 0) > 0:
        return "MEDIUM", f"Priority is Medium because {metrics['at_risk']} selected student records meet the stored attendance or performance support signal."
    return "LOW", "Priority is Low because the selected records do not show a high-severity threshold crossing."


def recommend_intervention(problem_type, metrics, alert=None):
    priority, priority_reason = priority_from_evidence(problem_type, metrics, alert)
    actions = {
        "Declining performance": ["Review recent recorded assessment results.", "Identify weak subjects from the stored marks.", "Coordinate targeted academic support with faculty.", "Monitor the next recorded assessment period."],
        "Attendance decline": ["Review the recorded attendance trend.", "Identify affected sections or students.", "Coordinate with the responsible faculty or mentor.", "Monitor the next attendance period."],
        "Assignment completion decline": ["Review assignment records and current statuses.", "Identify subjects with pending recorded work.", "Coordinate a submission support check-in.", "Recheck completion after the next due-date cycle."],
        "Subject risk": ["Review the subject's recorded assessment sequence.", "Identify the lowest recorded areas for academic support.", "Coordinate a focused faculty review.", "Monitor subsequent recorded marks."],
        "Department risk": ["Review department-level attendance, marks, and risk signals.", "Identify affected sections using stored records.", "Coordinate with the department faculty coordinator.", "Review the next recorded academic period."],
        "Early warning alert": ["Review the linked alert evidence.", "Confirm the affected scope with responsible staff.", "Coordinate a proportionate academic support response.", "Measure the next available stored metric."],
    }
    return {"problem_summary": f"{problem_type} is being reviewed using {metrics.get('students', 0)} selected student records.", "priority": priority, "priority_reason": priority_reason, "recommended_actions": actions.get(problem_type, actions["Early warning alert"]), "responsible_role": "Faculty", "suggested_timeline_days": 14 if priority == "HIGH" else 21, "success_metrics": ["Recorded attendance", "Recorded average performance", "Assignment completion when dated records exist"], "limitations": "AI recommends administrative actions from stored academic signals. It does not diagnose causes or make decisions about students."}


def measure_outcome(before, after):
    if not before or not after:
        return {"label": "INSUFFICIENT_DATA", "text": "Outcome cannot be evaluated yet.", "changes": {}}
    changes = {}
    for key in ("attendance", "performance", "assignment_completion"):
        if before.get(key) is not None and after.get(key) is not None:
            changes[key] = round(after[key] - before[key], 1)
    if not changes:
        return {"label": "INSUFFICIENT_DATA", "text": "Outcome cannot be evaluated yet.", "changes": {}}
    positive = sum(value > 2 for value in changes.values())
    negative = sum(value < -2 for value in changes.values())
    if positive and not negative:
        label = "POSITIVE"
        text = "Stored post-intervention metrics are higher than the captured baseline. This is an observed change, not proof of causation."
    elif negative:
        label = "NEEDS_REVIEW"
        text = "At least one stored post-intervention metric is lower than the captured baseline and needs review."
    else:
        label = "NEUTRAL"
        text = "Stored post-intervention metrics are not materially different from the captured baseline."
    return {"label": label, "text": text, "changes": changes}

import json
from collections import Counter, defaultdict
from statistics import mean

import plotly
import plotly.graph_objects as go

from career_twin import build_career_twin
from recommendations import risk_model


def _json(figure):
    return json.dumps(figure, cls=plotly.utils.PlotlyJSONEncoder)


def _layout(height=280):
    return {"height": height, "paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "rgba(0,0,0,0)", "font": {"family": "DM Sans", "color": "#17252c"}, "margin": {"l": 0, "r": 12, "t": 12, "b": 42}}


def _percent(value):
    return round(value, 1) if value is not None else None


def _department_rows(students, risks, readiness, trends):
    groups = defaultdict(list)
    for student in students:
        groups[student.department.id].append(student)
    rows = []
    for department_id, members in groups.items():
        member_trends = [trends[student.id] for student in members]
        member_readiness = [readiness[student.id] for student in members]
        member_risks = [risks[student.id] for student in members]
        rows.append({
            "id": department_id,
            "name": members[0].department.name,
            "code": members[0].department.code,
            "students": len(members),
            "marks": _percent(mean(student.average_grade for student in members)),
            "attendance": _percent(mean(student.attendance for student in members)),
            "at_risk": sum(risk["level"] in {"MEDIUM", "HIGH"} for risk in member_risks),
            "improving": sum(item["label"] == "Improving" for item in member_trends),
            "declining": sum(item["label"] == "Declining" for item in member_trends),
            "trend": "Improving" if sum(item["label"] == "Improving" for item in member_trends) > sum(item["label"] == "Declining" for item in member_trends) else "Declining" if sum(item["label"] == "Declining" for item in member_trends) > sum(item["label"] == "Improving" for item in member_trends) else "Stable",
            "readiness": _percent(mean(member_readiness)) if member_readiness and all(item is not None for item in member_readiness) else None,
        })
    return sorted(rows, key=lambda row: row["marks"] if row["marks"] is not None else -1, reverse=True)


def performance_trend(student):
    marks = sorted(student.marks, key=lambda item: item.id)
    if len(marks) < 2:
        return {"label": "Data unavailable", "delta": None}
    midpoint = max(1, len(marks) // 2)
    earlier = mean(mark.percentage for mark in marks[:midpoint])
    recent = mean(mark.percentage for mark in marks[midpoint:])
    delta = round(recent - earlier, 1)
    return {"label": "Improving" if delta > 2 else "Declining" if delta < -2 else "Stable", "delta": delta}


def _insights(students, departments, average_attendance, average_marks, at_risk):
    insights = []
    if departments:
        strongest = max(departments, key=lambda row: row["marks"] if row["marks"] is not None else -1)
        weakest_attendance = min(departments, key=lambda row: row["attendance"] if row["attendance"] is not None else 101)
        insights.append({"title": f"{strongest['code']} has the strongest recorded marks", "severity": "LOW", "evidence": f"Average marks: {strongest['marks']}% across {strongest['students']} students.", "explanation": "The department average is the highest among departments with recorded marks.", "action": "Review the department's recorded practices and share effective academic approaches where appropriate."})
        if weakest_attendance["attendance"] is not None and average_attendance is not None and weakest_attendance["attendance"] < average_attendance - 5:
            insights.append({"title": f"Attendance is lower in {weakest_attendance['code']}", "severity": "MEDIUM", "evidence": f"{weakest_attendance['attendance']}% department attendance versus {average_attendance}% campus attendance.", "explanation": "The department is more than five percentage points below the campus average in recorded attendance.", "action": "Review affected sections and monitor the next recorded attendance period."})
    if students and at_risk:
        risk_rate = round(at_risk / len(students) * 100, 1)
        severity = "HIGH" if risk_rate >= 30 else "MEDIUM"
        insights.append({"title": "Early-support queue needs review", "severity": severity, "evidence": f"{at_risk} of {len(students)} students ({risk_rate}%) have medium or high model signals.", "explanation": "The existing risk model classified these records as medium or high; this is a support signal, not a decision.", "action": "Review student profiles with faculty and use human-led support planning."})
    declining = sum(performance_trend(student)["label"] == "Declining" for student in students)
    if declining:
        insights.append({"title": "Recent recorded performance is declining for some students", "severity": "MEDIUM", "evidence": f"{declining} student records have a negative recent-versus-earlier mark average.", "explanation": "The comparison uses the ordered mark records currently stored for each student.", "action": "Inspect affected subjects and schedule targeted academic follow-up."})
    return insights or [{"title": "Not enough evidence for an alert", "severity": "LOW", "evidence": "Available records do not support a stronger campus-level finding.", "explanation": "The command center only raises findings supported by stored data.", "action": "Continue recording academic and attendance activity."}]


def build_campus_command_center(students, faculties, departments, attendance_records, marks, assignments, risk_predictions):
    total = len(students)
    average_marks = _percent(mean(student.average_grade for student in students)) if students else None
    average_attendance = _percent(mean(student.attendance for student in students)) if students else None
    risks_by_student = {student.id: risk_model.predict(student) for student in students}
    trends_by_student = {student.id: performance_trend(student) for student in students}
    readiness_by_student = {student.id: build_career_twin(student).get("readiness_score") for student in students}
    risks = list(risks_by_student.values())
    at_risk = sum(item["level"] in {"MEDIUM", "HIGH"} for item in risks)
    trends = list(trends_by_student.values())
    improving = sum(item["label"] == "Improving" for item in trends)
    declining = sum(item["label"] == "Declining" for item in trends)
    readiness_values = list(readiness_by_student.values())
    placement_readiness = _percent(mean(readiness_values)) if readiness_values and all(item is not None for item in readiness_values) else None
    risk_health = round((1 - mean(item["score"] for item in risks) / 100) * 100, 1) if risks else None
    activity = len(attendance_records) + len(marks) + len(assignments)
    activity_score = min(100, round(activity / max(1, total) * 10, 1)) if total else None
    components = {
        "Academic Performance": average_marks,
        "Attendance": average_attendance,
        "Risk Health": risk_health,
        "Placement Readiness": placement_readiness,
        "Faculty/Academic Activity": activity_score,
    }
    available = [value for value in components.values() if value is not None]
    intelligence_score = round(mean(available), 1) if available else None
    department_rows = _department_rows(students, risks_by_student, readiness_by_student, trends_by_student)

    attendance_dates = defaultdict(list)
    for record in attendance_records:
        attendance_dates[record.attendance_date.isoformat()].append(int(record.present))
    attendance_labels = sorted(attendance_dates)
    attendance_values = [round(mean(attendance_dates[label]) * 100, 1) for label in attendance_labels]
    attendance_chart = go.Figure(go.Scatter(x=attendance_labels, y=attendance_values, mode="lines+markers", line={"color": "#277a78", "width": 3}))
    attendance_chart.update_layout(**_layout(), yaxis={"range": [0, 100], "ticksuffix": "%", "showgrid": True}, xaxis={"showgrid": False, "tickangle": -30})

    mark_labels = [mark.id for mark in sorted(marks, key=lambda item: item.id)]
    mark_values = [round(mark.percentage, 1) for mark in sorted(marks, key=lambda item: item.id)]
    academic_chart = go.Figure(go.Scatter(x=mark_labels, y=mark_values, mode="lines+markers", line={"color": "#e36b4f", "width": 3}))
    academic_chart.update_layout(**_layout(), yaxis={"range": [0, 100], "ticksuffix": "%", "showgrid": True}, xaxis={"title": "Recorded assessment order", "showgrid": False})

    risk_dates = defaultdict(list)
    for prediction in risk_predictions:
        if prediction.created_at:
            risk_dates[prediction.created_at.date().isoformat()].append(prediction.score)
    risk_labels = sorted(risk_dates)
    risk_values = [round(mean(risk_dates[label]), 1) for label in risk_labels]
    risk_chart = go.Figure(go.Scatter(x=risk_labels, y=risk_values, mode="lines+markers", line={"color": "#e2a84b", "width": 3}))
    risk_chart.update_layout(**_layout(), yaxis={"range": [0, 100], "ticksuffix": "", "showgrid": True}, xaxis={"showgrid": False, "tickangle": -30})

    return {"score": intelligence_score, "score_components": components, "score_note": "Equal weighting across available components; unavailable components are excluded.", "total_students": total, "average_marks": average_marks, "average_attendance": average_attendance, "at_risk": at_risk, "improving": improving, "declining": declining, "placement_readiness": placement_readiness, "faculty_activity": activity, "faculty_count": len(faculties), "departments": department_rows, "insights": _insights(students, department_rows, average_attendance, average_marks, at_risk), "charts": {"academic": _json(academic_chart), "attendance": _json(attendance_chart), "risk": _json(risk_chart)}, "availability": {"assignment_trend": False, "placement_trend": False}}


def answer_campus_question(question, analytics):
    question = (question or "").strip().lower()
    departments = analytics["departments"]
    if not question:
        return {"answer": "Ask about attendance, departments, improvement, risk, or placement readiness.", "evidence": []}
    if "department" in question and ("attention" in question or "need" in question or "weak" in question):
        row = min(departments, key=lambda item: (item["attendance"] if item["attendance"] is not None else 101, -(item["at_risk"]))) if departments else None
        if row:
            return {"answer": f"{row['name']} ({row['code']}) currently needs the most attention based on the lowest recorded attendance among departments: {row['attendance']}%.", "evidence": [f"Department: {row['name']}", f"Attendance: {row['attendance']}%", f"At-risk students: {row['at_risk']}"]}
    if "attendance" in question:
        return {"answer": f"The current recorded campus attendance average is {analytics['average_attendance']}%.", "evidence": [f"Attendance records used: {analytics['faculty_activity']}", f"Average attendance: {analytics['average_attendance']}%"]}
    if "improv" in question:
        return {"answer": f"{analytics['improving']} student records show an improving recent mark trend; {analytics['declining']} show a declining trend.", "evidence": [f"Improving: {analytics['improving']}", f"Declining: {analytics['declining']}"]}
    if "risk" in question:
        return {"answer": f"The existing risk model currently flags {analytics['at_risk']} students in medium or high groups.", "evidence": [f"At-risk count: {analytics['at_risk']}", f"Total students: {analytics['total_students']}"]}
    if "academic risk" in question or "major risk" in question:
        highest = max(departments, key=lambda item: item["at_risk"]) if departments else None
        return {"answer": f"The major recorded academic risk is the medium/high model queue: {analytics['at_risk']} students. The department with the largest recorded queue is {highest['code']} with {highest['at_risk']} students." if highest else f"The existing risk model currently flags {analytics['at_risk']} students in medium or high groups.", "evidence": [f"At-risk students: {analytics['at_risk']}", f"Largest department queue: {highest['code']} ({highest['at_risk']})" if highest else "Department risk: Data unavailable"]}
    if "placement" in question or "readiness" in question:
        return {"answer": f"Recorded career-twin readiness averages {analytics['placement_readiness']}%. A dated placement trend is Data unavailable because no placement-history records exist.", "evidence": [f"Readiness: {analytics['placement_readiness']}%", "Placement trend: Data unavailable"]}
    strongest = max(departments, key=lambda item: item["marks"] if item["marks"] is not None else -1) if departments else None
    return {"answer": f"The strongest department by recorded average marks is {strongest['name']} at {strongest['marks']}%." if strongest else "There is not enough recorded department data to answer that question.", "evidence": [f"Department average: {strongest['marks']}%" if strongest else "Department average: Data unavailable"]}

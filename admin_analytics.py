import json
from collections import defaultdict

import plotly
import plotly.graph_objects as go

from career_twin import build_career_twin
from recommendations import risk_model


COLORS = ["#277a78", "#e36b4f", "#e2a84b", "#60728a", "#5a9c7b", "#b56b9a"]


def _figure_json(figure):
    return json.dumps(figure, cls=plotly.utils.PlotlyJSONEncoder)


def _base_layout(height=280):
    return {"height": height, "paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "rgba(0,0,0,0)", "font": {"family": "DM Sans", "color": "#17252c"}, "margin": {"l": 0, "r": 12, "t": 12, "b": 42}}


def build_admin_analytics(students):
    department_marks = defaultdict(list)
    department_attendance = defaultdict(list)
    subject_marks = defaultdict(list)
    attendance_by_date = defaultdict(list)
    risk_counts = {"LOW": 0, "MEDIUM": 0, "HIGH": 0}
    readiness_by_career = defaultdict(list)
    skill_gap_counts = defaultdict(int)
    attention = []

    for student in students:
        risk = risk_model.predict(student)
        risk_counts[risk["level"]] += 1
        if risk["level"] in {"MEDIUM", "HIGH"}:
            attention.append({"student": student, "risk": risk})
        department_marks[student.department.code].append(student.average_grade)
        for attendance in student.attendances:
            department_attendance[student.department.code].append(int(attendance.present))
            attendance_by_date[attendance.attendance_date.isoformat()].append(int(attendance.present))
        for mark in student.marks:
            subject_marks[mark.subject.name].append(mark.percentage)
        twin = build_career_twin(student)
        readiness_by_career[twin["career"]].append(twin["readiness_score"])
        for missing_skill in twin["missing_skills"]:
            skill_gap_counts[missing_skill] += 1

    department_labels = sorted(department_marks)
    department_scores = [round(sum(department_marks[label]) / len(department_marks[label]), 1) for label in department_labels]
    department_performance = go.Figure(go.Bar(x=department_labels, y=department_scores, marker_color=COLORS[:len(department_labels)], text=[f"{value:.0f}%" for value in department_scores], textposition="auto"))
    department_performance.update_layout(**_base_layout(), yaxis=dict(range=[0, 100], ticksuffix="%", showgrid=True, gridcolor="#e9ece7"), xaxis=dict(showgrid=False))

    trend_dates = sorted(attendance_by_date)
    trend_scores = [round(sum(attendance_by_date[item]) / len(attendance_by_date[item]) * 100, 1) for item in trend_dates]
    attendance_trend = go.Figure(go.Scatter(x=trend_dates, y=trend_scores, mode="lines+markers", line=dict(color="#277a78", width=3), marker=dict(size=7)))
    attendance_trend.update_layout(**_base_layout(), yaxis=dict(range=[0, 100], ticksuffix="%", showgrid=True, gridcolor="#e9ece7"), xaxis=dict(showgrid=False, tickangle=-30))

    risk_distribution = go.Figure(go.Pie(labels=["Low", "Medium", "High"], values=[risk_counts["LOW"], risk_counts["MEDIUM"], risk_counts["HIGH"]], hole=0.58, marker=dict(colors=["#5a9c7b", "#e2a84b", "#e36b4f"]), textinfo="label+value"))
    risk_distribution.update_layout(**_base_layout(280), showlegend=False)

    subject_labels = sorted(subject_marks)
    subject_scores = [round(sum(subject_marks[label]) / len(subject_marks[label]), 1) for label in subject_labels]
    subject_performance = go.Figure(go.Bar(x=subject_scores, y=subject_labels, orientation="h", marker_color="#60728a", text=[f"{value:.0f}%" for value in subject_scores], textposition="auto"))
    subject_performance.update_layout(**_base_layout(320), xaxis=dict(range=[0, 100], showticklabels=False, showgrid=False), yaxis=dict(showgrid=False, autorange="reversed"))

    career_labels = sorted(readiness_by_career)
    career_scores = [round(sum(readiness_by_career[label]) / len(readiness_by_career[label]), 1) for label in career_labels]
    career_readiness = go.Figure(go.Bar(x=career_scores, y=career_labels, orientation="h", marker_color="#b56b9a", text=[f"{value:.0f}%" for value in career_scores], textposition="auto"))
    career_readiness.update_layout(**_base_layout(320), xaxis=dict(range=[0, 100], showticklabels=False, showgrid=False), yaxis=dict(showgrid=False, autorange="reversed"))

    gap_labels = sorted(skill_gap_counts, key=skill_gap_counts.get, reverse=True)[:8]
    gap_scores = [skill_gap_counts[label] for label in gap_labels]
    skill_gaps = go.Figure(go.Bar(x=gap_scores, y=gap_labels, orientation="h", marker_color="#e36b4f", text=gap_scores, textposition="auto"))
    skill_gaps.update_layout(**_base_layout(320), xaxis=dict(showgrid=False, dtick=1), yaxis=dict(showgrid=False, autorange="reversed"))

    return {
        "total_students": len(students),
        "average_attendance": round(sum(student.attendance for student in students) / len(students), 1) if students else 0,
        "average_marks": round(sum(student.average_grade for student in students) / len(students), 1) if students else 0,
        "career_readiness": round(sum(score for scores in readiness_by_career.values() for score in scores) / sum(len(scores) for scores in readiness_by_career.values()), 1) if readiness_by_career else 0,
        "risk_counts": risk_counts,
        "attention": sorted(attention, key=lambda row: row["risk"]["score"], reverse=True),
        "charts": {
            "department_performance": _figure_json(department_performance),
            "attendance_trends": _figure_json(attendance_trend),
            "risk_distribution": _figure_json(risk_distribution),
            "subject_performance": _figure_json(subject_performance),
            "career_readiness": _figure_json(career_readiness),
            "skill_gaps": _figure_json(skill_gaps),
        },
    }


def build_campus_insight(analytics):
    counts = analytics["risk_counts"]
    total = analytics["total_students"]
    if not total:
        return "There are no students in the current filter, so CampusMind cannot produce an aggregate insight."
    risk_rate = round((counts["MEDIUM"] + counts["HIGH"]) / total * 100)
    return (
        f"Across {total} students, average attendance is {analytics['average_attendance']:.0f}% and average marks are {analytics['average_marks']:.0f}%. "
        f"{risk_rate}% are currently in medium or high risk groups, while average career readiness is {analytics['career_readiness']:.0f}%. "
        "Use the attention list to prioritize human follow-up; these aggregates are support signals, not decisions."
    )


def build_campus_pulse(students):
    analytics = build_admin_analytics(students)
    department_health = defaultdict(list)
    subject_marks = defaultdict(list)
    for student in students:
        health = student.attendance * 0.30 + student.average_grade * 0.40 + student.engagement * 0.15 + student.wellbeing * 0.15
        department_health[student.department.code].append(health)
        for mark in student.marks:
            subject_marks[mark.subject.name].append(mark.percentage)

    health_labels = sorted(department_health)
    health_scores = [round(sum(department_health[label]) / len(department_health[label]), 1) for label in health_labels]
    academic_health = go.Figure(go.Bar(x=health_labels, y=health_scores, marker_color="#277a78", text=[f"{value:.0f}%" for value in health_scores], textposition="auto"))
    academic_health.update_layout(**_base_layout(), yaxis=dict(range=[0, 100], ticksuffix="%", showgrid=True, gridcolor="#e9ece7"), xaxis=dict(showgrid=False))

    challenging_labels = sorted(subject_marks, key=lambda label: sum(subject_marks[label]) / len(subject_marks[label]))[:6]
    challenging_scores = [round(sum(subject_marks[label]) / len(subject_marks[label]), 1) for label in challenging_labels]
    challenging_subjects = go.Figure(go.Bar(x=challenging_scores, y=challenging_labels, orientation="h", marker_color="#e36b4f", text=[f"{value:.0f}%" for value in challenging_scores], textposition="auto"))
    challenging_subjects.update_layout(**_base_layout(320), xaxis=dict(range=[0, 100], showticklabels=False, showgrid=False), yaxis=dict(showgrid=False, autorange="reversed"))

    risk_distribution = go.Figure(go.Pie(labels=["Low", "Medium", "High"], values=[analytics["risk_counts"]["LOW"], analytics["risk_counts"]["MEDIUM"], analytics["risk_counts"]["HIGH"]], hole=0.58, marker=dict(colors=["#5a9c7b", "#e2a84b", "#e36b4f"]), textinfo="label+value"))
    risk_distribution.update_layout(**_base_layout(280), showlegend=False)
    health_average = round(sum(department_health[label][index] for label in department_health for index in range(len(department_health[label]))) / len(students), 1) if students else 0
    return {
        "academic_health": health_average,
        "attendance": analytics["average_attendance"],
        "career_readiness": analytics["career_readiness"],
        "students_at_risk": analytics["risk_counts"]["MEDIUM"] + analytics["risk_counts"]["HIGH"],
        "total_students": len(students),
        "challenging_subject": challenging_labels[0] if challenging_labels else "No subject data",
        "charts": {
            "academic_health": _figure_json(academic_health),
            "attendance_trend": analytics["charts"]["attendance_trends"],
            "career_readiness": analytics["charts"]["career_readiness"],
            "students_at_risk": _figure_json(risk_distribution),
            "challenging_subjects": _figure_json(challenging_subjects),
            "department_performance": analytics["charts"]["department_performance"],
        },
    }


def build_pulse_insight(pulse):
    if not pulse["total_students"]:
        return "There is not enough aggregate data in the current campus view to generate an insight."
    return (
        f"Across {pulse['total_students']} students, academic health is {pulse['academic_health']:.0f}% and attendance is {pulse['attendance']:.0f}%. "
        f"{pulse['students_at_risk']} students are in medium or high risk groups, career readiness averages {pulse['career_readiness']:.0f}%, "
        f"and {pulse['challenging_subject']} is the most challenging subject by average marks."
    )

import json
from collections import defaultdict
from statistics import mean, pstdev

import numpy as np
from sklearn.ensemble import IsolationForest


def _change_percent(previous, current):
    if previous in (None, 0):
        return None
    return round((current - previous) / abs(previous) * 100, 1)


def calculate_severity(change_percent, direction="decline"):
    if change_percent is None:
        return "INFORMATIONAL"
    magnitude = abs(change_percent)
    if direction == "decline" and change_percent <= -10:
        return "CRITICAL"
    if direction == "decline" and change_percent <= -5:
        return "HIGH"
    if direction == "decline" and change_percent <= -3:
        return "MEDIUM"
    if direction == "anomaly" and magnitude >= 25:
        return "HIGH"
    return "INFORMATIONAL"


def prepare_data(students, attendance_records, marks, assignments):
    student_ids = {student.id for student in students}
    return {
        "students": students,
        "student_ids": student_ids,
        "attendance": [record for record in attendance_records if record.student_id in student_ids],
        "marks": [mark for mark in marks if mark.student_id in student_ids],
        "assignments": [item for item in assignments if item.student_id in student_ids],
    }


def _alert(alert_type, title, severity, metric, department, section, previous, current, history, explanation, recommendation, evidence):
    change = _change_percent(previous, current)
    scope = f"{department.code if department else 'CAMPUS'}:{section or 'ALL'}"
    key = f"{alert_type}:{scope}:{metric}:{title}:{round(previous, 2)}:{round(current, 2)}"
    return {"alert_key": key, "alert_type": alert_type, "title": title, "severity": severity, "metric": metric, "department_id": department.id if department else None, "department_name": department.name if department else "Campus-wide", "section": section or "All sections", "previous_value": round(previous, 1), "current_value": round(current, 1), "change_percent": _change_percent(previous, current), "historical_values": history, "explanation": explanation, "recommendation": recommendation, "supporting_data": evidence}


def _period_values(records, value_getter, date_getter=None):
    if date_getter:
        grouped = defaultdict(list)
        for record in records:
            grouped[date_getter(record)].append(value_getter(record))
        ordered = sorted((key, mean(values)) for key, values in grouped.items())
    else:
        ordered = [(str(index + 1), value_getter(record)) for index, record in enumerate(sorted(records, key=lambda item: item.id))]
    if len(ordered) < 4:
        return None
    midpoint = len(ordered) // 2
    previous = mean(value for _, value in ordered[:midpoint])
    current = mean(value for _, value in ordered[midpoint:])
    return previous, current, [{"period": label, "value": round(value, 1)} for label, value in ordered]


def detect_anomalies(data):
    students = data["students"]
    alerts = []
    department_groups = defaultdict(list)
    for student in students:
        department_groups[student.department_id].append(student)
    departments = {student.department_id: student.department for student in students}

    for department_id, members in department_groups.items():
        department = departments[department_id]
        member_ids = {student.id for student in members}
        for section in sorted({student.section for student in members}):
            section_ids = {student.id for student in members if student.section == section}
            attendance = [record for record in data["attendance"] if record.student_id in section_ids]
            period = _period_values(attendance, lambda record: int(record.present), lambda record: record.attendance_date.isoformat())
            if period:
                previous, current, history = period
                previous *= 100
                current *= 100
                change = _change_percent(previous, current)
                if change is not None and change <= -3:
                    alerts.append(_alert("ATTENDANCE", f"Attendance decline detected in {department.code} Section {section}", calculate_severity(change), "Attendance", department, section, previous, current, history, f"Recorded attendance changed from {previous:.1f}% in the earlier date period to {current:.1f}% in the later date period. The comparison uses {len(attendance)} attendance records across {len(history)} recorded dates.", "Review attendance records for the affected section and coordinate with the responsible faculty or mentor.", [f"Attendance records: {len(attendance)}", f"Recorded dates: {len(history)}", f"Previous period: {previous:.1f}%", f"Current period: {current:.1f}%"]))

        subject_groups = defaultdict(list)
        for mark in data["marks"]:
            if mark.student_id in member_ids:
                subject_groups[mark.subject_id].append(mark)
        for subject_id, subject_marks in subject_groups.items():
            period = _period_values(subject_marks, lambda mark: mark.percentage)
            if period:
                previous, current, history = period
                change = _change_percent(previous, current)
                subject_name = subject_marks[0].subject.name
                if change is not None and change <= -5:
                    alerts.append(_alert("SUBJECT_PERFORMANCE", f"Recorded performance decline in {subject_name}", calculate_severity(change), "Average marks", department, "All sections", previous, current, history, f"The ordered assessment records for {subject_name} moved from {previous:.1f}% in the earlier recorded group to {current:.1f}% in the later recorded group. Marks have no assessment date, so this is an order-based comparison.", "Review the affected subject assessments and coordinate an academic support review with the subject faculty.", [f"Marks analyzed: {len(subject_marks)}", f"Subject: {subject_name}", f"Previous recorded group: {previous:.1f}%", f"Current recorded group: {current:.1f}%"]))

    daily = defaultdict(list)
    for record in data["attendance"]:
        daily[record.attendance_date.isoformat()].append(int(record.present))
    daily_values = [mean(values) * 100 for _, values in sorted(daily.items())]
    if len(daily_values) >= 8:
        scores = np.array(daily_values).reshape(-1, 1)
        model = IsolationForest(contamination="auto", random_state=42).fit(scores)
        labels = model.predict(scores)
        for index, label in enumerate(labels):
            if label == -1:
                baseline = mean(value for position, value in enumerate(daily_values) if position != index)
                current = daily_values[index]
                if abs(current - baseline) >= 10:
                    change = _change_percent(baseline, current)
                    alerts.append(_alert("ANOMALY", f"Unusual attendance rate on recorded date {sorted(daily)[index]}", calculate_severity(change, "anomaly"), "Daily attendance rate", None, None, baseline, current, [{"period": label, "value": round(value, 1)} for label, value in zip(sorted(daily), daily_values)], f"Isolation Forest marked this recorded daily attendance rate as unusual relative to the other {len(daily_values) - 1} recorded dates. This flags unusual data behavior; it does not explain why it occurred.", "Validate the source attendance records and investigate data quality with the responsible administrator before taking action.", [f"Recorded dates: {len(daily_values)}", f"Baseline excluding date: {baseline:.1f}%", f"Flagged date value: {current:.1f}%"]))
    return alerts


def explain_anomaly(alert):
    return {"what_changed": alert["title"], "comparison": f"Previous: {alert['previous_value']} | Current: {alert['current_value']} | Change: {alert['change_percent']}%", "why_flagged": alert["explanation"], "supporting_data": alert["supporting_data"], "recommended_action": alert["recommendation"]}

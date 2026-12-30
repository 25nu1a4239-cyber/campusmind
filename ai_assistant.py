import requests
from statistics import mean


def _subject_averages(student):
    grouped = {}
    for mark in student.marks:
        grouped.setdefault(mark.subject.name, []).append(mark.percentage)
    return sorted(
        [(name, sum(scores) / len(scores)) for name, scores in grouped.items()],
        key=lambda item: item[1],
    )


def build_student_context(student):
    subject_averages = _subject_averages(student)
    recent_marks = sorted(student.marks, key=lambda item: item.id, reverse=True)[:6]
    pending = sorted(
        [assignment for assignment in student.assignments if assignment.status != "submitted"],
        key=lambda item: item.due_date,
    )
    plan_tasks = sorted(student.study_plan_tasks, key=lambda item: item.day_number)
    return {
        "profile": {
            "program": student.program,
            "year": student.year,
            "section": student.section,
            "career_goal": student.career_goal,
            "skills": student.skill_list,
        },
        "signals": {
            "attendance_percentage": round(student.attendance, 1),
            "average_marks": round(student.average_grade, 1),
            "weak_subjects": [{"subject": name, "average": round(average, 1)} for name, average in subject_averages[:3]],
            "recent_marks": [{"subject": mark.subject.name, "assessment": mark.assessment_name, "percentage": round(mark.percentage, 1)} for mark in recent_marks],
            "pending_assignments": [{"subject": assignment.subject.name, "title": assignment.title, "due_date": assignment.due_date.isoformat()} for assignment in pending],
            "study_plan": [{"day": task.day_label, "subject": task.subject, "topic": task.topic, "duration_minutes": task.duration_minutes, "completed": task.is_completed} for task in plan_tasks],
        },
    }


def _local_response(question, context):
    question_lower = question.lower()
    signals = context["signals"]
    weak_subjects = signals["weak_subjects"]
    pending = signals["pending_assignments"]
    plan = [task for task in signals["study_plan"] if not task["completed"]]
    if "risk" in question_lower:
        return f"Your stored signals show {signals['attendance_percentage']:.0f}% attendance and an average mark of {signals['average_marks']:.0f}%. The subjects currently needing the most attention are {', '.join(item['subject'] for item in weak_subjects) or 'not available from your records'}."
    if "today" in question_lower or "study" in question_lower:
        if plan:
            task = plan[0]
            return f"Your next stored study-plan task is {task['subject']}: {task['topic']} for {task['duration_minutes']} minutes. It is the most specific next step currently recorded."
        if weak_subjects:
            return f"Your records point to {weak_subjects[0]['subject']} as the weakest recorded subject at {weak_subjects[0]['average']:.0f}%. Start with one focused 35-minute review block."
    if "which subject" in question_lower or "attention" in question_lower:
        if weak_subjects:
            return f"Based on recorded marks, start with {weak_subjects[0]['subject']} at {weak_subjects[0]['average']:.0f}%. This is a comparison of your stored marks, not a judgment about your ability."
    if "java" in question_lower and not any("java" in item["subject"].lower() for item in signals["recent_marks"]):
        return "Java is not present in your current stored subjects or recent assessments, so I cannot create a database-grounded Java revision plan yet."
    if pending:
        return f"I can work from your stored profile. The nearest pending assignment is {pending[0]['title']} for {pending[0]['subject']}, due {pending[0]['due_date']}."
    return "I am running in local demo mode. I can answer from your stored attendance, marks, assignments, skills, career goal, and study plan. Ask about one of those records for a grounded next step."


def ask_assistant(question, student, api_key="", model="gpt-4o-mini", base_url="https://api.openai.com/v1", history=None):
    context = build_student_context(student)
    if not api_key:
        return _local_response(question, context)
    system_prompt = (
        "You are CampusMind, a concise student success coach. Use only the supplied student context. "
        "Do not invent courses, marks, assignments, skills, deadlines, or study-plan tasks. If the data does not answer the question, say that clearly. "
        "Do not diagnose medical conditions or guarantee academic outcomes. Give practical, bounded suggestions."
    )
    messages = [{"role": "system", "content": system_prompt}]
    for item in (history or [])[-6:]:
        messages.extend([
            {"role": "user", "content": item.question},
            {"role": "assistant", "content": item.answer},
        ])
    messages.append({"role": "user", "content": f"Student context (database records): {context}\nQuestion: {question}"})
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": messages, "temperature": 0.2},
            timeout=20,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    except (requests.RequestException, KeyError, IndexError, TypeError):
        return "The AI service is temporarily unavailable. Your question was not lost; try again, or use the data-backed study plan and dashboard recommendations."


FEEDBACK_TYPES = (
    "General Academic Feedback", "Positive Feedback", "Improvement Feedback", "Attendance Feedback",
    "Performance Feedback", "Assignment Feedback", "Exam Feedback", "Encouragement Feedback",
    "Parent Meeting Feedback", "Semester Feedback",
)
FEEDBACK_TONES = ("Professional", "Friendly", "Encouraging", "Concise", "Detailed")
FEEDBACK_LENGTHS = ("Short", "Medium", "Detailed")


def _subject_records(student, subject=None):
    marks = [mark for mark in student.marks if subject is None or mark.subject_id == subject.id]
    assignments = [item for item in student.assignments if subject is None or item.subject_id == subject.id]
    grouped = {}
    for mark in marks:
        grouped.setdefault(mark.subject.name, []).append(mark.percentage)
    return marks, assignments, grouped


def build_feedback_snapshot(student, subject=None, risk=None, trend=None):
    marks, assignments, grouped = _subject_records(student, subject)
    subject_scores = sorted(((name, mean(scores)) for name, scores in grouped.items()), key=lambda item: item[1])
    submitted = sum(item.status.lower() == "submitted" for item in assignments)
    assignment_completion = round(submitted / len(assignments) * 100, 1) if assignments else None
    snapshot = {
        "attendance": round(sum(item.present for item in student.attendances if subject is None or item.subject_id == subject.id) / len([item for item in student.attendances if subject is None or item.subject_id == subject.id]) * 100, 1) if [item for item in student.attendances if subject is None or item.subject_id == subject.id] else None,
        "average_marks": round(mean(mark.percentage for mark in marks), 1) if marks else None,
        "assignment_completion": assignment_completion,
        "trend": trend or {"label": "Data unavailable", "delta": None},
        "strongest_subject": {"name": subject_scores[-1][0], "average": round(subject_scores[-1][1], 1)} if subject_scores else None,
        "attention_subject": {"name": subject_scores[0][0], "average": round(subject_scores[0][1], 1)} if subject_scores else None,
        "risk_level": risk.get("level") if risk else None,
        "subject": subject.name if subject else None,
        "marks_count": len(marks),
        "assignments_count": len(assignments),
    }
    return snapshot


def _value(snapshot, key, suffix=""):
    value = snapshot.get(key)
    return "Data unavailable" if value is None else f"{value}{suffix}"


def _feedback_fallback(student, snapshot, feedback_type, tone, length):
    trend_label = snapshot["trend"].get("label", "Data unavailable")
    strongest = snapshot["strongest_subject"]["name"] if snapshot.get("strongest_subject") else None
    attention = snapshot["attention_subject"]["name"] if snapshot.get("attention_subject") else None
    strengths = []
    improvements = []
    recommendations = []
    if strongest:
        strengths.append(f"Strongest recorded subject: {strongest}.")
    if snapshot.get("assignment_completion") is not None and snapshot["assignment_completion"] >= 75:
        strengths.append("Assignment completion is strong in the available records.")
    if snapshot.get("attendance") is not None and snapshot["attendance"] >= 75:
        strengths.append("Attendance is consistent in the available records.")
    if not strengths:
        strengths.append("Academic strengths are not available from the selected records.")
    if attention and attention != strongest:
        improvements.append(f"Give additional attention to {attention} based on recorded subject averages.")
    if snapshot.get("attendance") is not None and snapshot["attendance"] < 75:
        improvements.append("Work toward more consistent attendance.")
    if snapshot.get("assignment_completion") is not None and snapshot["assignment_completion"] < 75:
        improvements.append("Complete more of the recorded assignments.")
    if not improvements:
        improvements.append("No specific improvement area is available from the selected records.")
    if attention:
        recommendations.append(f"Use targeted practice for {attention}.")
    if trend_label == "Improving":
        recommendations.append("Continue the consistency reflected in the recent performance trend.")
    else:
        recommendations.append("Review the recorded assessments and choose one focused next step.")
    if tone == "Friendly":
        opening = "You are making useful progress in the records available here."
    elif tone == "Encouraging":
        opening = "Keep building on the academic signals shown in your records."
    elif tone == "Concise":
        opening = "Your academic records show a clear next step."
    else:
        opening = "This feedback is based only on the selected academic records."
    final = f"{opening}"
    if strongest:
        final += f" Your strongest recorded area is {strongest}."
    if attention:
        final += f" Continue developing {attention} through focused practice."
    if trend_label != "Data unavailable":
        final += f" The recorded performance trend is {trend_label.lower()}."
    final += " Use the recommendations below as practical academic next steps."
    if length == "Short":
        final = " ".join(final.split(" ")[:45]).rstrip(".,") + "."
    elif length == "Detailed":
        final += " Faculty review is required before this draft is shared with the student."
    return {"strengths": strengths, "improvement_areas": improvements, "recommendations": recommendations, "feedback_text": final}


def generate_student_feedback(student, snapshot, feedback_type, tone, length, api_key="", model="gpt-4o-mini", base_url="https://api.openai.com/v1"):
    fallback = _feedback_fallback(student, snapshot, feedback_type, tone, length)
    if not api_key:
        return fallback
    prompt = (
        "Create academic feedback from ONLY this JSON database snapshot. Return strict JSON with arrays strengths, improvement_areas, recommendations and string feedback_text. "
        "Never invent facts, statistics, topics, personal circumstances, family, health, mental-health, or financial claims. Use 'Data unavailable' when needed. "
        f"Feedback type: {feedback_type}. Tone: {tone}. Length: {length}. Snapshot: {snapshot}"
    )
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "system", "content": "You are a cautious faculty feedback assistant."}, {"role": "user", "content": prompt}], "temperature": 0.35},
            timeout=20,
        )
        response.raise_for_status()
        import json
        result = json.loads(response.json()["choices"][0]["message"]["content"])
        if not all(isinstance(result.get(key), list if key != "feedback_text" else str) for key in ("strengths", "improvement_areas", "recommendations", "feedback_text")):
            return fallback
        unsupported = ("medical", "mental health", "depression", "anxiety", "family problem", "financial", "personal problem", "health condition")
        combined = " ".join([result["feedback_text"], *result["strengths"], *result["improvement_areas"], *result["recommendations"]]).lower()
        if any(term in combined for term in unsupported):
            return fallback
        return result
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        return fallback

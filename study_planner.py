from collections import defaultdict


def _subject_signals(student):
    signals = defaultdict(lambda: {"name": "", "marks": [], "present": 0, "attendance_total": 0, "assignments": []})
    for mark in student.marks:
        signal = signals[mark.subject_id]
        signal["name"] = mark.subject.name
        signal["marks"].append(mark.percentage)
    for record in student.attendances:
        signal = signals[record.subject_id]
        signal["name"] = record.subject.name
        signal["present"] += int(record.present)
        signal["attendance_total"] += 1
    for subject in student.department.subjects:
        signals[subject.id]["name"] = subject.name
    for assignment in student.assignments:
        signals[assignment.subject_id]["name"] = assignment.subject.name
        if assignment.status != "submitted":
            signals[assignment.subject_id]["assignments"].append(assignment)
    return list(signals.values())


def _average(values):
    return sum(values) / len(values) if values else 0


def build_personalized_plan(student):
    """Create seven bounded, subject-specific tasks from stored academic signals."""
    signals = _subject_signals(student)
    signals = [signal for signal in signals if signal["name"]]
    if not signals:
        signals = [{"name": "Current subjects", "marks": [], "present": 0, "attendance_total": 0, "assignments": []}]

    def need_score(signal):
        average = _average(signal["marks"]) if signal["marks"] else 100
        attendance = signal["present"] / signal["attendance_total"] * 100 if signal["attendance_total"] else 100
        return (100 - average) + (100 - attendance) + len(signal["assignments"]) * 8

    ranked = sorted(signals, key=need_score, reverse=True)
    tasks = []
    for day_number in range(1, 8):
        signal = ranked[(day_number - 1) % len(ranked)]
        average = _average(signal["marks"])
        attendance = signal["present"] / signal["attendance_total"] * 100 if signal["attendance_total"] else student.attendance
        pending = sorted(signal["assignments"], key=lambda item: item.due_date)
        if pending:
            assignment = pending[0]
            topic = "Break the next deliverable into a first completable section"
            priority, duration = "High", 40
            reason = f"{signal['name']} has a pending assignment due {assignment.due_date.strftime('%b %d')}."
        elif signal["marks"] and average < 70:
            topic = "Review the lowest-scoring concepts, then explain one corrected example"
            priority, duration = "High", 45
            reason = f"The recorded average for {signal['name']} is {average:.0f}%."
        elif signal["attendance_total"] and attendance < 75:
            topic = "Reconstruct missed class context from notes and list two questions"
            priority, duration = "High", 35
            reason = f"Recorded attendance for {signal['name']} is {attendance:.0f}%."
        elif day_number == 7:
            topic = f"Connect one {signal['name']} concept to your career goal: {student.career_goal}"
            priority, duration = "Low", 30
            reason = f"This links {signal['name']} to the stored career goal: {student.career_goal}."
        else:
            topic = "Complete one focused practice set and write down the remaining questions"
            priority, duration = "Medium", 35
            reason = f"This keeps {signal['name']} active while you build consistent coverage across subjects."
        tasks.append({"day_number": day_number, "day_label": f"Day {day_number}", "subject": signal["name"], "topic": topic, "duration_minutes": duration, "priority": priority, "reason": reason})
    return tasks

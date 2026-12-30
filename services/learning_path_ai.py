from collections import defaultdict
from statistics import mean


MIN_ASSESSMENTS_FOR_ANALYSIS = 2


def _assessment_trend(scores):
    if len(scores) < MIN_ASSESSMENTS_FOR_ANALYSIS:
        return {"label": "Insufficient data", "delta": None, "detail": "At least two recorded assessments are needed to compare performance."}
    midpoint = max(1, len(scores) // 2)
    earlier = mean(scores[:midpoint])
    recent = mean(scores[midpoint:])
    delta = round(recent - earlier, 1)
    if delta > 2:
        label = "Improving"
    elif delta < -2:
        label = "Declining"
    else:
        label = "Stable"
    return {"label": label, "delta": delta, "detail": f"Recent average is {recent:.1f}% versus {earlier:.1f}% earlier."}


def _priority(score, trend):
    if score is None:
        return "INSUFFICIENT"
    if score < 60 or (trend["delta"] is not None and trend["delta"] <= -5):
        return "HIGH"
    if score < 75 or (trend["delta"] is not None and trend["delta"] < 0):
        return "MEDIUM"
    return "LOW"


def analyze_student_performance(student):
    marks_by_subject = defaultdict(list)
    assignments_by_subject = defaultdict(list)
    for mark in student.marks:
        marks_by_subject[mark.subject].append(mark)
    for assignment in student.assignments:
        if assignment.score is not None:
            assignments_by_subject[assignment.subject].append(float(assignment.score))

    analyses = []
    for subject, marks in marks_by_subject.items():
        ordered = sorted(marks, key=lambda item: item.id)
        mark_scores = [round(mark.percentage, 1) for mark in ordered]
        assignment_scores = assignments_by_subject.get(subject, [])
        all_scores = mark_scores + [round(score, 1) for score in assignment_scores]
        score = round(mean(all_scores), 1) if all_scores else None
        trend = _assessment_trend(mark_scores)
        enough_data = len(mark_scores) >= MIN_ASSESSMENTS_FOR_ANALYSIS
        priority = _priority(score if enough_data else None, trend)
        sources = [f"{len(mark_scores)} recorded assessment(s)"]
        if assignment_scores:
            sources.append(f"{len(assignment_scores)} scored assignment(s)")
        analyses.append({
            "subject_id": subject.id,
            "subject": subject.name,
            "code": subject.code,
            "score": score,
            "mark_scores": mark_scores,
            "assignment_scores": [round(score, 1) for score in assignment_scores],
            "assessment_count": len(mark_scores),
            "trend": trend,
            "priority": priority,
            "enough_data": enough_data,
            "sources": sources,
            "analysis_level": "Subject-level; this database has no topic/unit field.",
        })

    analyses.sort(key=lambda item: (0 if item["priority"] == "HIGH" else 1 if item["priority"] == "MEDIUM" else 2 if item["priority"] == "LOW" else 3, item["score"] if item["score"] is not None else 999))
    priorities = [item for item in analyses if item["priority"] in {"HIGH", "MEDIUM", "LOW"}]
    for index, item in enumerate(priorities, 1):
        item["rank"] = index
        if item["priority"] == "HIGH":
            item["reason"] = f"{item['score']:.1f}% subject evidence and/or a declining recent trend require focused practice."
        elif item["priority"] == "MEDIUM":
            item["reason"] = f"{item['score']:.1f}% subject evidence suggests more practice would be useful."
        else:
            item["reason"] = f"{item['score']:.1f}% subject evidence is currently strong compared with the support thresholds."
    return {"subjects": analyses, "priorities": priorities, "has_sufficient_data": bool(priorities), "data_note": "Topic-level analysis is unavailable because recorded marks contain subject and assessment names, but no topic or unit field."}


def identify_priority_areas(analysis):
    return analysis["priorities"]


def generate_learning_path(area):
    subject = area["subject"]
    return [
        {"title": f"{subject} fundamentals", "description": f"Review the core concepts recorded for {subject} and make a short concept summary."},
        {"title": f"{subject} worked examples", "description": "Study worked examples from your course material and explain each solution in your own words."},
        {"title": f"{subject} guided practice", "description": "Solve basic and medium practice questions, then check each error against the relevant concept."},
        {"title": f"{subject} exam practice", "description": "Complete original exam-style questions under a short time limit and review the mistakes."},
        {"title": f"{subject} revision", "description": "Revisit the concepts behind missed questions and write a compact revision sheet."},
        {"title": f"{subject} mini assessment", "description": "Take the knowledge check and compare the result with the recorded baseline when available."},
    ]


def generate_study_session(area, minutes):
    minutes = int(minutes)
    if minutes not in {30, 60, 120, 180}:
        raise ValueError("Choose 30 minutes, 1 hour, 2 hours, or 3 hours.")
    subject = area["subject"]
    subject_key = subject.casefold()
    if "math" in subject_key or "graph" in subject_key:
        blocks = [
            (f"{subject} concept map", 0.34, f"Review one {subject} definition or theorem and write the conditions for using it."),
            (f"{subject} worked example", 0.25, f"Solve one guided {subject} example, showing every formula and reasoning step."),
            (f"{subject} problem set", 0.25, f"Complete {subject} problems without notes, then correct each calculation or reasoning error."),
            (f"{subject} formula revision", 0.16, f"Summarize the {subject} formulas you used and choose one problem type to retry."),
        ]
    elif any(term in subject_key for term in ("programming", "algorithm", "data structure", "java", "python")):
        blocks = [
            (f"{subject} concept review", 0.34, f"Review one {subject} concept and write its purpose, inputs, outputs, and constraints."),
            (f"{subject} code walkthrough", 0.25, f"Trace a {subject} example line by line and explain how the result is produced."),
            (f"{subject} coding practice", 0.25, f"Implement one small {subject} exercise, test edge cases, and record any errors."),
            (f"{subject} code revision", 0.16, f"Refactor or annotate the {subject} solution and note one improvement for the next session."),
        ]
    elif "environment" in subject_key or "science" in subject_key:
        blocks = [
            (f"{subject} concept review", 0.34, f"Review one {subject} process and create a short cause-and-effect concept map."),
            (f"{subject} evidence study", 0.25, f"Study one {subject} case or diagram and explain the evidence in your own words."),
            (f"{subject} application practice", 0.25, f"Answer {subject} application questions and connect each answer to a recorded fact."),
            (f"{subject} recall revision", 0.16, f"Write a compact {subject} summary from memory and check the gaps against your notes."),
        ]
    elif "human value" in subject_key or "mentor" in subject_key:
        blocks = [
            (f"{subject} reading", 0.34, f"Read one {subject} principle and write the main idea in your own words."),
            (f"{subject} reflection", 0.25, f"Reflect on one {subject} example from class and explain the decision or value involved."),
            (f"{subject} response practice", 0.25, f"Write a short {subject} response using a clear situation, reasoning, and conclusion."),
            (f"{subject} recap", 0.16, f"Summarize the {subject} insight you gained and choose one action to apply this week."),
        ]
    else:
        blocks = [
            (f"{subject} concept review", 0.34, f"Review one {subject} concept from the first learning-path step and write a short summary."),
            (f"{subject} example study", 0.25, f"Work through one {subject} example from your course material and explain each step."),
            (f"{subject} guided practice", 0.25, f"Complete {subject} practice questions and connect every mistake to the relevant concept."),
            (f"{subject} revision", 0.16, f"Summarize what changed in {subject} and choose one follow-up action for this path."),
        ]
    result = []
    assigned = 0
    for index, (title, share, detail) in enumerate(blocks):
        remaining = minutes - assigned
        block_minutes = round(minutes * share / 5) * 5
        if index == len(blocks) - 1:
            block_minutes = remaining
        else:
            block_minutes = min(block_minutes, remaining - (len(blocks) - index - 1) * 5)
            block_minutes = max(5, block_minutes)
        assigned += block_minutes
        result.append({"title": title, "minutes": block_minutes, "detail": detail})
    return result


def generate_assessment(area):
    subject = area["subject"]
    return [
        {"id": "q1", "difficulty": "Easy", "question": f"Which is the best first step when learning a new concept in {subject}?", "options": ["Define the concept and identify its key terms", "Skip examples and memorize answers", "Attempt the hardest problem first", "Ignore feedback"], "answer": 0},
        {"id": "q2", "difficulty": "Easy", "question": f"What is the most useful way to review an error in {subject}?", "options": ["Record the error and connect it to the missed concept", "Delete the work immediately", "Repeat the same answer without checking it", "Only read the final score"], "answer": 0},
        {"id": "q3", "difficulty": "Medium", "question": f"Which practice sequence best supports improvement in {subject}?", "options": ["Concepts, examples, guided problems, then exam-style problems", "Only reread notes once", "Only attempt exam questions", "Change subjects after every question"], "answer": 0},
        {"id": "q4", "difficulty": "Medium", "question": f"What should you do when two practice answers in {subject} are incorrect?", "options": ["Review the shared concept and retry similar questions", "Assume the topic cannot be learned", "Hide the errors", "Skip all future practice"], "answer": 0},
        {"id": "q5", "difficulty": "Application", "question": f"How can a mini assessment show progress in {subject}?", "options": ["Compare its score with an actual recorded baseline", "Compare it with an invented target", "Use attendance as the assessment score", "Judge progress without recording a result"], "answer": 0},
    ]


def analyze_learning_progress(before_score, after_score):
    if before_score is None or after_score is None:
        return {"label": "Insufficient data", "change": None, "message": "Improvement will be shown after both a real baseline and a completed knowledge check exist."}
    change = round(after_score - before_score, 1)
    if change > 0:
        message = "Good progress. Continue to the next learning step."
    elif change < 0:
        message = "More practice may be useful before moving to the next learning step."
    else:
        message = "The recorded score is unchanged. Review missed concepts before moving on."
    return {"label": "Improvement" if change > 0 else "Change", "change": change, "message": message}

import json
import re
from statistics import mean

import requests


def build_assignment_prompt(subject_name, unit_topic="", assignment_type="Theory", difficulty="Intermediate", max_marks=100, programming_language="None", title="Assignment"):
    subject_name = (subject_name or "the selected subject").strip() or "the selected subject"
    unit_topic = (unit_topic or "core concepts").strip() or "core concepts"
    assignment_type = assignment_type or "Theory"
    difficulty = difficulty or "Intermediate"
    max_marks = max(1, int(max_marks or 100))
    programming_language = (programming_language or "None").strip() or "None"

    if assignment_type.lower() == "programming":
        task_lines = [
            f"1. Solve the problem in {programming_language if programming_language != 'None' else 'an appropriate language'} using efficient logic and clean code structure.",
            "2. Explain the algorithm or approach briefly and justify correctness with sample reasoning.",
            "3. Provide input-output examples or test cases to validate the solution.",
        ]
        reference_answer = f"A strong solution for {subject_name} should clearly show the logic, implementation, complexity, and validation steps for {unit_topic}."
    elif assignment_type.lower() in {"case study", "project"}:
        task_lines = [
            f"1. Analyze the case or project brief related to {unit_topic} in {subject_name}.",
            "2. Connect the analysis to key concepts, assumptions, and real-world constraints.",
            "3. Present a practical conclusion with clear recommendations and supporting evidence.",
        ]
        reference_answer = f"A polished response should apply relevant theory from {subject_name} to {unit_topic}, show structured reasoning, and support conclusions with evidence."
    elif assignment_type.lower() in {"problem solving", "mixed"}:
        task_lines = [
            f"1. Solve the problems based on {unit_topic} using the principles of {subject_name}.",
            "2. Show each important step, formula, or method clearly and accurately.",
            "3. Interpret the result and explain why the answer is valid.",
        ]
        reference_answer = f"A strong answer should demonstrate conceptual clarity, correct calculations, and well-reasoned interpretation for {unit_topic}."
    else:
        task_lines = [
            f"1. Explain the concept of {unit_topic} in the context of {subject_name}.",
            "2. Include relevant examples, diagrams, or applications where appropriate.",
            "3. Conclude with the significance of the idea and how it connects to course learning outcomes.",
        ]
        reference_answer = f"A strong answer for {subject_name} should explain the concept clearly, support it with examples, and connect it to practical or academic relevance."

    title_text = f"{subject_name}: {title.strip() or 'Unit Assignment'}"
    description = (
        f"This assignment evaluates understanding of {unit_topic} in {subject_name}. "
        f"Students are expected to demonstrate conceptual clarity, analytical thinking, and practical application at {difficulty.lower()} level."
    )
    instructions = (
        f"Assignment title: {title_text}\n"
        f"Subject: {subject_name}\n"
        f"Unit / Topic: {unit_topic}\n"
        f"Type: {assignment_type}\n"
        f"Difficulty: {difficulty}\n"
        f"Maximum marks: {max_marks}\n"
        f"Format: Write a structured response with a clear introduction, organized body, and concise conclusion."
        + (f" Use {programming_language} for implementation tasks." if programming_language and programming_language != "None" else "")
        + "\n\nTasks:\n"
        + "\n".join(task_lines)
        + "\n\nSubmission requirements:\n"
        + "- Support your answer with subject-relevant reasoning and examples.\n"
        + "- Keep the response clear, well-structured, and academically appropriate.\n"
        + "- Show the key steps, logic, or evidence needed to justify the final answer."
    )
    rubric = [
        {"name": "Conceptual Accuracy", "description": f"Correct understanding of {unit_topic} in {subject_name}.", "weight": 35},
        {"name": "Application & Analysis", "description": "Appropriate use of concepts, examples, and reasoning.", "weight": 30},
        {"name": "Structure & Clarity", "description": "Well-organized explanation with coherent flow and presentation.", "weight": 20},
        {"name": "Evidence & Completeness", "description": "Addresses all required parts of the task with sufficient detail.", "weight": 15},
    ]
    return {"title": title_text, "description": description, "instructions": instructions, "reference_answer": reference_answer, "rubric": rubric}


def _local_evaluation(assignment, submission, criteria):
    text = (submission or "").strip()
    words = set(re.findall(r"[a-zA-Z][a-zA-Z0-9+#.-]{2,}", text.casefold()))
    results = []
    for criterion in criteria:
        criterion_words = set(re.findall(r"[a-zA-Z][a-zA-Z0-9+#.-]{2,}", f"{criterion.name} {criterion.description}".casefold()))
        matches = sorted(words & criterion_words)
        coverage = min(1, len(text) / 240)
        keyword_bonus = min(0.35, len(matches) * 0.08)
        fraction = min(1, 0.35 + coverage * 0.45 + keyword_bonus)
        suggested = round(criterion.weight * fraction, 1)
        evidence = f"Stored submission contains {len(text.split())} words and references: {', '.join(matches[:5]) or 'no rubric keywords detected'}."
        feedback = "The submission provides some evidence against this criterion." if suggested >= criterion.weight * 0.6 else "The submission needs more explicit evidence against this criterion."
        improvement = f"Address the criterion directly: {criterion.description or criterion.name}."
        results.append({"criterion_id": criterion.id, "criterion": criterion.name, "max_marks": criterion.weight, "suggested_marks": suggested, "evidence": evidence, "feedback": feedback, "improvement": improvement})
    total = round(sum(item["suggested_marks"] for item in results), 1)
    strengths = [item["criterion"] for item in results if item["suggested_marks"] >= item["max_marks"] * 0.75]
    improvements = [item["criterion"] for item in results if item["suggested_marks"] < item["max_marks"] * 0.6]
    return {"overall_score": total, "criteria": results, "strengths": strengths or ["The submission contains material to build on."], "improvement_areas": improvements or ["Keep supporting each rubric criterion with specific evidence."], "missing_requirements": [], "confidence": "low", "source": "Fallback Evaluation: transparent rubric and content coverage only."}


def evaluate_submission(assignment, submission, criteria, api_key="", model="gpt-4o-mini", base_url="https://api.openai.com/v1"):
    fallback = _local_evaluation(assignment, submission, criteria)
    if not api_key:
        return fallback
    rubric = [{"id": item.id, "criterion": item.name, "description": item.description, "max_marks": item.weight} for item in criteria]
    prompt = (
        "Evaluate a student submission only against the assignment instructions, rubric, optional reference answer, and submitted content. "
        "Return strict JSON with overall_score, criteria [{criterion_id, suggested_marks, evidence, feedback, improvement}], strengths, improvement_areas, missing_requirements, confidence. "
        "Do not infer intelligence, personality, motivation, plagiarism, or employability. Never award more than max_marks. "
        f"Assignment: {assignment.title}; type: {assignment.assignment_type}; instructions: {assignment.instructions}; reference answer: {assignment.reference_answer or 'none'}; rubric: {rubric}; submission: {submission}"
    )
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "system", "content": "You are a cautious rubric-based assignment evaluator. Faculty review is mandatory."}, {"role": "user", "content": prompt}], "temperature": 0.15},
            timeout=25,
        )
        response.raise_for_status()
        result = json.loads(response.json()["choices"][0]["message"]["content"])
        if not isinstance(result.get("criteria"), list):
            return fallback
        by_id = {item.id: item for item in criteria}
        valid = []
        for item in result["criteria"]:
            criterion = by_id.get(int(item.get("criterion_id")))
            if not criterion:
                continue
            valid.append({"criterion_id": criterion.id, "suggested_marks": max(0, min(float(item.get("suggested_marks", 0)), criterion.weight)), "evidence": str(item.get("evidence", "Data unavailable")), "feedback": str(item.get("feedback", "")), "improvement": str(item.get("improvement", ""))})
        if len(valid) != len(criteria):
            return fallback
        result["criteria"] = valid
        result["overall_score"] = round(sum(item["suggested_marks"] for item in valid), 1)
        result["source"] = "Configured AI service; faculty review required."
        return result
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return fallback


def extract_submission_text(file_storage):
    if not file_storage or not file_storage.filename:
        return "", None
    filename = file_storage.filename
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in {"txt", "pdf", "docx"}:
        raise ValueError("Only TXT, PDF, and DOCX files are supported.")
    if extension == "txt":
        return file_storage.read().decode("utf-8", errors="replace"), filename
    if extension == "pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(file_storage.stream)
            return "\n".join(page.extract_text() or "" for page in reader.pages), filename
        except ImportError:
            raise ValueError("PDF extraction is unavailable until pypdf is installed.")
    try:
        from docx import Document
        document = Document(file_storage.stream)
        return "\n".join(paragraph.text for paragraph in document.paragraphs), filename
    except ImportError:
        raise ValueError("DOCX extraction is unavailable until python-docx is installed.")


def class_insight(evaluations):
    if not evaluations:
        return {"average": None, "strengths": [], "weaknesses": [], "message": "Evaluate at least one submission to generate class insight."}
    criterion_scores = {}
    for evaluation in evaluations:
        for item in evaluation.criteria:
            criterion_scores.setdefault(item.criterion.name, []).append(item.suggested_marks / item.criterion.weight * 100 if item.criterion.weight else 0)
    averages = sorted(((name, mean(values)) for name, values in criterion_scores.items()), key=lambda item: item[1])
    return {"average": round(mean(item.ai_score for item in evaluations if item.ai_score is not None), 1), "strengths": [name for name, score in averages if score >= 75][-3:], "weaknesses": [name for name, score in averages if score < 65][:3], "message": "These are aggregate rubric signals from evaluated submissions, not judgments about students."}

import json
import re
from statistics import mean

import requests


ROLES = (
    "Software Developer", "Python Developer", "Data Analyst", "AI/ML Engineer",
    "Web Developer", "Java Developer", "Custom Role",
)
INTERVIEW_TYPES = ("Technical", "HR", "Behavioral", "Mixed", "Role-Specific")
DIFFICULTIES = ("Beginner", "Intermediate", "Advanced", "Mixed")
MODES = ("PRACTICE", "REALISTIC", "RAPID_FIRE")
LANGUAGES = ("Python", "Java", "C", "C++", "JavaScript", "SQL", "None")
DURATIONS = (10, 20, 30)
QUESTION_COUNTS = (5, 10, 15)


def profile_context(student, role, language):
    subjects = sorted({mark.subject.name for mark in student.marks})
    skills = sorted(student.skill_list)
    assignments = sorted({item.title for item in student.assignments})
    return {
        "target_role": role,
        "stored_career_goal": student.career_goal,
        "skills": skills,
        "academic_subjects": subjects,
        "programming_language": language,
        "stored_applied_work": assignments,
        "note": "No project, certification, or experience was supplied unless it appears in these stored fields.",
    }


def _question_bank(role, interview_type, difficulty, language, context):
    skill = context["skills"][0] if context["skills"] else language if language != "None" else "the selected role"
    project = context["stored_applied_work"][0] if context["stored_applied_work"] else None
    technical = [
        {"text": f"For a {role} role, explain one practical use of {skill} and how you would check that your solution is working.", "category": "Technical Concepts"},
        {"text": f"Describe how you would break down an unfamiliar problem in a {role} project before writing a solution.", "category": "Problem Solving"},
        {"text": f"What trade-off would you consider when choosing tools or an approach for a {role} task?", "category": "Role-Specific"},
    ]
    behavioral = [
        {"text": f"Tell me about a time you learned something relevant to {role}. What did you practice and what did you learn?", "category": "Behavioral"},
        {"text": "Describe how you would respond when your first solution does not work as expected.", "category": "Behavioral"},
        {"text": "How would you explain a technical decision to someone who does not work in your field?", "category": "Communication"},
    ]
    hr = [
        {"text": f"What interests you about starting in {role}, based on the skills and academic work currently recorded in your profile?", "category": "HR"},
        {"text": "What is one skill you are actively developing, and what is your next practical step?", "category": "HR"},
    ]
    project_questions = []
    if project:
        project_questions = [
            {"text": f"Your stored profile includes the applied work item '{project}'. What problem was it intended to address, based only on what you can explain about it?", "category": "Project Round"},
            {"text": f"For the stored work item '{project}', what would you test or improve next?", "category": "Project Round"},
        ]
    if interview_type == "Technical":
        pool = technical + project_questions
    elif interview_type == "HR":
        pool = hr
    elif interview_type == "Behavioral":
        pool = behavioral
    elif interview_type == "Role-Specific":
        pool = technical + project_questions + hr[:1]
    else:
        pool = technical + behavioral + hr + project_questions
    if difficulty == "Advanced":
        pool = [{"text": item["text"] + " Include a concrete edge case or trade-off.", "category": item["category"]} for item in pool]
    return pool


def generate_interview_question(role, interview_type, difficulty, language, context, previous_questions=None, previous_answers=None, adaptive=True):
    pool = _question_bank(role, interview_type, difficulty, language, context)
    used = set(previous_questions or [])
    if adaptive and previous_answers:
        last_answer = previous_answers[-1].lower()
        if len(last_answer.split()) < 12:
            follow_up = {"text": f"Could you make that answer more concrete for a {role} situation and include one example?", "category": "Adaptive Follow-up"}
            if follow_up["text"] not in used:
                return follow_up
        if "project" in last_answer and context["stored_applied_work"]:
            follow_up = {"text": f"What was the most important decision in your stored work item '{context['stored_applied_work'][0]}' and why?", "category": "Adaptive Follow-up"}
            if follow_up["text"] not in used:
                return follow_up
    return next((item for item in pool if item["text"] not in used), pool[0])


def _local_analysis(question, answer, category):
    answer = (answer or "").strip()
    words = re.findall(r"\b[\w'-]+\b", answer)
    lower = answer.casefold()
    length_score = min(10, max(1, round(len(words) / 12)))
    structure_score = min(10, 4 + int(any(marker in lower for marker in ("because", "first", "then", "finally", "example"))) + int("." in answer))
    relevance = min(10, max(1, 5 + int(any(term in lower for term in re.findall(r"\b[a-z]{5,}\b", question.casefold())[:3]))))
    technical = min(10, max(1, length_score + int(any(term in lower for term in ("test", "data", "trade-off", "example", "approach")))))
    completeness = min(10, max(1, length_score + int(len(words) >= 25)))
    clarity = structure_score
    areas = []
    if len(words) < 20:
        areas.append("Add one concrete example or implementation detail.")
    if not any(marker in lower for marker in ("because", "first", "then", "finally")):
        areas.append("Structure the response with a clear approach and reason.")
    if category in {"Technical Concepts", "Problem Solving", "Role-Specific", "Project Round"} and not any(term in lower for term in ("test", "edge", "trade-off", "example")):
        areas.append("Include how you would validate the solution or handle a trade-off.")
    if not areas:
        areas.append("Keep the concrete example and reasoning in future answers.")
    return {
        "relevance": relevance,
        "technical_accuracy": technical,
        "completeness": completeness,
        "clarity": clarity,
        "communication": clarity,
        "feedback": "Your answer was considered against relevance, technical detail, completeness, structure, and examples. " + ("It gives a useful foundation." if length_score >= 4 else "Add more specific detail to make the reasoning easier to evaluate."),
        "improvement_areas": areas,
        "source": "local transparent rubric",
    }


def analyze_answer(question, answer, category, role, api_key="", model="gpt-4o-mini", base_url="https://api.openai.com/v1"):
    fallback = _local_analysis(question, answer, category)
    if not api_key or not answer.strip():
        return fallback
    prompt = (
        "Evaluate this interview answer using ONLY the question and answer. Return strict JSON with numeric 0-10 fields "
        "relevance, technical_accuracy, completeness, clarity, communication; string feedback; array improvement_areas. "
        "Do not infer personality, intelligence, emotion, employability, or experience. Keep feedback constructive. "
        f"Role: {role}. Category: {category}. Question: {question}. Answer: {answer}"
    )
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "system", "content": "You are a cautious interview practice coach."}, {"role": "user", "content": prompt}], "temperature": 0.2},
            timeout=20,
        )
        response.raise_for_status()
        result = json.loads(response.json()["choices"][0]["message"]["content"])
        required = ("relevance", "technical_accuracy", "completeness", "clarity", "communication", "feedback", "improvement_areas")
        if not all(key in result for key in required) or not isinstance(result["feedback"], str) or not isinstance(result["improvement_areas"], list):
            return fallback
        for key in required[:5]:
            result[key] = max(0, min(10, float(result[key])))
        result["source"] = "configured AI service"
        return result
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return fallback


def generate_interview_report(questions):
    answered = [item for item in questions if item.student_answer.strip()]
    if not answered:
        return {"overall_score": 0, "technical_knowledge": 0, "relevance": 0, "completeness": 0, "clarity": 0, "communication": 0, "strengths": [], "improvement_areas": ["Provide an answer for each question to receive grounded feedback."], "transparency": "No answer content was available for evaluation."}
    def average(key):
        return round(mean(getattr(item, key) or 0 for item in answered) * 10)
    all_areas = []
    for item in answered:
        all_areas.extend(json.loads(item.improvement_areas or "[]"))
    strengths = []
    if average("technical_score") >= 70:
        strengths.append("Technical details were present in the answered questions.")
    if average("completeness_score") >= 70:
        strengths.append("Several answers included enough detail to follow the reasoning.")
    if average("clarity_score") >= 70:
        strengths.append("Answers generally used a clear structure.")
    if not strengths:
        strengths.append("A starting point was established from the answers provided.")
    unique_areas = list(dict.fromkeys(all_areas))[:5]
    return {
        "overall_score": round(mean([average("technical_score"), average("relevance_score"), average("completeness_score"), average("clarity_score"), average("clarity_score")])),
        "technical_knowledge": average("technical_score"),
        "relevance": average("relevance_score"),
        "completeness": average("completeness_score"),
        "clarity": average("clarity_score"),
        "communication": average("clarity_score"),
        "strengths": strengths,
        "improvement_areas": unique_areas or ["Continue adding concrete examples and reasoning."],
        "transparency": "Scores use the answered question content and the listed relevance, technical accuracy, completeness, clarity, and communication criteria. They are practice signals, not employability judgments.",
    }


def generate_improvement_plan(report, role):
    areas = report.get("improvement_areas") or ["Practice one more interview answer."]
    return [{"day": index, "focus": area, "action": f"Spend 20 minutes practicing a {role} answer focused on this area."} for index, area in enumerate(areas[:5], 1)]

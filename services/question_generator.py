import json
import re
from collections import Counter

import requests

EXAM_TYPES = ("Mid Exam", "Internal Exam", "Semester Exam", "Unit Test", "Practice Test", "Assignment")
DIFFICULTIES = ("Easy", "Medium", "Hard", "Mixed")
BLOOM_LEVELS = ("Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create", "Mixed")
QUESTION_TYPES = ("MCQ", "Very Short Answer", "Short Answer", "Long Answer", "Programming", "Numerical", "Case Study")
DURATIONS = ("30 minutes", "1 hour", "2 hours", "3 hours", "Custom")
TOTAL_MARKS = (20, 30, 50, 60, 70, 100)


def parse_topics(value):
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in re.split(r"[,\n;]+", value or "") if item.strip()]


def parse_units(values):
    if isinstance(values, str):
        values = parse_topics(values)
    return [str(item).strip() for item in (values or []) if str(item).strip()]


def validate_marks_distribution(distribution, total_marks, number_questions):
    if not distribution:
        if not total_marks or not number_questions:
            return False, "Total marks and number of questions are required."
        return True, ""
    normalized = []
    for row in distribution:
        try:
            count = int(row.get("count", 0))
            marks = int(row.get("marks", 0))
        except (TypeError, ValueError):
            return False, "Section counts and marks must be whole numbers."
        if count <= 0 or marks <= 0:
            return False, "Each section needs positive question and mark values."
        normalized.append((count, marks))
    calculated_questions = sum(count for count, _ in normalized)
    calculated_marks = sum(count * marks for count, marks in normalized)
    if calculated_questions != int(number_questions):
        return False, f"Distribution has {calculated_questions} questions, expected {number_questions}."
    if calculated_marks != int(total_marks):
        return False, f"Distribution totals {calculated_marks} marks, expected {total_marks}."
    return True, ""


def _question_text(topic, question_type, bloom, difficulty, number):
    subject_topic = topic or "the selected topic"
    prompts = {
        "MCQ": f"Which statement best describes a key property or use of {subject_topic}? Select the most accurate option.",
        "Very Short Answer": f"Define {subject_topic} and state one important characteristic.",
        "Short Answer": f"Explain {subject_topic} with a suitable example and identify one practical use.",
        "Long Answer": f"Discuss {subject_topic} in detail. Compare its important aspects and justify when it should be used.",
        "Programming": f"Write a program or algorithm that demonstrates {subject_topic}. State the expected input, output, and complexity.",
        "Numerical": f"Solve an applied problem involving {subject_topic}. Show the essential steps and interpret the result.",
        "Case Study": f"Analyze the following academic case involving {subject_topic}. Propose a solution and justify it using relevant principles.",
    }
    return f"{number}. {prompts.get(question_type, prompts['Short Answer'])} [{difficulty} | Bloom: {bloom}]"


def _effective_marks(distribution, total_marks, count):
    if distribution:
        result = []
        for row in distribution:
            result.extend([int(row["marks"])] * int(row["count"]))
        return result
    base = max(1, int(total_marks) // max(1, count))
    remainder = int(total_marks) - base * count
    return [base + (1 if index < remainder else 0) for index in range(count)]


def generate_question_paper(configuration, api_key="", model="gpt-4o-mini", base_url="https://api.openai.com/v1"):
    topics = parse_topics(configuration.get("topics")) or ["the selected subject"]
    units = parse_units(configuration.get("units")) or ["Data unavailable"]
    count = int(configuration.get("number_questions") or 0)
    total_marks = int(configuration.get("total_marks") or 0)
    distribution = configuration.get("marks_distribution") or []
    valid, error = validate_marks_distribution(distribution, total_marks, count)
    if not valid:
        raise ValueError(error)
    question_types = configuration.get("question_types") or ["Short Answer"]
    blooms = [configuration.get("bloom_level", "Mixed")]
    if blooms == ["Mixed"]:
        blooms = list(BLOOM_LEVELS[:6])
    difficulties = [configuration.get("difficulty", "Mixed")]
    if difficulties == ["Mixed"]:
        difficulties = ["Easy", "Medium", "Hard"]
    marks = _effective_marks(distribution, total_marks, count)
    fallback = []
    for index in range(count):
        fallback.append({
            "question_text": _question_text(topics[index % len(topics)], question_types[index % len(question_types)], blooms[index % len(blooms)], difficulties[index % len(difficulties)], index + 1),
            "section": (distribution[index % len(distribution)].get("section") if distribution else f"Section {chr(65 + min(index // max(1, count // 3), 3))}"),
            "marks": marks[index], "question_type": question_types[index % len(question_types)], "unit": units[index % len(units)], "topic": topics[index % len(topics)], "difficulty": difficulties[index % len(difficulties)], "bloom_level": blooms[index % len(blooms)], "question_order": index + 1,
        })
    if not api_key:
        return fallback, "local_fallback"
    prompt = (
        "Generate an original question paper as strict JSON array. Use only the supplied configuration. "
        "Do not copy online or copyrighted questions. Every object must contain question_text, section, marks, question_type, unit, topic, difficulty, bloom_level, question_order. "
        f"Configuration: {json.dumps(configuration)}"
    )
    try:
        response = requests.post(f"{base_url.rstrip('/')}/chat/completions", headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, json={"model": model, "messages": [{"role": "system", "content": "You create original, academically appropriate assessment questions."}, {"role": "user", "content": prompt}], "temperature": 0.65}, timeout=30)
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        generated = json.loads(content)
        if not isinstance(generated, list) or len(generated) != count:
            return fallback, "local_fallback"
        for index, item in enumerate(generated):
            if not isinstance(item, dict) or not item.get("question_text"):
                return fallback, "local_fallback"
            item["question_order"] = index + 1
            item["marks"] = marks[index]
            item["topic"] = item.get("topic") if item.get("topic") in topics else topics[index % len(topics)]
            item["unit"] = item.get("unit") if item.get("unit") in units else units[index % len(units)]
        return generated, "external_ai"
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        return fallback, "local_fallback"


def analyze_question_paper(questions, configuration):
    topics = parse_topics(configuration.get("topics"))
    units = parse_units(configuration.get("units"))
    total_marks = sum(int(item.get("marks", 0)) for item in questions)
    duplicates = len(questions) - len({item.get("question_text", "").strip().lower() for item in questions})
    covered_topics = set(item.get("topic") for item in questions)
    covered_units = set(item.get("unit") for item in questions)
    problems = []
    if len(questions) != int(configuration.get("number_questions", 0)):
        problems.append("The number of questions does not match the configuration.")
    if total_marks != int(configuration.get("total_marks", 0)):
        problems.append(f"Question marks total {total_marks}; configured total is {configuration.get('total_marks')}.")
    if duplicates:
        problems.append("Duplicate or repeated question text was detected.")
    missing_topics = [topic for topic in topics if topic not in covered_topics]
    if missing_topics:
        problems.append("Missing topic coverage: " + ", ".join(missing_topics))
    missing_units = [unit for unit in units if unit not in covered_units]
    if missing_units:
        problems.append("Missing unit coverage: " + ", ".join(missing_units))
    quality = "Good" if not problems else "Needs Review"
    return {"label": quality, "problems": problems, "total_marks": total_marks, "topic_coverage": Counter(item.get("topic") for item in questions), "difficulty": Counter(item.get("difficulty") for item in questions), "bloom": Counter(item.get("bloom_level") for item in questions), "question_types": Counter(item.get("question_type") for item in questions)}

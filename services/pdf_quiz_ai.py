import json
import re
from collections import Counter

import requests
from pypdf import PdfReader


DIFFICULTIES = ("Easy", "Medium", "Hard", "Mixed")
QUESTION_TYPES = ("MCQ", "True/False", "Mixed")
QUESTION_COUNTS = (10, 15, 20, 25, 30)


def extract_pdf(file_storage):
    reader = PdfReader(file_storage.stream)
    pages = []
    for page_number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append({"page": page_number, "text": text})
    text = "\n\n".join(item["text"] for item in pages).strip()
    return text, len(reader.pages), pages


def _context(pages, limit=70000):
    chunks = []
    used = 0
    for item in pages:
        available = limit - used
        if available <= 0:
            break
        excerpt = item["text"][:available]
        chunks.append(f"[Page {item['page']}]\n{excerpt}")
        used += len(excerpt)
    return "\n\n".join(chunks)


def _clean_json(content):
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE | re.DOTALL)
    return json.loads(content)


def _supported(question, pages):
    searchable = " ".join(item["text"].lower() for item in pages)
    source = str(question.get("source_quote") or question.get("explanation") or "").lower()
    terms = [term for term in re.findall(r"[a-z]{5,}", source) if term not in {"question", "answer", "because", "which", "following"}]
    return len(terms) >= 2 and sum(term in searchable for term in terms) >= min(3, len(terms))


def generate_questions(pages, count, difficulty, question_type, api_key, model, base_url, weak_topics=None, excluded_questions=None):
    if not api_key:
        return None, "AI quiz generation is currently unavailable. Please try again."
    prompt = {
        "count": count,
        "difficulty": difficulty,
        "question_type": question_type,
        "weak_topics": weak_topics or [],
        "excluded_questions": excluded_questions or [],
        "source": _context(pages),
    }
    system = (
        "You generate quizzes strictly from the supplied PDF excerpts. Never use outside knowledge. "
        "Return JSON only as an array. Each item must have question, options, correct_answer, explanation, topic, difficulty, source_page, source_quote. "
        "For True/False use options ['True','False']. MCQ must have exactly four options and correct_answer must exactly match one option. "
        "Every source_page must be a page number present in the excerpts and source_quote must be copied or closely quoted from the source."
    )
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(prompt)}], "temperature": 0.2},
            timeout=45,
        )
        response.raise_for_status()
        raw = _clean_json(response.json()["choices"][0]["message"]["content"])
        if not isinstance(raw, list):
            raise ValueError("Quiz response was not a list")
        valid = []
        seen = set()
        page_numbers = {item["page"] for item in pages}
        for item in raw:
            question = str(item.get("question", "")).strip()
            options = [str(option).strip() for option in item.get("options", []) if str(option).strip()]
            answer = str(item.get("correct_answer", "")).strip()
            source_page = item.get("source_page")
            key = question.casefold()
            if not question or key in seen or not _supported(item, pages):
                continue
            if question_type != "True/False" and len(options) != 4:
                continue
            if question_type == "True/False" and options != ["True", "False"]:
                continue
            if answer not in options or source_page not in page_numbers:
                continue
            seen.add(key)
            valid.append({"question": question, "options": options, "correct_answer": answer, "explanation": str(item.get("explanation", "")).strip(), "topic": str(item.get("topic", "PDF content")).strip(), "difficulty": str(item.get("difficulty", difficulty)).strip(), "source_page": source_page, "source_quote": str(item.get("source_quote", "")).strip()})
        if len(valid) < count:
            return None, "Unable to generate a reliable quiz because the AI returned insufficient supported questions."
        return valid[:count], None
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        return None, "AI quiz generation is currently unavailable. Please try again."

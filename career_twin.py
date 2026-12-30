CAREER_REQUIREMENTS = {
    "Data Analyst": ["Python", "SQL", "Statistics", "Data Visualization"],
    "Data Scientist": ["Python", "SQL", "Statistics", "Machine Learning", "Deep Learning"],
    "AI/ML Engineer": ["Python", "Mathematics", "Machine Learning", "Deep Learning", "TensorFlow"],
    "Software Developer": ["Python", "Data Structures", "Git", "APIs", "Testing"],
    "Cybersecurity Engineer": ["Python", "Networking", "Linux", "Security Fundamentals", "Cryptography"],
    "Cloud Engineer": ["Linux", "Networking", "Python", "Cloud Fundamentals", "Docker"],
}

CAREER_ROADMAPS = {
    "Data Analyst": ["Statistics", "Advanced SQL", "Data Visualization", "Real-world analytics project"],
    "Data Scientist": ["Statistics", "Advanced SQL", "Machine Learning", "Real-world data project"],
    "AI/ML Engineer": ["Mathematics", "Machine Learning", "Deep Learning", "Real-world ML project"],
    "Software Developer": ["Data Structures", "Git and APIs", "Testing", "Real-world software project"],
    "Cybersecurity Engineer": ["Networking", "Linux", "Security Fundamentals", "Real-world security project"],
    "Cloud Engineer": ["Linux", "Networking", "Cloud Fundamentals", "Real-world deployment project"],
}


def _normalize(value):
    return " ".join(value.lower().replace("-", " ").replace("/", " ").split())


def build_career_twin(student, selected_career=None):
    career = selected_career if selected_career in CAREER_REQUIREMENTS else None
    if career is None:
        career = next((option for option in CAREER_REQUIREMENTS if _normalize(option) == _normalize(student.career_goal)), "Data Analyst")

    current = {
        _normalize(item.skill.name): {
            "name": item.skill.name,
            "proficiency": round(float(item.proficiency)),
        }
        for item in student.student_skills
    }
    required = []
    missing = []
    readiness_points = []
    for skill_name in CAREER_REQUIREMENTS[career]:
        match = current.get(_normalize(skill_name))
        skill = {"name": skill_name, "available": bool(match), "proficiency": match["proficiency"] if match else 0}
        required.append(skill)
        readiness_points.append(skill["proficiency"] if match else 0)
        if not match or match["proficiency"] < 60:
            missing.append(skill_name)

    current_skills = sorted(current.values(), key=lambda item: item["name"].lower())
    roadmap_topics = missing[:3] + [CAREER_ROADMAPS[career][3]]
    roadmap = [
        {"month": f"Month {index}", "topic": topic, "reason": "Build this next career requirement from your current skill profile." if index < 4 else "Apply the career skills in a tangible portfolio outcome."}
        for index, topic in enumerate(roadmap_topics, start=1)
    ]
    return {
        "career": career,
        "career_options": list(CAREER_REQUIREMENTS),
        "current_skills": current_skills,
        "required_skills": required,
        "missing_skills": missing,
        "readiness_score": round(sum(readiness_points) / len(readiness_points)) if readiness_points else 0,
        "roadmap": roadmap,
    }

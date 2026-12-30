from ml_model import StudentRiskModel


risk_model = StudentRiskModel()


def get_recommendations(student):
    recommendations = []
    if student.attendance < 75:
        recommendations.append({"title": "Stabilize attendance", "text": "Book a check-in with your advisor and protect two anchor classes each week.", "kind": "urgent"})
    if student.average_grade < 70:
        recommendations.append({"title": "Use a feedback loop", "text": "Bring your last marked assignment to office hours and turn feedback into one revision task.", "kind": "focus"})
    if student.engagement < 60:
        recommendations.append({"title": "Reconnect with your cohort", "text": "Join one study group or campus event this week to rebuild learning momentum.", "kind": "growth"})
    if student.wellbeing < 60:
        recommendations.append({"title": "Protect your capacity", "text": "Schedule a wellbeing appointment and make your next study block shorter and repeatable.", "kind": "care"})
    if not recommendations:
        recommendations.append({"title": "Keep your momentum", "text": "Your signals are healthy. Stretch with a project that demonstrates your strongest skill.", "kind": "growth"})
    return recommendations


def build_study_plan(student):
    return [
        {"day": "Today", "label": "Reset", "task": "Review one difficult concept for 35 minutes, then write a three-line summary.", "done": False},
        {"day": "Tomorrow", "label": "Practice", "task": "Complete five targeted questions from your lowest-confidence topic.", "done": False},
        {"day": "Day 3", "label": "Connect", "task": "Ask a classmate or tutor one specific question about your practice errors.", "done": False},
        {"day": "Day 4", "label": "Ship", "task": "Submit one small piece of work before the end of your study block.", "done": False},
    ]

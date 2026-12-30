from services.what_if_simulator import generate_explanation


def test_generate_explanation_exposes_the_main_explanation_and_action():
    explanation = generate_explanation({"explanation": "Attendance would rise to 82.0%.", "estimated_performance": 81.2, "estimated_risk_score": 45.7})

    assert explanation["explanation"] == "Attendance would rise to 82.0%."
    assert explanation["text"] == "Attendance would rise to 82.0%."
    assert "recommended_action" in explanation
    assert "warning" in explanation

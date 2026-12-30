from services.assignment_evaluator_ai import build_assignment_prompt


def test_build_assignment_prompt_uses_subject_details():
    prompt = build_assignment_prompt(
        subject_name="Data Structures",
        unit_topic="Stacks and Queues",
        assignment_type="Programming",
        difficulty="Intermediate",
        max_marks=50,
        programming_language="Python",
        title="Assignment 1",
    )

    assert "Data Structures" in prompt["title"]
    assert "Stacks and Queues" in prompt["instructions"]
    assert "Programming" in prompt["instructions"]
    assert "50" in prompt["instructions"]
    assert "Python" in prompt["instructions"]
    assert prompt["description"]

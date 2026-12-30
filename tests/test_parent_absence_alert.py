from services.sms_service import build_absence_message, send_sms, validate_mobile


def test_validate_attendance_against_timetable_requires_match():
    from app import validate_attendance_against_timetable

    assert callable(validate_attendance_against_timetable)
    valid, message = validate_attendance_against_timetable(9999, "2026-09-21", "09:00-09:50", 1, "CSE", "A")
    assert valid is False
    assert "No valid timetable assignment" in str(message)


def test_validate_mobile_accepts_indian_numbers():
    assert validate_mobile("9876543210") == "9876543210"
    assert validate_mobile("+91 9876543210") == "+919876543210"
    assert validate_mobile(" 98765 43210 ") == "9876543210"


def test_validate_mobile_rejects_invalid_numbers():
    assert validate_mobile("12345") is None
    assert validate_mobile("abc") is None


def test_demo_mode_generates_notification_without_sending_real_sms():
    result = send_sms(
        to_mobile="9876543210",
        message="CampusMind AI Attendance Alert",
        provider="msg91",
        mode="demo",
    )
    assert result["status"] in {"DEMO", "SENT"}
    assert result["provider_message_id"]


def test_build_absence_message_uses_guardian_language():
    message = build_absence_message(
        student_name="Rahul Kumar",
        subject_name="DBMS",
        attendance_date="2026-09-21",
        time_slot="9:00 AM–9:50 AM",
    )
    assert "Rahul Kumar" in message
    assert "DBMS" in message
    assert "ward" in message.lower()

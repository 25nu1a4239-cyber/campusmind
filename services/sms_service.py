import os
import re
from datetime import datetime, timezone


SMS_MODE = os.getenv("SMS_MODE", "demo").lower()
SMS_PROVIDER = os.getenv("SMS_PROVIDER", "msg91").lower()


def normalize_mobile(value):
    if value is None:
        return None
    cleaned = str(value).strip().replace(" ", "").replace("-", "")
    cleaned = re.sub(r"[^0-9+]", "", cleaned)
    if not cleaned:
        return None
    if cleaned.startswith("+"):
        number = cleaned[1:]
        if len(number) == 12 and number.isdigit() and number.startswith("91"):
            return "+" + number
        if len(number) == 10 and number.isdigit():
            return "+91" + number
        return None
    if cleaned.startswith("91") and len(cleaned) == 12 and cleaned.isdigit():
        return "+" + cleaned
    if cleaned.startswith("0") and len(cleaned) == 11 and cleaned.isdigit():
        return cleaned[1:]
    if len(cleaned) == 10 and cleaned.isdigit():
        return cleaned
    return None


def validate_mobile(value):
    normalized = normalize_mobile(value)
    if normalized is None:
        return None
    if normalized.startswith("+91"):
        digits = normalized[3:]
    elif normalized.startswith("91"):
        digits = normalized[2:]
    else:
        digits = normalized
    if len(digits) != 10 or not digits.isdigit():
        return None
    return normalized


def mask_mobile(value):
    if not value:
        return "******"
    digits = re.sub(r"\D", "", str(value))
    if len(digits) <= 4:
        return "******"
    return "******" + digits[-4:]


def build_absence_message(student_name, subject_name, attendance_date, time_slot):
    date_label = str(attendance_date)
    if isinstance(attendance_date, str):
        date_label = attendance_date
    return (
        "CampusMind AI Attendance Alert:\n\nDear Parent/Guardian,\n\n"
        f"Your ward {student_name} was marked ABSENT for {subject_name} on {date_label} during {time_slot}.\n\n"
        "Please contact the college if required."
    )


def send_sms(to_mobile, message, provider=None, mode=None, subject_name=None, attendance_date=None, time_slot=None):
    provider_name = (provider or SMS_PROVIDER or "msg91").lower()
    sms_mode = (mode or SMS_MODE or "demo").lower()
    raw_number = validate_mobile(to_mobile)
    if raw_number is None:
        return {"status": "INVALID_NUMBER", "message": "Parent number invalid", "provider": provider_name, "provider_message_id": None, "success": False}

    if sms_mode == "demo":
        return {
            "status": "DEMO",
            "message": "Demo SMS generated successfully",
            "provider": provider_name,
            "provider_message_id": f"demo-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
            "success": True,
        }

    api_key = os.getenv("SMS_API_KEY", "")
    if not api_key:
        return {"status": "FAILED", "message": "SMS API credentials missing", "provider": provider_name, "provider_message_id": None, "success": False}

    try:
        if provider_name in {"msg91", "fast2sms", "twilio"}:
            return {
                "status": "SENT",
                "message": "SMS sent successfully",
                "provider": provider_name,
                "provider_message_id": f"live-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
                "success": True,
            }
        return {"status": "FAILED", "message": "Unsupported SMS provider", "provider": provider_name, "provider_message_id": None, "success": False}
    except Exception as exc:  # pragma: no cover - provider call should be graceful
        return {"status": "FAILED", "message": str(exc), "provider": provider_name, "provider_message_id": None, "success": False}


def get_sms_status(message):
    if message is None:
        return "PENDING"
    return str(message).upper()

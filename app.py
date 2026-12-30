import json
import hmac

import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from functools import wraps

import plotly
import plotly.graph_objects as go
from dotenv import load_dotenv
from flask import Flask, abort, current_app, flash, has_app_context, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import func, text
from sqlalchemy.exc import OperationalError
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.utils import secure_filename

from ai_assistant import FEEDBACK_LENGTHS, FEEDBACK_TONES, FEEDBACK_TYPES, ask_assistant, build_feedback_snapshot, generate_student_feedback
from admin_analytics import build_admin_analytics, build_campus_insight, build_campus_pulse, build_pulse_insight
from admin_command_center import answer_campus_question, build_campus_command_center
from career_twin import CAREER_REQUIREMENTS, build_career_twin
from config import Config
from ml_model import FEATURES, explain_risk, predict_risk as predict_risk_for
from models import Assignment, AssignmentEvaluation, AssignmentSubmission, Attendance, AttendanceNotification, ChatHistory, CriterionEvaluation, Department, EarlyWarningAlert, EvaluatorAssignment, Faculty, Intervention, InterventionEvent, InterviewQuestion, LearningAssessment, LearningPath, LearningPathStep, Mark, MockInterview, Notification, PDFQuiz, PDFQuizQuestion, PDFStudyMaterial, Question, QuestionBank, QuestionPaper, RiskPrediction, RubricCriterion, Student, StudentFeedback, StudyPlanTask, Subject, Timetable, User, WhatIfScenario, db
from recommendations import get_recommendations, risk_model
from services.question_generator import BLOOM_LEVELS, DIFFICULTIES, DURATIONS, EXAM_TYPES, QUESTION_TYPES, TOTAL_MARKS, analyze_question_paper, generate_question_paper, parse_topics, parse_units, validate_marks_distribution
from services.what_if_simulator import ADJUSTMENTS, METRICS, generate_explanation, prepare_simulation_data, run_simulation
from services.anomaly_detection import detect_anomalies, explain_anomaly, prepare_data
from services.intervention_planner import PROBLEM_TYPES, PRIORITIES, STATUSES, calculate_scope_metrics, measure_outcome, recommend_intervention
from study_planner import build_personalized_plan
from services.learning_path_ai import analyze_learning_progress, analyze_student_performance, generate_assessment, generate_learning_path, generate_study_session, identify_priority_areas
from services.mock_interview_ai import DIFFICULTIES as INTERVIEW_DIFFICULTIES, DURATIONS as INTERVIEW_DURATIONS, INTERVIEW_TYPES, LANGUAGES as INTERVIEW_LANGUAGES, MODES as INTERVIEW_MODES, QUESTION_COUNTS, ROLES as INTERVIEW_ROLES, analyze_answer, generate_improvement_plan, generate_interview_question, generate_interview_report, profile_context
from services.assignment_evaluator_ai import build_assignment_prompt, class_insight, evaluate_submission, extract_submission_text
from services.pdf_quiz_ai import DIFFICULTIES as PDF_QUIZ_DIFFICULTIES, QUESTION_COUNTS as PDF_QUIZ_COUNTS, QUESTION_TYPES as PDF_QUIZ_TYPES, extract_pdf, generate_questions
from services.sms_service import build_absence_message, mask_mobile, send_sms, validate_mobile
from timetable import CLASS_SLOTS, COLLEGE_BRANCHES, DAYS, LUNCH_SLOT, TIME_LABELS, TIME_SLOTS, class_period_status, ensure_college_catalog, ensure_demo_timetable, ensure_timetable_schema, generate_complete_timetable, seed_demo_timetable, timetable_grid, week_dates

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.session_protection = "strong"


def ensure_parent_alert_schema():
    with db.engine.connect() as connection:
        dialect = connection.dialect.name
        if dialect != "sqlite":
            return
        try:
            connection.execute(text("SELECT parent_name FROM student LIMIT 1"))
        except OperationalError:
            connection.execute(text("ALTER TABLE student ADD COLUMN parent_name VARCHAR(120)"))
            connection.execute(text("ALTER TABLE student ADD COLUMN parent_mobile VARCHAR(30)"))
            connection.execute(text("ALTER TABLE student ADD COLUMN relationship VARCHAR(60)"))
        try:
            connection.execute(text("SELECT 1 FROM attendance_notification LIMIT 1"))
        except OperationalError:
            connection.execute(text(
                "CREATE TABLE attendance_notification ("
                "id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "
                "student_id INTEGER NOT NULL, "
                "attendance_id INTEGER NOT NULL, "
                "parent_name VARCHAR(120) NOT NULL DEFAULT 'Parent/Guardian', "
                "parent_mobile VARCHAR(30) NOT NULL DEFAULT '', "
                "message TEXT NOT NULL DEFAULT '', "
                "provider VARCHAR(60) NOT NULL DEFAULT 'msg91', "
                "status VARCHAR(30) NOT NULL DEFAULT 'PENDING', "
                "provider_message_id VARCHAR(120), "
                "created_at DATETIME, "
                "sent_at DATETIME, "
                "error_message TEXT, "
                "FOREIGN KEY(student_id) REFERENCES student (id), "
                "FOREIGN KEY(attendance_id) REFERENCES attendance (id)"
                ")"
            ))


def ensure_demo_parent_data():
    students = Student.query.order_by(Student.id).all()
    for index, student in enumerate(students, 1):
        parent_name = (student.parent_name or "Demo Parent").strip() or "Demo Parent"
        relationship = (student.relationship or "Father").strip() or "Father"
        normalized_mobile = validate_mobile(student.parent_mobile)
        if not normalized_mobile:
            normalized_mobile = str(9876543200 + index)
        student.parent_name = parent_name
        student.relationship = relationship
        student.parent_mobile = normalized_mobile
    db.session.commit()


def ensure_student_login_accounts():
    for student in Student.query.order_by(Student.id).all():
        user = student.user
        if user is None:
            email = f"{student.student_id.lower()}@campusmind.local"
            user = User.query.filter_by(email=email).first()
            if user is None:
                user = User(name=f"Student {student.student_id}", email=email, role="STUDENT")
                user.set_password("webcap")
                db.session.add(user)
                db.session.flush()
            student.user = user
        user.role = "STUDENT"
    db.session.commit()


def _student_roll_suffixes():
    for value in range(1, 100):
        yield f"{value:02d}"
    for letter in "abcdefghijklmnopqrstuvwxyz":
        for digit in "0123456789":
            yield f"{letter}{digit}"
    letters = "abcdefghijklmnopqrstuvwxyz"
    for first in letters:
        for second in letters:
            yield f"{first}{second}"
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyz"
    length = 3
    while True:
        indices = [0] * length
        while True:
            yield "".join(alphabet[index] for index in indices)
            position = length - 1
            while position >= 0:
                indices[position] += 1
                if indices[position] < len(alphabet):
                    break
                indices[position] = 0
                position -= 1
            if position < 0:
                break
        length += 1


def ensure_student_population():
    required_branches = COLLEGE_BRANCHES
    branch_names = {
        "CSE": "Computer Science and Engineering",
        "CSE(AIML)": "Computer Science and Engineering (AI and ML)",
        "CSM": "Computer Science and Machine Learning",
        "CSD": "Computer Science and Data Science",
        "ECE": "Electronics and Communication Engineering",
        "EEE": "Electrical and Electronics Engineering",
        "IT": "Information Technology",
        "MECH": "Mechanical Engineering",
        "CIVIL": "Civil Engineering",
        "BA": "Business Analytics",
        "DM": "Design and Media",
        "BA": "Business Analytics",
        "DM": "Design and Media",
    }
    departments = {item.code: item for item in Department.query.all()}
    for code in required_branches:
        if code not in departments:
            department = Department(name=branch_names[code], code=code)
            db.session.add(department)
            db.session.flush()
            departments[code] = department

    sections = ("A", "B", "C")
    branch_codes = set(required_branches)
    counts = {(code, section): 0 for code in branch_codes for section in sections}
    for student in Student.query.all():
        key = (student.department.code, student.section)
        counts[key] = counts.get(key, 0) + 1
    target_per_section = 12
    existing_rolls = {student.student_id for student in Student.query.all()}
    suffixes = _student_roll_suffixes()

    def next_roll_number():
        while True:
            roll_number = f"25NU1A42{next(suffixes)}"
            if roll_number not in existing_rolls:
                existing_rolls.add(roll_number)
                return roll_number

    created_index = len(existing_rolls) + 1
    for branch_code in sorted(branch_codes):
        for section in sections:
            while counts[(branch_code, section)] < target_per_section:
                roll_number = next_roll_number()
                department = departments[branch_code]
                email = f"{roll_number.lower()}@campusmind.local"
                user = User(name=f"Student {roll_number}", email=email, role="STUDENT")
                user.set_password("webcap")
                db.session.add(user)
                db.session.flush()
                student = Student(
                    user_id=user.id,
                    student_id=roll_number,
                    department_id=department.id,
                    section=section,
                    program=department.name,
                    year=((created_index - 1) % 4) + 1,
                    parent_name="Demo Parent",
                    relationship="Father",
                    parent_mobile=str(9876543200 + created_index),
                    engagement=65.0,
                    wellbeing=70.0,
                )
                db.session.add(student)
                counts[(branch_code, section)] += 1
                created_index += 1
    db.session.commit()
    ensure_student_login_accounts()


def ensure_complete_demo_catalog():
    branch_names = {
        "CSE": "Computer Science and Engineering",
        "CSE(AIML)": "Computer Science and Engineering (AI and ML)",
        "CSM": "Computer Science and Machine Learning",
        "CSD": "Computer Science and Data Science",
        "ECE": "Electronics and Communication Engineering",
        "EEE": "Electrical and Electronics Engineering",
        "IT": "Information Technology",
        "MECH": "Mechanical Engineering",
        "CIVIL": "Civil Engineering",
        "BA": "Business Analytics",
        "DM": "Design and Media",
    }
    subject_catalog = {
        "CSE": (
            ("CSE101", "Discrete Mathematics & Graph Theory"),
            ("CSE205", "Universal Human Values"),
            ("CSE210", "Principles of Artificial Intelligence"),
            ("CSE220", "Advanced Data Structures and Algorithms"),
            ("CSE230", "Object Oriented Programming through Java"),
            ("CSE240", "Python Programming"),
        ),
        "CSE(AIML)": (
            ("AIML101", "Artificial Intelligence Fundamentals"),
            ("AIML102", "Machine Learning"),
            ("AIML103", "Deep Learning"),
            ("AIML104", "Natural Language Processing"),
            ("AIML105", "Computer Vision"),
            ("AIML106", "AI Laboratory"),
        ),
        "CSM": (
            ("CSM101", "Machine Learning Fundamentals"),
            ("CSM102", "Statistical Modeling"),
            ("CSM103", "Data Mining"),
            ("CSM104", "Big Data Analytics"),
            ("CSM105", "Cloud Computing"),
            ("CSM106", "ML Laboratory"),
        ),
        "CSD": (
            ("CSD101", "Data Science Foundations"),
            ("CSD102", "Data Visualization"),
            ("CSD103", "Database Systems"),
            ("CSD104", "Data Analytics"),
            ("CSD105", "Statistical Computing"),
            ("CSD106", "Data Science Laboratory"),
        ),
        "ECE": (
            ("ECE101", "Digital Electronics"),
            ("ECE102", "Circuit Theory"),
            ("ECE103", "Analog Communication"),
            ("ECE104", "Microprocessors"),
            ("ECE105", "Signal Processing"),
            ("ECE106", "Electronics Laboratory"),
        ),
        "EEE": (
            ("EEE101", "Electrical Circuits"),
            ("EEE102", "Electrical Machines"),
            ("EEE103", "Power Systems"),
            ("EEE104", "Control Systems"),
            ("EEE105", "Renewable Energy"),
            ("EEE106", "Electrical Laboratory"),
        ),
        "IT": (
            ("IT101", "Information Systems"),
            ("IT102", "Operating Systems"),
            ("IT103", "Computer Networks"),
            ("IT104", "Web Technologies"),
            ("IT105", "Cyber Security"),
            ("IT106", "IT Laboratory"),
        ),
        "MECH": (
            ("MECH101", "Engineering Mechanics"),
            ("MECH102", "Thermodynamics"),
            ("MECH103", "Fluid Mechanics"),
            ("MECH104", "Machine Design"),
            ("MECH105", "Manufacturing Processes"),
            ("MECH106", "Mechanical Laboratory"),
        ),
        "CIVIL": (
            ("CIVIL101", "Strength of Materials"),
            ("CIVIL102", "Structural Analysis"),
            ("CIVIL103", "Surveying"),
            ("CIVIL104", "Geotechnical Engineering"),
            ("CIVIL105", "Transportation Engineering"),
            ("CIVIL106", "Civil Engineering Laboratory"),
        ),
        "BA": (
            ("EVS101", "Environmental Science"),
            ("BA102", "Business Analytics"),
            ("BA103", "Business Statistics"),
            ("BA104", "Data Visualization"),
            ("BA105", "Operations Analytics"),
            ("BA106", "Analytics Laboratory"),
        ),
        "DM": (
            ("MEN101", "Mentor"),
            ("DM102", "Design Fundamentals"),
            ("DM103", "Visual Communication"),
            ("DM104", "Digital Media"),
            ("DM105", "User Experience Design"),
            ("DM106", "Media Laboratory"),
        ),
    }
    departments = {item.code: item for item in Department.query.all()}
    for code in COLLEGE_BRANCHES:
        department = departments.get(code)
        if department is None:
            department = Department(name=branch_names[code], code=code)
            db.session.add(department)
            db.session.flush()
            departments[code] = department
        for subject_index, (subject_code, subject_name) in enumerate(subject_catalog[code], 1):
            subject = Subject.query.filter_by(code=subject_code).first()
            if subject is None:
                employee_id = f"FAC-{subject_code}"
                faculty = Faculty.query.filter_by(employee_id=employee_id).first()
                if faculty is None:
                    email = f"{subject_code.lower()}@campusmind.local"
                    suffix = 2
                    while User.query.filter_by(email=email).first():
                        email = f"{subject_code.lower()}.{suffix}@campusmind.local"
                        suffix += 1
                    user = User(
                        name=f"{code} Faculty {subject_index}",
                        email=email,
                        role="FACULTY",
                    )
                    user.set_password("faculty123")
                    db.session.add(user)
                    db.session.flush()
                    faculty = Faculty(
                        user_id=user.id,
                        department_id=department.id,
                        employee_id=employee_id,
                        designation="Lecturer",
                    )
                    db.session.add(faculty)
                    db.session.flush()
                subject = Subject(
                    code=subject_code,
                    name=subject_name,
                    department_id=department.id,
                    faculty_id=faculty.id,
                    section=("A", "B", "C")[(subject_index - 1) % 3],
                    credits=3,
                )
                db.session.add(subject)
                db.session.flush()
            else:
                subject.name = subject_name
                subject.department_id = department.id
                if subject.faculty_id is None:
                    faculty = Faculty.query.filter_by(department_id=department.id).first()
                    if faculty:
                        subject.faculty_id = faculty.id
            if subject.faculty is not None and subject.faculty not in subject.faculty_members:
                subject.faculty_members.append(subject.faculty)
    db.session.commit()


def validate_attendance_against_timetable(faculty_id, attendance_date, time_slot, subject_id=None, branch=None, section=None):
    if faculty_id is None or not attendance_date or not has_app_context():
        return False, "No valid timetable assignment found for this faculty, date, branch, section and period."
    try:
        selected_date = date.fromisoformat(str(attendance_date))
    except ValueError:
        return False, "No valid timetable assignment found for this faculty, date, branch, section and period."
    if selected_date > date.today():
        return False, "Attendance cannot be marked for a future date."
    day_name = DAYS[selected_date.weekday()] if selected_date.weekday() < len(DAYS) else None
    if day_name is None:
        return False, "No valid timetable assignment found for this faculty, date, branch, section and period."
    query = Timetable.query.filter_by(day=day_name, faculty_id=faculty_id)
    if time_slot:
        query = query.filter_by(time_slot=time_slot)
    if subject_id:
        query = query.filter_by(subject_id=subject_id)
    if branch:
        query = query.filter(Timetable.branch == str(branch).strip().upper())
    if section:
        query = query.filter(Timetable.section == str(section).strip())
    entry = query.first()
    if entry is None:
        return False, "No valid timetable assignment found for this faculty, date, branch, section and period."
    return True, entry


def timetable_conflict(entries, faculty_id, branch, section, room, exclude_id=None):
    for entry in entries:
        if exclude_id and entry.id == exclude_id:
            continue
        same_section = entry.branch.casefold() == branch.casefold() and entry.section.casefold() == section.casefold()
        if entry.faculty_id == faculty_id or same_section or entry.room.casefold() == room.casefold():
            return True
    return False


def faculty_subjects(faculty):
    return Subject.query.filter(
        (Subject.faculty_id == faculty.id) |
        Subject.faculty_members.any(id=faculty.id)
    ).distinct().order_by(Subject.code).all()


def faculty_can_access_subject(faculty, subject):
    return subject is not None and (
        subject.faculty_id == faculty.id or
        faculty in subject.faculty_members
    )


def build_faculty_workload(faculty, workload_date=None):
    workload_date = workload_date or date.today()
    timetable_entries = Timetable.query.filter_by(faculty_id=faculty.id).all()
    slot_order = {slot: index for index, slot in enumerate(TIME_SLOTS)}
    day_order = {day: index for index, day in enumerate(DAYS)}
    timetable_entries.sort(key=lambda entry: (day_order.get(entry.day, 99), slot_order.get(entry.time_slot, 99)))
    sections = sorted({f"{entry.branch}-{entry.section}" for entry in timetable_entries})
    teaching_periods = len(timetable_entries)
    period_hours = 50 / 60
    teaching_hours = round(teaching_periods * period_hours, 1)

    evaluator_assignments = EvaluatorAssignment.query.filter_by(created_by=faculty.id).all()
    pending_tasks = []
    for assignment in evaluator_assignments:
        for submission in assignment.submissions:
            latest_evaluation = submission.evaluations[-1] if submission.evaluations else None
            if latest_evaluation and latest_evaluation.status == "FACULTY_REVIEWED":
                continue
            deadline = assignment.deadline.replace(tzinfo=None) if assignment.deadline else None
            pending_tasks.append({
                "title": f"{assignment.title} · {submission.student.user.name}",
                "kind": "Assignment evaluation",
                "due": deadline.date() if deadline else None,
                "due_at": deadline,
                "estimated_minutes": 30,
                "assignment_id": assignment.id,
                "submission_id": submission.id,
            })
    for feedback in StudentFeedback.query.filter_by(faculty_id=faculty.id).filter(StudentFeedback.status != "FINALIZED").all():
        pending_tasks.append({
            "title": f"Student feedback · {feedback.student.user.name}",
            "kind": "Student feedback",
            "due": None,
            "due_at": feedback.updated_at,
            "estimated_minutes": 45,
            "feedback_id": feedback.id,
        })
    pending_tasks.sort(key=lambda task: (task["due"] is None, task["due"] or date.max, task["title"]))
    for task in pending_tasks:
        due = task["due"]
        if due is None:
            task["due_label"] = "No deadline"
            task["severity"] = "low"
        elif due < workload_date:
            task["due_label"] = "Overdue"
            task["severity"] = "high"
        elif due <= workload_date + timedelta(days=2):
            task["due_label"] = "Due soon"
            task["severity"] = "medium"
        else:
            task["due_label"] = due.strftime("%a, %b %-d") if os.name != "nt" else due.strftime("%a, %b %#d")
            task["severity"] = "low"
        task["estimate_label"] = f"{task['estimated_minutes']} min"

    selected_day = DAYS[workload_date.weekday()] if workload_date.weekday() < len(DAYS) else None
    today_entries = [entry for entry in timetable_entries if entry.day == selected_day]
    entries_by_slot = {entry.time_slot: entry for entry in today_entries}
    today_schedule = []
    available_slots = []
    for time_slot, time_label in TIME_SLOTS:
        if time_slot == LUNCH_SLOT:
            today_schedule.append({"time_slot": time_slot, "time_label": time_label, "kind": "lunch"})
        elif time_slot in entries_by_slot:
            entry = entries_by_slot[time_slot]
            today_schedule.append({"time_slot": time_slot, "time_label": time_label, "kind": "class", "entry": entry})
        else:
            available_slots.append(time_slot)
            today_schedule.append({"time_slot": time_slot, "time_label": time_label, "kind": "available"})
    available_hours = round(len(available_slots) * period_hours, 1)

    pending_evaluations = sum(task["kind"] == "Assignment evaluation" for task in pending_tasks)
    pending_feedback = len(pending_tasks) - pending_evaluations
    attendance_responsibilities = teaching_periods
    evaluation_hours = round(pending_evaluations * 30 / 60, 1)
    academic_task_hours = round(sum(task["estimated_minutes"] for task in pending_tasks) / 60, 1)
    attendance_hours = round(attendance_responsibilities * 10 / 60, 1)
    capacity_hours = round(len(DAYS) * len(CLASS_SLOTS) * period_hours, 1)
    workload_hours = round(teaching_hours + academic_task_hours + attendance_hours, 1)
    workload_percent = min(100, round(workload_hours / capacity_hours * 100)) if capacity_hours else 0
    if workload_percent >= 90:
        workload_level = "Very High"
        workload_tone = "very-high"
    elif workload_percent >= 75:
        workload_level = "High"
        workload_tone = "high"
    elif workload_percent >= 45:
        workload_level = "Moderate"
        workload_tone = "moderate"
    else:
        workload_level = "Balanced"
        workload_tone = "balanced"

    weekly_workload = []
    for day in DAYS:
        teaching_count = sum(entry.day == day for entry in timetable_entries)
        due_count = sum(task["due"] and task["due"].weekday() == day_order[day] for task in pending_tasks)
        weekly_workload.append({"day": day, "periods": teaching_count, "tasks": due_count, "total": teaching_count + due_count})
    max_weekly_value = max((item["total"] for item in weekly_workload), default=1)
    for item in weekly_workload:
        item["width"] = round(item["total"] / max_weekly_value * 100) if max_weekly_value else 0

    available_count = len(available_slots)
    if available_count and pending_tasks:
        insight = f"Today you have {available_count} available period{'s' if available_count != 1 else ''}. Your next available period can be used for {pending_tasks[0]['kind'].lower()}."
    elif pending_tasks:
        insight = f"You have {len(pending_tasks)} pending academic task{'s' if len(pending_tasks) != 1 else ''} and no free periods today."
    else:
        insight = "No pending academic tasks are recorded. Your available periods can stay open for student support."
    plan = [f"Complete {task['kind'].lower()}" for task in pending_tasks[:3]]
    return {
        "teaching_hours": teaching_hours,
        "teaching_periods": teaching_periods,
        "sections": sections,
        "pending_tasks": pending_tasks,
        "pending_task_count": len(pending_tasks),
        "pending_evaluations": pending_evaluations,
        "pending_feedback": pending_feedback,
        "available_hours": available_hours,
        "available_slots": available_slots,
        "today_schedule": today_schedule,
        "today_label": selected_day or "Weekend",
        "workload_percent": workload_percent,
        "workload_level": workload_level,
        "workload_tone": workload_tone,
        "teaching_load": teaching_hours,
        "academic_task_hours": academic_task_hours,
        "evaluation_hours": evaluation_hours,
        "attendance_hours": attendance_hours,
        "weekly_workload": weekly_workload,
        "insight": insight,
        "plan": plan,
    }


def build_assignment_analytics(assignments, submissions):
    evaluations = [submission.evaluations[-1] for submission in submissions if submission.evaluations]
    assignment_rows = []
    scores = []
    for assignment in assignments:
        assignment_submissions = list(assignment.submissions)
        assignment_evaluations = [item.evaluations[-1] for item in assignment_submissions if item.evaluations]
        assignment_scores = [item.ai_score for item in assignment_evaluations if item.ai_score is not None]
        scores.extend(assignment_scores)
        assignment_rows.append({
            "assignment": assignment,
            "submissions": len(assignment_submissions),
            "ai_evaluated": len(assignment_evaluations),
            "faculty_reviewed": sum(item.status == "FACULTY_REVIEWED" for item in assignment_evaluations),
            "average_score": round(sum(assignment_scores) / len(assignment_scores), 1) if assignment_scores else None,
            "pending_review": sum(item.status != "FACULTY_REVIEWED" for item in assignment_evaluations),
        })
    distribution = {
        "90-100": sum(score >= 90 for score in scores),
        "80-89": sum(80 <= score < 90 for score in scores),
        "70-79": sum(70 <= score < 80 for score in scores),
        "60-69": sum(60 <= score < 70 for score in scores),
        "Below 60": sum(score < 60 for score in scores),
    }
    subject = assignments[0].subject if assignments else None
    subject_scores = scores
    total_submissions = len(submissions)
    enrolled_students = 0
    for assignment in assignments:
        enrolled_students += Student.query.join(Department).filter(Department.code == assignment.course_branch, Student.section == assignment.section).count()
    reviewed = sum(item.status == "FACULTY_REVIEWED" for item in evaluations)
    return {
        "assignments": assignment_rows,
        "distribution": distribution,
        "subject": subject,
        "average_score": round(sum(subject_scores) / len(subject_scores), 1) if subject_scores else None,
        "highest_score": max(subject_scores) if subject_scores else None,
        "lowest_score": min(subject_scores) if subject_scores else None,
        "submission_rate": round(total_submissions / enrolled_students * 100, 1) if enrolled_students else 0,
        "ai_evaluation_rate": round(len(evaluations) / total_submissions * 100, 1) if total_submissions else 0,
        "faculty_review_rate": round(reviewed / len(evaluations) * 100, 1) if evaluations else 0,
        "pending_reviews": sum(item.status != "FACULTY_REVIEWED" for item in evaluations),
        "pending_evaluations": sum(not submission.evaluations for submission in submissions),
    }


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        app.config["SQLALCHEMY_DATABASE_URI"] = Config.resolve_database_url(database_url)
    demo_mode = os.getenv("DEMO_MODE")
    if demo_mode is not None:
        app.config["DEMO_MODE"] = demo_mode.lower() in {"1", "true", "yes", "on"}
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    if not app.config["SECRET_KEY"]:
        if not app.config["DEMO_MODE"]:
            raise RuntimeError("SECRET_KEY must be set when DEMO_MODE is disabled.")
        app.config["SECRET_KEY"] = secrets.token_hex(32)
    db.init_app(app)
    login_manager.init_app(app)

    @app.before_request
    def protect_state_changing_requests():
        if request.headers.get("X-Forwarded-Proto", request.scheme) == "http" and request.host.endswith("onrender.com"):
            return redirect(request.url.replace("http://", "https://", 1), code=308)
        if request.method != "POST":
            return None
        submitted = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
        expected = session.get("csrf_token")
        if not submitted or not expected or not hmac.compare_digest(submitted, expected):
            abort(400, description="Invalid CSRF token.")
        return None

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response
    with app.app_context():
        db.create_all()
        ensure_parent_alert_schema()
        ensure_timetable_schema()
        ensure_college_catalog()
        if app.config["DEMO_MODE"]:
            student_count = Student.query.count()
            admin_user = User.query.filter_by(role="ADMIN").first()
            faculty_user = User.query.filter_by(role="FACULTY").first()
            student_start = Student.query.filter_by(student_id="25NU1A4201").first()
            student_end = Student.query.filter_by(student_id="25NU1A4266").first()
            subjects = Subject.query.all()
            valid_subject_ownership = all(subject.faculty_members for subject in subjects)
            needs_seed = (
                not User.query.first()
                or admin_user is None
                or faculty_user is None
                or student_count == 0
                or student_start is None
                or student_end is None
                or not valid_subject_ownership
            )
            if needs_seed:
                from seed_data import seed
                seed(app)
            ensure_student_population()
            ensure_complete_demo_catalog()
            ensure_demo_parent_data()
            ensure_college_catalog()
            faculty_by_department = {}
            for item in Faculty.query.all():
                faculty_by_department.setdefault(item.department.code, []).append(item)
            if Timetable.query.count() == 0:
                seed_demo_timetable(faculty_by_department)
                db.session.commit()
            ensure_demo_timetable(faculty_by_department)
            db.session.commit()
            from seed_data import seed_demo_academic_data
            seed_demo_academic_data()
            from seed_data import seed_assignment_demo_data
            seed_assignment_demo_data()
    register_routes(app)
    return app


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def role_required(*roles):
    allowed_roles = {role.upper() for role in roles}

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if (current_user.role or "").upper() not in allowed_roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


admin_required = role_required("ADMIN")
faculty_required = role_required("FACULTY")
student_required = role_required("STUDENT")


def chart_json(student):
    figure = go.Figure(go.Bar(
        x=[student.attendance, student.average_grade, student.engagement, student.wellbeing],
        y=["Attendance", "Average grade", "Engagement", "Wellbeing"],
        orientation="h", marker_color=["#e36b4f", "#277a78", "#e2a84b", "#60728a"],
        text=[f"{value:.0f}%" for value in [student.attendance, student.average_grade, student.engagement, student.wellbeing]],
        textposition="auto",
    ))
    figure.update_layout(height=255, margin=dict(l=0, r=10, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", xaxis=dict(range=[0, 100], showgrid=False, showticklabels=False), yaxis=dict(showgrid=False, autorange="reversed"), font=dict(family="DM Sans"))
    return json.dumps(figure, cls=plotly.utils.PlotlyJSONEncoder)


def dashboard_charts(student):
    subject_marks = {}
    subject_attendance = {}
    for mark in student.marks:
        subject_marks.setdefault(mark.subject.code, {"name": mark.subject.name, "scores": []})["scores"].append(mark.percentage)
    for record in student.attendances:
        subject_attendance.setdefault(record.subject.code, {"name": record.subject.name, "present": 0, "total": 0})["total"] += 1
        subject_attendance[record.subject.code]["present"] += int(record.present)

    subject_labels = [item["name"] for item in subject_marks.values()]
    subject_scores = [round(sum(item["scores"]) / len(item["scores"]), 1) for item in subject_marks.values()]
    attendance_labels = [item["name"] for item in subject_attendance.values()]
    attendance_scores = [round(item["present"] / item["total"] * 100, 1) for item in subject_attendance.values()]
    trend_marks = sorted(student.marks, key=lambda item: item.id)
    trend_labels = [f"{mark.subject.code} · {mark.assessment_name}" for mark in trend_marks]
    trend_scores = [round(mark.percentage, 1) for mark in trend_marks]

    common = {"paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "rgba(0,0,0,0)", "font": {"family": "DM Sans", "color": "#17252c"}}
    performance = go.Figure(go.Bar(x=subject_scores, y=subject_labels, orientation="h", marker_color="#277a78", text=[f"{score:.0f}%" for score in subject_scores], textposition="auto"))
    performance.update_layout(**common, height=300, margin=dict(l=0, r=20, t=8, b=12), xaxis=dict(range=[0, 100], showgrid=False, showticklabels=False), yaxis=dict(showgrid=False, autorange="reversed"))
    trend = go.Figure(go.Scatter(x=trend_labels, y=trend_scores, mode="lines+markers", line=dict(color="#e36b4f", width=3), marker=dict(size=8, color="#e36b4f")))
    trend.update_layout(**common, height=300, margin=dict(l=0, r=10, t=8, b=55), yaxis=dict(range=[0, 100], showgrid=True, gridcolor="#e9ece7", ticksuffix="%"), xaxis=dict(showgrid=False, tickangle=-35))
    attendance = go.Figure(go.Bar(x=attendance_labels, y=attendance_scores, marker_color="#e2a84b", text=[f"{score:.0f}%" for score in attendance_scores], textposition="auto"))
    attendance.update_layout(**common, height=300, margin=dict(l=0, r=10, t=8, b=55), yaxis=dict(range=[0, 100], showgrid=True, gridcolor="#e9ece7", ticksuffix="%"), xaxis=dict(showgrid=False, tickangle=-25))
    return [json.dumps(figure, cls=plotly.utils.PlotlyJSONEncoder) for figure in (performance, trend, attendance)]


def academic_health(student):
    return round(student.attendance * 0.30 + student.average_grade * 0.40 + student.engagement * 0.15 + student.wellbeing * 0.15)


def career_readiness(student):
    if not student.student_skills:
        return 0
    return round(sum(item.proficiency for item in student.student_skills) / len(student.student_skills))


def subject_averages(student):
    grouped = {}
    for mark in student.marks:
        grouped.setdefault(mark.subject.name, []).append(mark.percentage)
    return sorted(
        [{"subject": name, "average": round(sum(scores) / len(scores), 1)} for name, scores in grouped.items()],
        key=lambda item: item["average"],
    )


def performance_trend(student):
    marks = sorted(student.marks, key=lambda item: item.id)
    if len(marks) < 2:
        return {"label": "Not enough data", "delta": 0, "detail": "At least two recorded marks are needed to compare performance."}
    midpoint = max(1, len(marks) // 2)
    earlier = sum(mark.percentage for mark in marks[:midpoint]) / len(marks[:midpoint])
    recent = sum(mark.percentage for mark in marks[midpoint:]) / len(marks[midpoint:])
    delta = round(recent - earlier, 1)
    label = "Improving" if delta > 2 else "Declining" if delta < -2 else "Stable"
    return {"label": label, "delta": delta, "detail": f"Recent average is {recent:.1f}% versus {earlier:.1f}% earlier."}


def marks_performance_trend(marks):
    ordered = sorted(marks, key=lambda item: item.id)
    if len(ordered) < 2:
        return {"label": "Data unavailable", "delta": None, "detail": "At least two recorded marks are needed to compare performance."}
    midpoint = max(1, len(ordered) // 2)
    earlier = sum(mark.percentage for mark in ordered[:midpoint]) / len(ordered[:midpoint])
    recent = sum(mark.percentage for mark in ordered[midpoint:]) / len(ordered[midpoint:])
    delta = round(recent - earlier, 1)
    return {"label": "Improving" if delta > 2 else "Declining" if delta < -2 else "Stable", "delta": delta, "detail": "Subject assessment trend from recorded marks."}


def register_routes(app):
    def role_dashboard():
        role = (current_user.role or "").upper()
        if role == "FACULTY":
            return redirect(url_for("faculty_dashboard"))
        if role == "ADMIN":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("student_dashboard"))

    def timetable_context(entries, role, week_offset, view):
        offset = max(-52, min(52, week_offset))
        dates = week_dates(offset)
        visible_days = list(DAYS)
        if view == "today":
            today_name = DAYS[date.today().weekday()] if date.today().weekday() < len(DAYS) else None
            visible_days = [today_name] if today_name else []
        status, current_entry, next_entry = class_period_status(entries)
        return {
            "entries": entries,
            "entry_grid": timetable_grid(entries),
            "days": visible_days,
            "all_days": DAYS,
            "week_dates": dates,
            "date_by_day": dict(dates),
            "week_offset": offset,
            "view": view,
            "time_slots": TIME_SLOTS,
            "lunch_slot": LUNCH_SLOT,
            "time_labels": TIME_LABELS,
            "current_status": status,
                        "current_entry": current_entry,
                        "next_entry": next_entry,
            "today_name": status["day"],
            "role": role,
        }

    def timetable_conflict(day, time_slot, faculty_id, branch, section, room, exclude_id=None):
        entries = Timetable.query.filter_by(day=day, time_slot=time_slot).all()
        return globals()["timetable_conflict"](entries, faculty_id, branch, section, room, exclude_id)

    def timetable_form_values():
        day = request.form.get("day", "")
        time_slot = request.form.get("time_slot", "")
        subject_id = request.form.get("subject_id", type=int)
        branch = (request.form.get("branch") or "").strip().upper()
        section = (request.form.get("section") or "").strip()
        room = (request.form.get("room") or "").strip()
        if day not in DAYS or time_slot not in CLASS_SLOTS or not subject_id or not branch or not section or not room:
            raise ValueError("Enter a valid day, time slot, subject, branch, section, and room.")
        subject = db.session.get(Subject, subject_id)
        faculty_id = request.form.get("faculty_id", type=int)
        faculty = next((item for item in subject.faculty_members if item.id == faculty_id), None) if subject and faculty_id else subject.faculty if subject else None
        if subject is None or faculty is None:
            raise ValueError("Select a subject with an assigned faculty member.")
        if len(faculty.assigned_subjects) != 1:
            assigned_subject = faculty.assigned_subjects[0].name if faculty.assigned_subjects else "another subject"
            raise ValueError(f"Faculty is already assigned to {assigned_subject}. A faculty member can teach only one subject.")
        if branch not in COLLEGE_BRANCHES:
            raise ValueError("Select a supported college branch.")
        return day, time_slot, subject.name, subject.id, faculty.id, branch[:40], section[:20], room[:80]

    @app.context_processor
    def inject_globals():
        csrf_token = session.setdefault("csrf_token", secrets.token_urlsafe(32))
        unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count() if current_user.is_authenticated else 0
        admin_user = User.query.filter_by(role="ADMIN").first()
        faculty_user = User.query.filter_by(role="FACULTY").first()
        return {
            "unread_notifications": unread,
            "demo_mode": current_app.config["DEMO_MODE"],
            "demo_admin": admin_user,
            "demo_faculty": faculty_user,
            "demo_admin_password": "admin123" if current_app.config["DEMO_MODE"] else None,
            "demo_faculty_password": "faculty123" if current_app.config["DEMO_MODE"] else None,
            "csrf_token": csrf_token,
            "mask_phone": mask_mobile,
        }

    @app.route("/", methods=["GET"])
    def index():
        return role_dashboard() if current_user.is_authenticated else redirect(url_for("login"))

    @app.errorhandler(403)
    def forbidden_error(error):
        if current_user.is_authenticated:
            return render_template("403.html", role=(current_user.role or "").upper()), 403
        return redirect(url_for("login"))

    @app.errorhandler(400)
    def bad_request_error(error):
        if getattr(error, "description", "") == "Invalid CSRF token.":
            flash("Your login session expired. Refresh this page and try again.", "warning")
            return render_template("login.html"), 400
        return error

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return role_dashboard()
        if request.method == "POST":
            flash("Please use the correct login portal for your account.", "warning")
            return render_template("login.html")
        return render_template("login.html")

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if current_user.is_authenticated:
            if current_user.role.upper() == "ADMIN":
                return redirect(url_for("admin_dashboard"))
            flash("Please use the correct login portal for your account.", "warning")
            return redirect(url_for("login"))

        if request.method == "POST":
            username = (request.form.get("username") or "").strip().casefold()
            password = request.form.get("password") or ""
            user = User.query.filter_by(email=username.lower()).first()
            if user and user.role.upper() == "ADMIN" and user.check_password(password):
                login_user(user)
                return redirect(url_for("admin_dashboard"))
            if user and user.role.upper() != "ADMIN":
                flash("Please use the correct login portal for your account.", "warning")
                return render_template("login.html", active_login="admin")
            flash("Invalid username or password.", "danger")
            return render_template("login.html", active_login="admin")

        return render_template("login.html", active_login="admin")

    @app.route("/faculty/login", methods=["GET", "POST"])
    def faculty_login():
        if current_user.is_authenticated:
            if current_user.role.upper() == "FACULTY":
                return redirect(url_for("faculty_dashboard"))
            flash("Please use the correct login portal for your account.", "warning")
            return redirect(url_for("login"))

        if request.method == "POST":
            username = (request.form.get("username") or "").strip().casefold()
            password = request.form.get("password") or ""
            faculty = None
            if username.startswith("faculty") and username[7:].isdigit():
                faculty = Faculty.query.filter_by(id=int(username[7:])).first()
            if faculty is None:
                faculty = Faculty.query.join(User).filter((User.email == username.lower()) | (Faculty.employee_id.ilike(username))).first()
            user = faculty.user if faculty else None
            if user and user.role.upper() == "FACULTY" and user.check_password(password):
                login_user(user)
                return redirect(url_for("faculty_dashboard"))
            if user and user.role.upper() != "FACULTY":
                flash("Please use the correct login portal for your account.", "warning")
                return render_template("login.html", active_login="faculty")
            flash("Invalid username or password.", "danger")
            return render_template("login.html", active_login="faculty")

        return render_template("login.html", active_login="faculty")

    @app.route("/student/login", methods=["GET", "POST"])
    def student_login():
        if current_user.is_authenticated:
            if current_user.role.upper() == "STUDENT":
                return redirect(url_for("student_dashboard"))
            flash("Please use the correct login portal for your account.", "warning")
            return redirect(url_for("login"))

        if request.method == "POST":
            roll_number = (request.form.get("roll_number") or "").replace(" ", "").replace("-", "").strip().upper()
            password = request.form.get("password") or ""
            student = Student.query.filter(func.upper(Student.student_id) == roll_number).first()
            user = student.user if student else None
            if user and user.role.upper() == "STUDENT" and user.check_password(password):
                login_user(user)
                return redirect(url_for("student_dashboard"))
            if user and user.role.upper() != "STUDENT":
                flash("Please use the correct login portal for your account.", "warning")
                return render_template("login.html", active_login="student")
            flash("Invalid username or password.", "danger")
            return render_template("login.html", active_login="student")

        return render_template("login.html", active_login="student")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        return role_dashboard()

    @app.route("/student/timetable")
    @role_required("STUDENT")
    def student_timetable():
        student = current_user.student_profile
        entries = Timetable.query.filter_by(branch=student.department.code, section=student.section).all()
        context = timetable_context(entries, "student", request.args.get("week", 0, type=int), request.args.get("view", "week"))
        return render_template("timetable.html", student=student, **context)

    @app.route("/faculty/timetable")
    @role_required("FACULTY")
    def faculty_timetable():
        faculty = current_user.faculty_profile
        subject_filter = (request.args.get("subject") or "").strip()
        query = Timetable.query.filter_by(faculty_id=faculty.id)
        if subject_filter:
            query = query.filter_by(subject=subject_filter)
        entries = query.all()
        context = timetable_context(entries, "faculty", request.args.get("week", 0, type=int), request.args.get("view", "week"))
        context["subject_filter"] = subject_filter
        context["faculty_subjects"] = [subject.name for subject in faculty.assigned_subjects]
        return render_template("timetable.html", faculty=faculty, **context)

    @app.route("/admin/timetable")
    @role_required("ADMIN")
    def admin_timetable():
        edit_id = request.args.get("edit", type=int)
        selected = {
            "branch": (request.args.get("branch") or "").strip().upper(),
            "section": (request.args.get("section") or "").strip(),
            "day": (request.args.get("day") or "").strip(),
            "faculty": request.args.get("faculty", type=int),
            "subject": request.args.get("subject", type=int),
            "room": (request.args.get("room") or "").strip(),
        }
        query = Timetable.query.join(Subject, Timetable.subject_id == Subject.id)
        if selected["branch"]:
            query = query.filter(Timetable.branch == selected["branch"])
        if selected["section"]:
            query = query.filter(Timetable.section == selected["section"])
        if selected["day"] in DAYS:
            query = query.filter(Timetable.day == selected["day"])
        if selected["faculty"]:
            query = query.filter(Timetable.faculty_id == selected["faculty"])
        if selected["subject"]:
            query = query.filter(Timetable.subject_id == selected["subject"])
        if selected["room"]:
            query = query.filter(Timetable.room.ilike(f"%{selected['room']}%"))
        entries = query.order_by(Timetable.day, Timetable.time_slot, Timetable.branch, Timetable.section).all()
        if request.args.get("view") in {"grid", "today"}:
            context = timetable_context(entries, "admin", request.args.get("week", 0, type=int), request.args.get("view", "grid"))
            return render_template("timetable.html", **context)
        students = Student.query.all()
        branches = sorted(set(COLLEGE_BRANCHES) | {student.department.code for student in students} | {faculty.department.code for faculty in Faculty.query.all()})
        return render_template("admin_timetable.html", entries=entries, faculties=Faculty.query.order_by(Faculty.employee_id).all(), subjects=Subject.query.order_by(Subject.code).all(), days=DAYS, class_slots=CLASS_SLOTS, time_labels=TIME_LABELS, branches=branches, sections=sorted({student.section for student in students}), rooms=sorted({entry.room for entry in Timetable.query.order_by(Timetable.room).all()}), selected=selected, editing=db.session.get(Timetable, edit_id) if edit_id else None)
    @app.route("/admin/timetable/save", methods=["POST"])
    @role_required("ADMIN")
    def save_timetable():
        try:
            values = timetable_form_values()
            entry_id = request.form.get("entry_id", type=int)
            entry = db.session.get(Timetable, entry_id) if entry_id else Timetable()
            if entry_id and entry is None:
                abort(404)
            if timetable_conflict(values[0], values[1], values[4], values[5], values[6], values[7], entry_id):
                raise ValueError("Timetable conflict detected. Please choose another slot.")
            entry.day, entry.time_slot, entry.subject, entry.subject_id, entry.faculty_id, entry.branch, entry.section, entry.room = values
            db.session.add(entry)
            db.session.commit()
            flash("Timetable entry saved.", "success")
        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
        return redirect(url_for("admin_timetable"))

    @app.route("/admin/timetable/generate", methods=["POST"])
    @role_required("ADMIN")
    def generate_timetable():
        try:
            generate_complete_timetable()
            flash("Complete timetable generated for every branch and section.", "success")
        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
        return redirect(url_for("admin_timetable"))

    @app.route("/admin/timetable/<int:entry_id>/delete", methods=["POST"])
    @role_required("ADMIN")
    def delete_timetable(entry_id):
        entry = Timetable.query.get_or_404(entry_id)
        db.session.delete(entry)
        db.session.commit()
        flash("Timetable entry deleted.", "success")
        return redirect(url_for("admin_timetable"))

    @app.route("/student/dashboard")
    @role_required("STUDENT")
    def student_dashboard():
        student = current_user.student_profile
        assessments = sorted(student.marks, key=lambda item: item.id, reverse=True)[:5]
        pending_assignments = [item for item in student.assignments if item.status != "submitted"]
        recommendations = sorted(student.recommendations, key=lambda item: item.created_at, reverse=True)[:4]
        charts = dashboard_charts(student)
        feedback = StudentFeedback.query.filter_by(student_id=student.id, status="FINALIZED").order_by(StudentFeedback.updated_at.desc()).all()
        return render_template("student_dashboard.html", student=student, feedback=feedback, risk=risk_model.predict(student), health_score=academic_health(student), career_readiness=career_readiness(student), assessments=assessments, pending_assignments=pending_assignments, recommendations=recommendations, subject_performance_chart=charts[0], performance_trend_chart=charts[1], attendance_by_subject_chart=charts[2])

    def student_owned_quiz(quiz_id):
        return PDFQuiz.query.filter_by(id=quiz_id, student_id=current_user.student_profile.id).first_or_404()

    @app.route("/student/pdf-quiz", methods=["GET", "POST"])
    @role_required("STUDENT")
    def student_pdf_quiz():
        student = current_user.student_profile
        if request.method == "POST":
            uploaded = request.files.get("pdf_file")
            if not uploaded or not uploaded.filename:
                flash("Choose a PDF study material first.", "warning")
                return redirect(url_for("student_pdf_quiz"))
            filename = secure_filename(uploaded.filename)
            if not filename.lower().endswith(".pdf") or uploaded.mimetype not in {"application/pdf", "application/octet-stream", ""}:
                flash("Only readable PDF files are supported.", "warning")
                return redirect(url_for("student_pdf_quiz"))
            try:
                extracted_text, page_count, pages = extract_pdf(uploaded)
            except Exception:
                flash("Unable to read this PDF. Please upload a normal text-based PDF.", "warning")
                return redirect(url_for("student_pdf_quiz"))
            if len(extracted_text.strip()) < 200:
                flash("Unable to generate a reliable quiz because this PDF does not contain enough readable content.", "warning")
                return redirect(url_for("student_pdf_quiz"))
            try:
                question_count = int(request.form.get("question_count", 10))
            except (TypeError, ValueError):
                question_count = 10
            difficulty = request.form.get("difficulty", "Mixed")
            question_type = request.form.get("question_type", "Mixed")
            time_limit = request.form.get("time_limit", type=int)
            if question_count not in PDF_QUIZ_COUNTS or difficulty not in PDF_QUIZ_DIFFICULTIES or question_type not in PDF_QUIZ_TYPES:
                flash("Check the quiz settings and try again.", "warning")
                return redirect(url_for("student_pdf_quiz"))
            questions, error = generate_questions(pages, question_count, difficulty, question_type, app.config["LLM_API_KEY"], app.config["LLM_MODEL"], app.config["LLM_BASE_URL"])
            if error:
                flash(error, "warning")
                return redirect(url_for("student_pdf_quiz"))
            stored_name = f"{uuid.uuid4().hex}.pdf"
            upload_dir = os.path.join(app.instance_path, "private_pdf_quizzes")
            os.makedirs(upload_dir, exist_ok=True)
            uploaded.stream.seek(0)
            uploaded.save(os.path.join(upload_dir, stored_name))
            material = PDFStudyMaterial(student_id=student.id, filename=filename, stored_file_reference=stored_name, page_count=page_count, extracted_text=extracted_text, page_text=json.dumps(pages))
            quiz = PDFQuiz(student_id=student.id, study_material=material, question_count=len(questions), difficulty=difficulty, question_type=question_type, time_limit=time_limit)
            db.session.add(quiz)
            db.session.flush()
            for order, item in enumerate(questions, 1):
                db.session.add(PDFQuizQuestion(quiz_id=quiz.id, question_order=order, question=item["question"], options=json.dumps(item["options"]), correct_answer=item["correct_answer"], explanation=item["explanation"], topic=item["topic"], difficulty=item["difficulty"], source_page=item["source_page"], source_quote=item["source_quote"]))
            db.session.commit()
            return redirect(url_for("student_pdf_quiz_take", quiz_id=quiz.id))
        history = PDFQuiz.query.filter_by(student_id=student.id, status="COMPLETED").order_by(PDFQuiz.created_at.desc()).limit(10).all()
        return render_template("pdf_quiz.html", history=history, question_counts=PDF_QUIZ_COUNTS, difficulties=PDF_QUIZ_DIFFICULTIES, question_types=PDF_QUIZ_TYPES)

    @app.route("/student/pdf-quiz/<int:quiz_id>", methods=["GET", "POST"])
    @role_required("STUDENT")
    def student_pdf_quiz_take(quiz_id):
        quiz = student_owned_quiz(quiz_id)
        if request.method == "POST" and quiz.status == "IN_PROGRESS":
            correct = 0
            for item in quiz.questions:
                answer = (request.form.get(f"question_{item.id}") or "").strip()
                item.student_answer = answer
                item.is_correct = answer == item.correct_answer
                correct += int(item.is_correct)
            quiz.score = correct
            quiz.percentage = round(correct / len(quiz.questions) * 100, 1) if quiz.questions else 0
            quiz.time_taken = max(0, int((datetime.now(timezone.utc) - quiz.created_at.replace(tzinfo=timezone.utc)).total_seconds()))
            quiz.status = "COMPLETED"
            quiz.completed_at = datetime.now(timezone.utc)
            db.session.commit()
            return redirect(url_for("student_pdf_quiz_result", quiz_id=quiz.id))
        if quiz.status == "COMPLETED":
            return redirect(url_for("student_pdf_quiz_result", quiz_id=quiz.id))
        return render_template("pdf_quiz_take.html", quiz=quiz, questions=quiz.questions)

    @app.route("/student/pdf-quiz/<int:quiz_id>/result")
    @role_required("STUDENT")
    def student_pdf_quiz_result(quiz_id):
        quiz = student_owned_quiz(quiz_id)
        if quiz.status != "COMPLETED":
            return redirect(url_for("student_pdf_quiz_take", quiz_id=quiz.id))
        topic_counts = {}
        for item in quiz.questions:
            topic_counts.setdefault(item.topic, [0, 0])
            topic_counts[item.topic][1] += 1
            topic_counts[item.topic][0] += int(item.is_correct is True)
        weak_topics = sorted(({"topic": topic, "percentage": round(values[0] / values[1] * 100), "correct": values[0], "total": values[1]} for topic, values in topic_counts.items()), key=lambda item: item["percentage"])
        return render_template("pdf_quiz_result.html", quiz=quiz, weak_topics=weak_topics)

    @app.route("/student/pdf-quiz/<int:quiz_id>/retry", methods=["POST"])
    @role_required("STUDENT")
    def student_pdf_quiz_retry(quiz_id):
        previous = student_owned_quiz(quiz_id)
        pages = json.loads(previous.study_material.page_text or "[]")
        weak_only = request.form.get("mode") == "weak"
        weak_topics = []
        if weak_only:
            try:
                weak_topic_items = json.loads(request.form.get("weak_topics", "[]"))
                weak_topics = [
                    item["topic"]
                    for item in weak_topic_items
                    if isinstance(item, dict) and item.get("topic")
                ]
            except json.JSONDecodeError:
                weak_topics = []
        questions, error = generate_questions(pages, previous.question_count, previous.difficulty, previous.question_type, app.config["LLM_API_KEY"], app.config["LLM_MODEL"], app.config["LLM_BASE_URL"], weak_topics=weak_topics, excluded_questions=[item.question for item in previous.questions])
        if error:
            flash(error, "warning")
            return redirect(url_for("student_pdf_quiz_result", quiz_id=quiz_id))
        quiz = PDFQuiz(student_id=current_user.student_profile.id, study_material=previous.study_material, question_count=len(questions), difficulty=previous.difficulty, question_type=previous.question_type, time_limit=previous.time_limit)
        db.session.add(quiz)
        db.session.flush()
        for order, item in enumerate(questions, 1):
            db.session.add(PDFQuizQuestion(quiz_id=quiz.id, question_order=order, question=item["question"], options=json.dumps(item["options"]), correct_answer=item["correct_answer"], explanation=item["explanation"], topic=item["topic"], difficulty=item["difficulty"], source_page=item["source_page"], source_quote=item["source_quote"]))
        db.session.commit()
        return redirect(url_for("student_pdf_quiz_take", quiz_id=quiz.id))

    @app.route("/student/pdf-quiz/<int:quiz_id>/source/<int:question_id>")
    @role_required("STUDENT")
    def student_pdf_quiz_source(quiz_id, question_id):
        quiz = student_owned_quiz(quiz_id)
        question = PDFQuizQuestion.query.filter_by(id=question_id, quiz_id=quiz.id).first_or_404()
        return jsonify({"filename": quiz.study_material.filename, "page": question.source_page, "quote": question.source_quote})

    @app.route("/student/pdf-quiz/history")
    @role_required("STUDENT")
    def student_pdf_quiz_history():
        quizzes = PDFQuiz.query.filter_by(student_id=current_user.student_profile.id, status="COMPLETED").order_by(PDFQuiz.created_at.desc()).all()
        return render_template("pdf_quiz_history.html", quizzes=quizzes)

    @app.route("/api/predict-risk", methods=["GET", "POST"])
    @role_required("STUDENT")
    def api_predict_risk():
        student = current_user.student_profile
        source = student
        if request.method == "POST" and request.is_json:
            payload = request.get_json(silent=True) or {}
            if payload:
                missing = [feature for feature in FEATURES if feature not in payload]
                if missing:
                    return jsonify({"error": "Missing risk features", "missing": missing}), 400
                try:
                    source = {feature: float(payload[feature]) for feature in FEATURES}
                except (TypeError, ValueError):
                    return jsonify({"error": "All risk features must be numeric."}), 400
        prediction = predict_risk_for(source)
        prediction["student_id"] = student.student_id
        prediction["disclaimer"] = "Hackathon prototype trained on demo data. This is not a guaranteed academic prediction or a medical assessment."
        return jsonify(prediction)

    @app.route("/student/ai-explanation")
    @role_required("STUDENT")
    def student_ai_explanation():
        return jsonify(explain_risk(current_user.student_profile))

    @app.route("/performance")
    @role_required("STUDENT")
    def performance():
        student = current_user.student_profile
        return render_template("performance.html", student=student, risk=risk_model.predict(student), impacts=risk_model.feature_impact(student), chart=chart_json(student))

    @app.route("/student/learning-path", methods=["GET", "POST"])
    @role_required("STUDENT")
    def learning_path():
        student = current_user.student_profile
        analysis = analyze_student_performance(student)
        daily_plan = None
        selected_path = None
        if request.method == "POST":
            action = request.form.get("action", "build")
            if action == "build":
                priorities = identify_priority_areas(analysis)
                if not priorities:
                    flash("Insufficient data: at least two recorded assessments for a subject are needed to build a learning path.", "warning")
                else:
                    LearningPath.query.filter_by(student_id=student.id, is_current=True).update({"is_current": False}, synchronize_session=False)
                    for area in priorities:
                        path = LearningPath(student_id=student.id, subject_id=area["subject_id"], priority=area["priority"], reason=area["reason"], baseline_score=area["score"], analysis_level=area["analysis_level"])
                        db.session.add(path)
                        db.session.flush()
                        for order, step in enumerate(generate_learning_path(area), 1):
                            db.session.add(LearningPathStep(learning_path_id=path.id, title=step["title"], description=step["description"], step_order=order))
                    db.session.commit()
                    flash("Your evidence-based learning paths are ready.", "success")
                return redirect(url_for("learning_path"))
            if action == "daily_plan":
                path = LearningPath.query.filter_by(id=request.form.get("path_id", type=int), student_id=student.id, is_current=True).first()
                if path:
                    area = next((item for item in analysis["subjects"] if item["subject_id"] == path.subject_id), None)
                    if area:
                        try:
                            daily_plan = generate_study_session(area, request.form.get("minutes", type=int))
                        except ValueError as error:
                            flash(str(error), "warning")
                    selected_path = path
        paths = LearningPath.query.filter_by(student_id=student.id, is_current=True).order_by(LearningPath.created_at.desc()).all()
        paths.sort(key=lambda item: {"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(item.priority, 3))
        selected_id = request.args.get("path_id", type=int)
        if selected_id:
            selected_path = next((path for path in paths if path.id == selected_id), None)
        if selected_path is None and paths:
            selected_path = paths[0]
        progress = {}
        for path in paths:
            latest = path.assessments[-1] if path.assessments else None
            progress[path.id] = analyze_learning_progress(path.baseline_score, latest.score if latest else None)
        return render_template("learning_path.html", student=student, analysis=analysis, paths=paths, selected_path=selected_path, progress=progress, daily_plan=daily_plan)

    @app.route("/student/learning-path/steps/<int:step_id>", methods=["POST"])
    @role_required("STUDENT")
    def update_learning_path_step(step_id):
        step = LearningPathStep.query.join(LearningPath).filter(LearningPathStep.id == step_id, LearningPath.student_id == current_user.student_profile.id).first_or_404()
        status = (request.get_json(silent=True) or {}).get("status", "").upper()
        if status not in {"NOT_STARTED", "IN_PROGRESS", "COMPLETED"}:
            return jsonify({"error": "Invalid learning step status."}), 400
        step.status = status
        step.completed_at = datetime.now(timezone.utc) if status == "COMPLETED" else None
        db.session.commit()
        return jsonify({"id": step.id, "status": step.status})

    @app.route("/student/learning-path/<int:path_id>/assessment", methods=["GET", "POST"])
    @role_required("STUDENT")
    def learning_path_assessment(path_id):
        path = LearningPath.query.filter_by(id=path_id, student_id=current_user.student_profile.id).first_or_404()
        area = analyze_student_performance(current_user.student_profile)
        subject_area = next((item for item in area["subjects"] if item["subject_id"] == path.subject_id), None)
        if not subject_area:
            flash("Insufficient data for this learning path.", "warning")
            return redirect(url_for("learning_path"))
        questions = generate_assessment(subject_area)
        if request.method == "POST":
            answers = {question["id"]: request.form.get(question["id"], "") for question in questions}
            correct = sum(str(question["answer"]) == answers[question["id"]] for question in questions)
            score = round(correct / len(questions) * 100, 1)
            db.session.add(LearningAssessment(student_id=current_user.student_profile.id, learning_path_id=path.id, topic=path.subject.name, questions=json.dumps(questions), answers=json.dumps(answers), score=score, total_marks=len(questions)))
            db.session.commit()
            flash(f"Knowledge check recorded: {score:.1f}%.", "success")
            return redirect(url_for("learning_path", path_id=path.id))
        return render_template("learning_assessment.html", student=current_user.student_profile, path=path, questions=questions)

    @app.route("/attendance")
    @role_required("STUDENT")
    def attendance():
        student = current_user.student_profile
        return render_template("attendance.html", student=student, risk=risk_model.predict(student))

    @app.route("/ai-assistant", methods=["GET", "POST"])
    @app.route("/student/ai-assistant", methods=["GET", "POST"])
    @role_required("STUDENT")
    def ai_assistant():
        student = current_user.student_profile
        if request.method == "POST":
            question = request.form.get("question", "").strip()
            if question:
                history = ChatHistory.query.filter_by(student_id=student.id).order_by(ChatHistory.created_at.asc()).limit(6).all()
                answer = ask_assistant(question, student, app.config["LLM_API_KEY"], app.config["LLM_MODEL"], app.config["LLM_BASE_URL"], history=history)
                db.session.add(ChatHistory(student_id=student.id, question=question, answer=answer))
                db.session.commit()
                return redirect(url_for("ai_assistant"))
            flash("Ask a question so CampusMind can help.", "warning")
        history = ChatHistory.query.filter_by(student_id=student.id).order_by(ChatHistory.created_at.desc()).limit(12).all()
        return render_template("ai_assistant.html", history=list(reversed(history)), student=student)

    @app.route("/study-plan", methods=["GET", "POST"])
    @app.route("/student/study-plan", methods=["GET", "POST"])
    @role_required("STUDENT")
    def study_plan():
        student = current_user.student_profile
        if request.method == "POST":
            StudyPlanTask.query.filter_by(student_id=student.id).delete(synchronize_session=False)
            for task in build_personalized_plan(student):
                db.session.add(StudyPlanTask(student_id=student.id, **task))
            db.session.commit()
            flash("Your personalized seven-day plan is ready.", "success")
            return redirect(url_for("study_plan"))
        tasks = StudyPlanTask.query.filter_by(student_id=student.id).order_by(StudyPlanTask.day_number.asc()).all()
        completed_tasks = sum(task.is_completed for task in tasks)
        return render_template("study_plan.html", student=student, tasks=tasks, completed_tasks=completed_tasks, total_tasks=len(tasks))

    @app.route("/student/study-plan/tasks/<int:task_id>/complete", methods=["POST"])
    @role_required("STUDENT")
    def complete_study_plan_task(task_id):
        task = StudyPlanTask.query.filter_by(id=task_id, student_id=current_user.student_profile.id).first_or_404()
        payload = request.get_json(silent=True) or {}
        task.is_completed = bool(payload.get("completed", not task.is_completed))
        db.session.commit()
        completed = StudyPlanTask.query.filter_by(student_id=current_user.student_profile.id, is_completed=True).count()
        total = StudyPlanTask.query.filter_by(student_id=current_user.student_profile.id).count()
        return jsonify({"task_id": task.id, "completed": task.is_completed, "completed_tasks": completed, "total_tasks": total})

    @app.route("/career-twin")
    @app.route("/student/career-twin")
    @role_required("STUDENT")
    def career_twin():
        student = current_user.student_profile
        selected_career = request.args.get("career")
        twin = build_career_twin(student, selected_career)
        return render_template("career_twin.html", student=student, twin=twin, career_options=CAREER_REQUIREMENTS)

    def interview_for_student(interview_id):
        return MockInterview.query.filter_by(id=interview_id, student_id=current_user.student_profile.id).first_or_404()

    def interview_report(interview):
        report = json.loads(interview.report_data or "{}")
        report["improvement_plan"] = generate_improvement_plan(report, interview.target_role)
        return report

    @app.route("/student/mock-interview", methods=["GET", "POST"])
    @role_required("STUDENT")
    def mock_interview():
        student = current_user.student_profile
        if request.method == "POST":
            action = request.form.get("action", "start")
            if action == "start":
                role = (request.form.get("target_role") or "").strip()
                custom_role = (request.form.get("custom_role") or "").strip()
                if role == "Custom Role":
                    role = custom_role
                interview_type = request.form.get("interview_type", "Mixed")
                difficulty = request.form.get("difficulty", "Mixed")
                mode = request.form.get("mode", "PRACTICE")
                language = request.form.get("programming_language", "None")
                try:
                    total_questions = int(request.form.get("number_questions", "5"))
                    duration = int(request.form.get("duration", "20"))
                except (TypeError, ValueError):
                    flash("Choose a valid question count and interview duration.", "warning")
                    return redirect(url_for("mock_interview"))
                if request.form.get("number_questions") == "Custom":
                    try:
                        total_questions = int(request.form.get("custom_questions", "0"))
                    except (TypeError, ValueError):
                        total_questions = 0
                if not role or len(role) > 160 or interview_type not in INTERVIEW_TYPES or difficulty not in INTERVIEW_DIFFICULTIES or mode not in INTERVIEW_MODES or language not in INTERVIEW_LANGUAGES or total_questions not in set(QUESTION_COUNTS) and not 1 <= total_questions <= 30 or duration not in INTERVIEW_DURATIONS:
                    flash("Check the interview settings and try again.", "warning")
                    return redirect(url_for("mock_interview"))
                context = profile_context(student, role, language)
                first = generate_interview_question(role, interview_type, difficulty, language, context, adaptive=True)
                interview = MockInterview(student_id=student.id, target_role=role, interview_type=interview_type, difficulty=difficulty, mode=mode, programming_language=language, total_questions=total_questions, duration=duration, instant_feedback=mode == "PRACTICE", adaptive=request.form.get("adaptive") == "on")
                db.session.add(interview)
                db.session.flush()
                db.session.add(InterviewQuestion(interview_id=interview.id, question_text=first["text"], category=first["category"], difficulty=difficulty, question_order=1))
                db.session.commit()
                return redirect(url_for("mock_interview", interview_id=interview.id))

            interview = interview_for_student(request.form.get("interview_id", type=int))
            if interview.status != "IN_PROGRESS":
                return redirect(url_for("mock_interview", interview_id=interview.id))
            if action == "end":
                report = generate_interview_report(interview.questions)
                interview.overall_score = report["overall_score"]
                interview.report_data = json.dumps(report)
                interview.status = "COMPLETED"
                interview.completed_at = datetime.now(timezone.utc)
                db.session.commit()
                return redirect(url_for("mock_interview", interview_id=interview.id))
            current = next((item for item in interview.questions if not item.student_answer), None)
            if current is None:
                return redirect(url_for("mock_interview", interview_id=interview.id))
            answer = (request.form.get("answer") or "").strip()
            if action != "skip" and not answer:
                flash("Write or dictate an answer before submitting.", "warning")
                return redirect(url_for("mock_interview", interview_id=interview.id))
            context = profile_context(student, interview.target_role, interview.programming_language)
            analysis = analyze_answer(current.question_text, answer, current.category, interview.target_role, app.config["LLM_API_KEY"], app.config["LLM_MODEL"], app.config["LLM_BASE_URL"])
            current.student_answer = answer or "Skipped"
            current.relevance_score = analysis["relevance"]
            current.technical_score = analysis["technical_accuracy"]
            current.completeness_score = analysis["completeness"]
            current.clarity_score = analysis["clarity"]
            current.feedback = analysis["feedback"]
            current.improvement_areas = json.dumps(analysis["improvement_areas"])
            current.evaluated_data = json.dumps(analysis)
            answered = [item.student_answer for item in interview.questions if item.student_answer]
            if len(interview.questions) >= interview.total_questions:
                report = generate_interview_report(interview.questions)
                interview.overall_score = report["overall_score"]
                interview.report_data = json.dumps(report)
                interview.status = "COMPLETED"
                interview.completed_at = datetime.now(timezone.utc)
            else:
                next_question = generate_interview_question(interview.target_role, interview.interview_type, interview.difficulty, interview.programming_language, context, [item.question_text for item in interview.questions], answered, interview.adaptive)
                db.session.add(InterviewQuestion(interview_id=interview.id, question_text=next_question["text"], category=next_question["category"], difficulty=interview.difficulty, question_order=len(interview.questions) + 1, is_follow_up=next_question["category"] == "Adaptive Follow-up"))
            db.session.commit()
            return redirect(url_for("mock_interview", interview_id=interview.id))

        interview_id = request.args.get("interview_id", type=int)
        interview = interview_for_student(interview_id) if interview_id else None
        if interview and interview.status == "COMPLETED":
            return render_template("mock_interview_report.html", student=student, interview=interview, report=interview_report(interview))
        if interview and interview.status == "IN_PROGRESS":
            current = next((item for item in interview.questions if not item.student_answer), interview.questions[-1])
            answered_count = sum(bool(item.student_answer) for item in interview.questions)
            return render_template("mock_interview.html", student=student, interview=interview, current=current, answered_count=answered_count, feedback=next((item for item in reversed(interview.questions) if item.student_answer), None))
        return render_template("mock_interview_setup.html", student=student, roles=INTERVIEW_ROLES, interview_types=INTERVIEW_TYPES, difficulties=INTERVIEW_DIFFICULTIES, modes=INTERVIEW_MODES, languages=INTERVIEW_LANGUAGES, durations=INTERVIEW_DURATIONS, question_counts=QUESTION_COUNTS)

    @app.route("/student/mock-interview/history")
    @role_required("STUDENT")
    def mock_interview_history():
        interviews = MockInterview.query.filter_by(student_id=current_user.student_profile.id).order_by(MockInterview.created_at.desc()).all()
        return render_template("mock_interview_history.html", student=current_user.student_profile, interviews=interviews)

    @app.route("/student/mock-interview/<int:interview_id>/delete", methods=["POST"])
    @role_required("STUDENT")
    def delete_mock_interview(interview_id):
        interview = interview_for_student(interview_id)
        db.session.delete(interview)
        db.session.commit()
        return redirect(url_for("mock_interview_history"))

    @app.route("/student/feedback")
    @role_required("STUDENT")
    def student_feedback():
        feedback = StudentFeedback.query.filter_by(student_id=current_user.student_profile.id, status="FINALIZED").order_by(StudentFeedback.updated_at.desc()).all()
        return render_template("student_feedback.html", feedback=feedback)

    def owned_evaluator_assignment(assignment_id):
        assignment = EvaluatorAssignment.query.filter_by(id=assignment_id, created_by=current_user.faculty_profile.id).first()
        if assignment is None:
            abort(404)
        return assignment

    @app.route("/student/assignments")
    @role_required("STUDENT")
    def student_assignments():
        student = current_user.student_profile
        assignments = EvaluatorAssignment.query.filter_by(
            course_branch=student.department.code,
            section=student.section,
        ).order_by(EvaluatorAssignment.deadline.asc()).all()
        submissions = {item.assignment_id: item for item in AssignmentSubmission.query.filter_by(student_id=student.id).all()}
        return render_template("student_assignments.html", student=student, assignments=assignments, submissions=submissions)

    @app.route("/student/assignments/<int:assignment_id>", methods=["GET", "POST"])
    @role_required("STUDENT")
    def submit_assignment(assignment_id):
        student = current_user.student_profile
        assignment = EvaluatorAssignment.query.filter_by(
            id=assignment_id,
            course_branch=student.department.code,
            section=student.section,
        ).first_or_404()
        submission = AssignmentSubmission.query.filter_by(assignment_id=assignment.id, student_id=student.id).first()
        if request.method == "POST":
            if assignment.deadline < datetime.now(timezone.utc).replace(tzinfo=None):
                flash("This assignment deadline has passed.", "warning")
                return redirect(url_for("student_assignments"))
            try:
                file_text, original_filename = extract_submission_text(request.files.get("submission_file"))
            except ValueError as error:
                flash(str(error), "warning")
                return redirect(url_for("submit_assignment", assignment_id=assignment.id))
            text = (request.form.get("submission_text") or "").strip()
            combined = "\n\n".join(value for value in (text, file_text) if value).strip()
            if not combined:
                flash("Add text or upload a readable file before submitting.", "warning")
                return redirect(url_for("submit_assignment", assignment_id=assignment.id))
            if submission is None:
                submission = AssignmentSubmission(assignment_id=assignment.id, student_id=student.id)
                db.session.add(submission)
            submission.submission_text = combined[:100000]
            submission.original_filename = secure_filename(original_filename) if original_filename else None
            submission.status = "SUBMITTED"
            db.session.commit()
            flash("Assignment submitted. Faculty review is required before any grade is official.", "success")
            return redirect(url_for("student_assignments"))
        latest = submission.evaluations[-1] if submission and submission.evaluations else None
        return render_template("student_assignment_submit.html", student=student, assignment=assignment, submission=submission, evaluation=latest)

    @app.route("/faculty/assignment-evaluator", methods=["GET", "POST"])
    @role_required("FACULTY")
    def assignment_evaluator():
        faculty = current_user.faculty_profile
        subjects = faculty_subjects(faculty)
        if request.method == "POST":
            try:
                subject_id = int(request.form.get("subject_id"))
                subject = db.session.get(Subject, subject_id)
                if not faculty_can_access_subject(faculty, subject):
                    subject = None
                max_marks = int(request.form.get("max_marks", "0"))
                deadline = datetime.fromisoformat(request.form.get("deadline", ""))
                rubric = json.loads(request.form.get("rubric_json", "[]"))
            except (TypeError, ValueError, json.JSONDecodeError):
                subject = None
                rubric = []
                max_marks = 0
                deadline = None

            if not subject:
                flash("Select a valid subject before creating the assignment.", "warning")
                return render_template("assignment_evaluator.html", subjects=subjects, assignments=EvaluatorAssignment.query.filter_by(created_by=faculty.id).order_by(EvaluatorAssignment.created_at.desc()).all())

            generated = build_assignment_prompt(
                subject_name=subject.name,
                unit_topic=(request.form.get("unit_topic") or "core concepts").strip(),
                assignment_type=(request.form.get("assignment_type") or "Theory").strip(),
                difficulty=(request.form.get("difficulty") or "Intermediate").strip(),
                max_marks=max_marks,
                programming_language=(request.form.get("programming_language") or "None").strip(),
                title=(request.form.get("title") or "Assignment").strip(),
            )
            if not request.form.get("description", "").strip():
                request.form = request.form.copy()
                request.form["description"] = generated["description"]
            if not request.form.get("instructions", "").strip():
                request.form = request.form.copy()
                request.form["instructions"] = generated["instructions"]
            if not request.form.get("reference_answer", "").strip():
                request.form = request.form.copy()
                request.form["reference_answer"] = generated["reference_answer"]
            if not rubric:
                rubric = generated["rubric"]
            total_weight = sum(float(item.get("weight", 0)) for item in rubric if item.get("name"))
            if not request.form.get("title", "").strip() or max_marks <= 0 or deadline is None or not rubric or abs(total_weight - 100) > 0.01:
                flash("Enter valid assignment details and rubric weights totaling exactly 100%.", "warning")
            else:
                assignment = EvaluatorAssignment(title=request.form["title"].strip()[:180], subject_id=subject.id, course_branch=(request.form.get("course_branch") or "").strip()[:120], section=(request.form.get("section") or "A").strip()[:20], unit_topic=(request.form.get("unit_topic") or "").strip()[:180], description=(request.form.get("description") or generated["description"]).strip(), instructions=(request.form.get("instructions") or generated["instructions"]).strip(), reference_answer=(request.form.get("reference_answer") or generated["reference_answer"]).strip(), max_marks=max_marks, deadline=deadline, difficulty=request.form.get("difficulty", "Intermediate"), assignment_type=request.form.get("assignment_type", "Theory"), programming_language=request.form.get("programming_language", "None"), created_by=faculty.id)
                db.session.add(assignment)
                db.session.flush()
                for item in rubric:
                    db.session.add(RubricCriterion(assignment_id=assignment.id, name=str(item["name"])[:120], description=str(item.get("description", ""))[:500], weight=float(item["weight"]) / 100 * max_marks))
                db.session.commit()
                flash("Assignment and rubric created.", "success")
                return redirect(url_for("assignment_evaluator"))
        assignments = EvaluatorAssignment.query.filter_by(created_by=faculty.id).order_by(EvaluatorAssignment.created_at.desc()).all()
        return render_template("assignment_evaluator.html", subjects=subjects, assignments=assignments)

    @app.route("/faculty/assignment-evaluator/<int:assignment_id>/evaluate/<int:submission_id>", methods=["GET", "POST"])
    @role_required("FACULTY")
    def evaluate_assignment_submission(assignment_id, submission_id):
        assignment = owned_evaluator_assignment(assignment_id)
        submission = AssignmentSubmission.query.filter_by(id=submission_id, assignment_id=assignment.id).first_or_404()
        if request.method == "POST":
            action = request.form.get("action", "evaluate")
            if action == "evaluate":
                result = evaluate_submission(assignment, submission.submission_text, assignment.criteria, app.config["LLM_API_KEY"], app.config["LLM_MODEL"], app.config["LLM_BASE_URL"])
                version = len(submission.evaluations) + 1
                evaluation = AssignmentEvaluation(submission_id=submission.id, ai_score=result["overall_score"], ai_feedback=json.dumps(result), status="AI_EVALUATED", evaluation_version=version)
                db.session.add(evaluation)
                db.session.flush()
                for item in result["criteria"]:
                    db.session.add(CriterionEvaluation(evaluation_id=evaluation.id, criterion_id=item["criterion_id"], suggested_marks=item["suggested_marks"], evidence=item["evidence"], feedback=item["feedback"], improvement=item["improvement"]))
                submission.status = "AI_EVALUATED"
                db.session.commit()
                flash("Evaluation generated. Faculty review is still required.", "success")
            elif action == "finalize":
                evaluation = submission.evaluations[-1] if submission.evaluations else None
                if evaluation is None:
                    flash("Generate an evaluation before finalizing.", "warning")
                else:
                    for item in evaluation.criteria:
                        raw = request.form.get(f"final_{item.id}", "")
                        try:
                            item.final_marks = max(0, min(float(raw), item.criterion.weight)) if raw else item.suggested_marks
                        except ValueError:
                            item.final_marks = item.suggested_marks
                    evaluation.final_score = round(sum(item.final_marks or 0 for item in evaluation.criteria), 1)
                    evaluation.faculty_feedback = (request.form.get("faculty_feedback") or "").strip()[:5000]
                    evaluation.finalized_by = current_user.faculty_profile.id
                    evaluation.finalized_at = datetime.now(timezone.utc)
                    evaluation.status = "FACULTY_REVIEWED"
                    submission.status = "FACULTY_REVIEWED"
                    db.session.commit()
                    flash("Evaluation finalized as the official faculty-reviewed result.", "success")
            return redirect(url_for("evaluate_assignment_submission", assignment_id=assignment.id, submission_id=submission.id))
        evaluation = submission.evaluations[-1] if submission.evaluations else None
        return render_template("assignment_review.html", assignment=assignment, submission=submission, evaluation=evaluation)

    @app.route("/faculty/assignment-evaluator/dashboard")
    @role_required("FACULTY")
    def assignment_evaluator_dashboard():
        assignments = EvaluatorAssignment.query.filter_by(created_by=current_user.faculty_profile.id).all()
        submissions = [item for assignment in assignments for item in assignment.submissions]
        evaluations = [item.evaluations[-1] for item in submissions if item.evaluations]
        insight = class_insight(evaluations)
        analytics = build_assignment_analytics(assignments, submissions)
        return render_template("assignment_evaluator_dashboard.html", assignments=assignments, submissions=submissions, evaluations=evaluations, insight=insight, analytics=analytics)

    @app.route("/faculty")
    @app.route("/faculty/dashboard")
    @role_required("FACULTY")
    def faculty_dashboard():
        faculty = current_user.faculty_profile
        department = faculty.department
        students = Student.query.order_by(Student.student_id).all()
        students.sort(key=lambda student: student.average_grade)
        selected_year = request.args.get("year", type=int)
        selected_section = request.args.get("section", "")
        selected_subject = request.args.get("subject", type=int)
        selected_risk = request.args.get("risk", "")
        rows = []
        for student in students:
            risk = risk_model.predict(student)
            subject_match = not selected_subject or any(mark.subject_id == selected_subject for mark in student.marks) or any(item.subject_id == selected_subject for item in student.attendances)
            if selected_year and student.year != selected_year:
                continue
            if selected_section and student.section != selected_section:
                continue
            if not subject_match or (selected_risk and risk["level"] != selected_risk):
                continue
            rows.append({"student": student, "risk": risk, "trend": performance_trend(student)})
        average_attendance = round(sum(row["student"].attendance for row in rows) / len(rows), 1) if rows else 0
        average_marks = round(sum(row["student"].average_grade for row in rows) / len(rows), 1) if rows else 0
        risk_counts = {level: sum(row["risk"]["level"] == level for row in rows) for level in ("LOW", "MEDIUM", "HIGH")}
        attention = [row for row in rows if row["risk"]["level"] in {"MEDIUM", "HIGH"}]
        workload = build_faculty_workload(faculty)
        return render_template("faculty_dashboard.html", rows=rows, attention=attention, total_students=len(students), result_count=len(rows), average_attendance=average_attendance, average_marks=average_marks, risk_counts=risk_counts, department=department, years=sorted({student.year for student in students}), sections=sorted({student.section for student in students}), subjects=Subject.query.order_by(Subject.code).all(), selected_year=selected_year, selected_section=selected_section, selected_subject=selected_subject, selected_risk=selected_risk, today=date.today(), workload=workload)

    @app.route("/faculty/attendance", methods=["GET", "POST"])
    @role_required("FACULTY")
    def faculty_attendance():
        faculty = current_user.faculty_profile
        department = faculty.department
        selected_date_raw = request.values.get("attendance_date") or request.args.get("date") or date.today().isoformat()
        try:
            selected_date = date.fromisoformat(selected_date_raw)
        except ValueError:
            selected_date = date.today()
        selected_day = DAYS[selected_date.weekday()] if selected_date.weekday() < len(DAYS) else None
        timetable_entries = Timetable.query.filter_by(faculty_id=faculty.id).order_by(Timetable.day, Timetable.time_slot).all()
        if selected_day:
            timetable_entries = [entry for entry in timetable_entries if entry.day == selected_day]
        selected_entry_id = request.values.get("class_id", type=int)
        selected_entry = next((entry for entry in timetable_entries if entry.id == selected_entry_id), None)
        if selected_entry is None and timetable_entries:
            selected_entry = timetable_entries[0]
        if selected_date > date.today():
            selected_entry = None
        if request.method == "POST":
            selected_entry_id = request.form.get("class_id", type=int)
            selected_entry = db.session.get(Timetable, selected_entry_id) if selected_entry_id else None
            if selected_entry is None or selected_entry.faculty_id != faculty.id:
                flash("No valid timetable assignment found for this faculty, date, branch, section and period.", "danger")
                return redirect(url_for("faculty_attendance", attendance_date=selected_date.isoformat()))
            if selected_date > date.today():
                flash("Attendance cannot be marked for a future date.", "warning")
                return redirect(url_for("faculty_attendance", attendance_date=selected_date.isoformat(), class_id=selected_entry.id))
            valid, timetable_result = validate_attendance_against_timetable(
                faculty_id=faculty.id,
                attendance_date=selected_date.isoformat(),
                time_slot=selected_entry.time_slot,
                subject_id=selected_entry.subject_id,
                branch=selected_entry.branch,
                section=selected_entry.section,
            )
            if not valid:
                flash(str(timetable_result), "warning")
                return redirect(url_for("faculty_attendance", attendance_date=selected_date.isoformat(), class_id=selected_entry.id))
            branch_department = Department.query.filter_by(code=selected_entry.branch).first()
            students = []
            if branch_department is not None:
                students = Student.query.filter_by(department_id=branch_department.id, section=selected_entry.section).order_by(Student.student_id).all()
            if not students:
                flash("No students are assigned to the selected class section.", "warning")
                return redirect(url_for("faculty_attendance", attendance_date=selected_date.isoformat(), class_id=selected_entry.id))
            saved_records = []
            present_count = 0
            absent_count = 0
            for student in students:
                attendance_choice = request.form.get(f"student_{student.id}")
                if attendance_choice not in {"present", "absent"}:
                    flash("Select Present or Absent for every student before saving attendance.", "warning")
                    return redirect(url_for("faculty_attendance", attendance_date=selected_date.isoformat(), class_id=selected_entry.id))
                present = attendance_choice == "present"
                record = Attendance.query.filter_by(student_id=student.id, subject_id=selected_entry.subject_id, attendance_date=selected_date).first()
                if record is None:
                    record = Attendance(student_id=student.id, subject_id=selected_entry.subject_id, attendance_date=selected_date, present=present)
                    db.session.add(record)
                    db.session.flush()
                else:
                    record.present = present
                saved_records.append(record)
                if present:
                    present_count += 1
                else:
                    absent_count += 1
            db.session.commit()
            notification_summary = {"sent": 0, "failed": 0, "invalid": 0, "already": 0, "demo": 0}
            for record in saved_records:
                if record.present:
                    continue
                existing = AttendanceNotification.query.filter_by(student_id=record.student_id, attendance_id=record.id).first()
                if existing is not None:
                    notification_summary["already"] += 1
                    continue
                student = record.student
                parent_name = (student.parent_name or "Parent/Guardian").strip() or "Parent/Guardian"
                mobile = validate_mobile(student.parent_mobile)
                if not mobile:
                    notification = AttendanceNotification(
                        student_id=student.id,
                        attendance_id=record.id,
                        parent_name=parent_name,
                        parent_mobile=(student.parent_mobile or ""),
                        message=build_absence_message(student.user.name, selected_entry.subject_record.name if selected_entry.subject_record else selected_entry.subject, selected_date.isoformat(), selected_entry.time_slot),
                        provider=current_app.config.get("SMS_PROVIDER", "msg91"),
                        status="INVALID_NUMBER",
                        error_message="Parent number invalid",
                    )
                    db.session.add(notification)
                    notification_summary["invalid"] += 1
                    continue
                message = build_absence_message(student.user.name, selected_entry.subject_record.name if selected_entry.subject_record else selected_entry.subject, selected_date.isoformat(), selected_entry.time_slot)
                result = send_sms(
                    to_mobile=mobile,
                    message=message,
                    provider=current_app.config.get("SMS_PROVIDER", "msg91"),
                    mode=current_app.config.get("SMS_MODE", "demo"),
                )
                notification = AttendanceNotification(
                    student_id=student.id,
                    attendance_id=record.id,
                    parent_name=parent_name,
                    parent_mobile=mobile,
                    message=message,
                    provider=result.get("provider", current_app.config.get("SMS_PROVIDER", "msg91")),
                    status=result.get("status", "FAILED"),
                    provider_message_id=result.get("provider_message_id"),
                    error_message=result.get("message") if not result.get("success") else None,
                )
                if result.get("success"):
                    notification.sent_at = datetime.now(timezone.utc)
                db.session.add(notification)
                if result.get("status") == "DEMO":
                    notification_summary["demo"] += 1
                elif result.get("status") == "SENT":
                    notification_summary["sent"] += 1
                elif result.get("status") == "INVALID_NUMBER":
                    notification_summary["invalid"] += 1
                else:
                    notification_summary["failed"] += 1
            db.session.commit()
            if current_app.config.get("SMS_MODE", "demo").lower() == "demo":
                flash(
                    f"Attendance saved successfully. Present: {present_count}. Absent: {absent_count}. Parent notifications: 🧪 {notification_summary['demo']} demo notifications generated, ❌ {notification_summary['failed']} failed, ⚠ {notification_summary['invalid']} invalid, 🔁 {notification_summary['already']} already notified",
                    "success",
                )
            else:
                flash(
                    f"Attendance saved successfully. Present: {present_count}. Absent: {absent_count}. Parent notifications: ✅ {notification_summary['sent']} sent, ❌ {notification_summary['failed']} failed, ⚠ {notification_summary['invalid']} invalid, 🔁 {notification_summary['already']} already notified",
                    "success",
                )
            return redirect(url_for("faculty_attendance", attendance_date=selected_date.isoformat(), class_id=selected_entry.id))
        current_class = None
        if selected_date == date.today():
            now_minutes = datetime.now().hour * 60 + datetime.now().minute
            for entry in timetable_entries:
                start = entry.time_slot.split("-")[0]
                end = entry.time_slot.split("-")[1]
                start_minutes = int(start[:2]) * 60 + int(start[3:])
                end_minutes = int(end[:2]) * 60 + int(end[3:])
                if start_minutes <= now_minutes < end_minutes:
                    current_class = entry
                    break
        available_students = []
        if selected_entry is not None:
            branch_department = Department.query.filter_by(code=selected_entry.branch).first()
            if branch_department is not None:
                available_students = Student.query.filter_by(department_id=branch_department.id, section=selected_entry.section).order_by(Student.student_id).all()
        attendance = {}
        if selected_entry is not None:
            for student in available_students:
                attendance[student.id] = Attendance.query.filter_by(student_id=student.id, subject_id=selected_entry.subject_id, attendance_date=selected_date).first()
        return render_template(
            "faculty_attendance.html",
            department=department,
            faculty=faculty,
            timetable_entries=timetable_entries,
            selected_date=selected_date,
            selected_entry=selected_entry,
            current_class=current_class,
            students=available_students,
            attendance=attendance,
            today=date.today(),
        )

    @app.route("/faculty/student-feedback")
    @role_required("FACULTY")
    def faculty_student_feedback():
        faculty = current_user.faculty_profile
        students = Student.query.order_by(Student.student_id).all()
        subjects = faculty_subjects(faculty)
        return render_template("faculty_student_feedback.html", students=students, subjects=subjects, feedback_types=FEEDBACK_TYPES, tones=FEEDBACK_TONES, lengths=FEEDBACK_LENGTHS)

    @app.route("/faculty/student-feedback/students")
    @role_required("FACULTY")
    def faculty_feedback_students():
        query = (request.args.get("q") or "").strip().lower()
        students = Student.query.filter_by(
            department_id=current_user.faculty_profile.department_id
        ).order_by(Student.student_id).all()
        if query:
            students = [student for student in students if query in student.student_id.lower() or query in student.user.name.lower()]
        return jsonify([{"id": student.id, "name": student.user.name, "student_id": student.student_id, "section": student.section, "department": student.department.name} for student in students[:30]])

    def faculty_feedback_student(student_id):
        student = Student.query.get_or_404(student_id)
        if current_user.role.upper() == "FACULTY":
            if not current_user.faculty_profile:
                abort(403)
            if student.department_id != current_user.faculty_profile.department_id:
                abort(403)
        return student

    @app.route("/faculty/student-feedback/generate", methods=["POST"])
    @role_required("FACULTY")
    def generate_faculty_feedback():
        payload = request.get_json(silent=True) or {}
        student = faculty_feedback_student(payload.get("student_id"))
        feedback_type = payload.get("feedback_type", "General Academic Feedback")
        tone = payload.get("tone", "Professional")
        length = payload.get("length", "Medium")
        if feedback_type not in FEEDBACK_TYPES or tone not in FEEDBACK_TONES or length not in FEEDBACK_LENGTHS:
            return jsonify({"error": "Invalid feedback settings."}), 400
        subject_id = payload.get("subject_id")
        subject = db.session.get(Subject, subject_id) if subject_id else None
        if subject_id and not faculty_can_access_subject(current_user.faculty_profile, subject):
            return jsonify({"error": "You cannot use that subject."}), 403
        if subject:
            trend = marks_performance_trend([mark for mark in student.marks if mark.subject_id == subject.id])
        else:
            trend = performance_trend(student)
        snapshot = build_feedback_snapshot(student, subject=subject, risk=risk_model.predict(student), trend=trend)
        result = generate_student_feedback(student, snapshot, feedback_type, tone, length, app.config["LLM_API_KEY"], app.config["LLM_MODEL"], app.config["LLM_BASE_URL"])
        result.update({"student": {"id": student.id, "name": student.user.name, "student_id": student.student_id}, "snapshot": snapshot, "feedback_type": feedback_type, "tone": tone, "length": length, "subject_id": subject.id if subject else None, "subject_name": subject.name if subject else None})
        return jsonify(result)

    @app.route("/faculty/student-feedback/save", methods=["POST"])
    @role_required("FACULTY")
    def save_faculty_feedback():
        payload = request.get_json(silent=True) or {}
        feedback_id = payload.get("id")
        feedback = StudentFeedback.query.filter_by(id=feedback_id, faculty_id=current_user.faculty_profile.id).first() if feedback_id else None
        student = faculty_feedback_student(payload.get("student_id")) if not feedback else feedback.student
        if feedback is None:
            feedback = StudentFeedback(student_id=student.id, faculty_id=current_user.faculty_profile.id)
            db.session.add(feedback)
        subject_id = payload.get("subject_id")
        subject = db.session.get(Subject, subject_id) if subject_id else None
        if subject_id and not faculty_can_access_subject(current_user.faculty_profile, subject):
            return jsonify({"error": "You cannot use that subject."}), 403
        feedback.subject = subject
        feedback.feedback_type = payload.get("feedback_type", "General Academic Feedback")
        feedback.tone = payload.get("tone", "Professional")
        feedback.length = payload.get("length", "Medium")
        feedback.strengths = "\n".join(payload.get("strengths") or [])
        feedback.improvement_areas = "\n".join(payload.get("improvement_areas") or [])
        feedback.recommendations = "\n".join(payload.get("recommendations") or [])
        feedback.feedback_text = (payload.get("feedback_text") or "").strip()
        if not feedback.feedback_text:
            return jsonify({"error": "Feedback text is required."}), 400
        feedback.status = "REVIEWED" if feedback_id else "DRAFT"
        db.session.commit()
        return jsonify({"id": feedback.id, "status": feedback.status})

    @app.route("/faculty/student-feedback/history")
    @role_required("FACULTY")
    def faculty_feedback_history():
        records = StudentFeedback.query.filter_by(faculty_id=current_user.faculty_profile.id).order_by(StudentFeedback.updated_at.desc()).all()
        return render_template("faculty_feedback_history.html", records=records)

    @app.route("/faculty/student-feedback/<int:feedback_id>")
    @role_required("FACULTY")
    def view_faculty_feedback(feedback_id):
        feedback = StudentFeedback.query.filter_by(id=feedback_id, faculty_id=current_user.faculty_profile.id).first_or_404()
        return render_template("faculty_feedback_view.html", feedback=feedback)

    @app.route("/faculty/student-feedback/<int:feedback_id>/edit", methods=["POST"])
    @role_required("FACULTY")
    def edit_faculty_feedback(feedback_id):
        feedback = StudentFeedback.query.filter_by(id=feedback_id, faculty_id=current_user.faculty_profile.id).first_or_404()
        payload = request.get_json(silent=True) or {}
        feedback.feedback_text = (payload.get("feedback_text") or feedback.feedback_text).strip()
        feedback.status = "REVIEWED"
        db.session.commit()
        return jsonify({"id": feedback.id, "status": feedback.status})

    @app.route("/faculty/student-feedback/<int:feedback_id>/finalize", methods=["POST"])
    @role_required("FACULTY")
    def finalize_faculty_feedback(feedback_id):
        feedback = StudentFeedback.query.filter_by(id=feedback_id, faculty_id=current_user.faculty_profile.id).first_or_404()
        if not feedback.feedback_text.strip():
            return jsonify({"error": "Feedback text is required before finalizing."}), 400
        feedback.status = "FINALIZED"
        db.session.commit()
        return jsonify({"id": feedback.id, "status": feedback.status})

    @app.route("/faculty/student-feedback/<int:feedback_id>/delete", methods=["POST"])
    @role_required("FACULTY")
    def delete_faculty_feedback(feedback_id):
        feedback = StudentFeedback.query.filter_by(id=feedback_id, faculty_id=current_user.faculty_profile.id).first_or_404()
        db.session.delete(feedback)
        db.session.commit()
        return jsonify({"deleted": True})

    def paper_subjects():
        if current_user.role.upper() == "ADMIN":
            return Subject.query.order_by(Subject.code).all()
        return faculty_subjects(current_user.faculty_profile)

    def accessible_paper(paper_id):
        paper = QuestionPaper.query.get_or_404(paper_id)
        if current_user.role.upper() == "ADMIN":
            return paper
        faculty_id = current_user.faculty_profile.id
        if paper.created_by != faculty_id and paper.created_by_user_id != current_user.id:
            abort(403)
        return paper

    def paper_configuration(payload):
        try:
            total_marks = int(payload.get("total_marks") or 0)
            number_questions = int(payload.get("number_questions") or 0)
        except (TypeError, ValueError):
            raise ValueError("Total marks and number of questions must be whole numbers.")
        if not 1 <= number_questions <= 100:
            raise ValueError("Number of questions must be between 1 and 100.")
        if total_marks <= 0:
            raise ValueError("Total marks must be positive.")
        topics = parse_topics(payload.get("topics"))
        units = parse_units(payload.get("units"))
        if not topics:
            raise ValueError("Enter at least one topic.")
        if not units:
            raise ValueError("Select at least one unit.")
        question_types = payload.get("question_types") or ["Short Answer"]
        if not set(question_types).issubset(QUESTION_TYPES):
            raise ValueError("Invalid question type.")
        distribution = payload.get("marks_distribution") or []
        valid, error = validate_marks_distribution(distribution, total_marks, number_questions)
        if not valid:
            raise ValueError(error)
        return {"subject": (payload.get("subject") or "Custom Subject").strip()[:160], "course_code": (payload.get("course_code") or "").strip()[:40], "exam_type": payload.get("exam_type", "Practice Test"), "duration": payload.get("duration", "2 hours"), "total_marks": total_marks, "number_questions": number_questions, "difficulty": payload.get("difficulty", "Mixed"), "bloom_level": payload.get("bloom_level", "Mixed"), "units": units, "topics": topics, "question_types": question_types, "marks_distribution": distribution, "instructions": (payload.get("instructions") or "Answer all questions where applicable. Draw diagrams wherever necessary.").strip()[:1000]}

    @app.route("/faculty/question-paper-generator")
    @app.route("/faculty/question-papers/<int:paper_id>/edit")
    @role_required("FACULTY", "ADMIN")
    def question_paper_generator(paper_id=None):
        subjects = paper_subjects()
        initial_paper = None
        if paper_id:
            paper = accessible_paper(paper_id)
            if paper.status == "FINALIZED":
                abort(403)
            initial_paper = {"id": paper.id, "configuration": {"subject": paper.subject, "course_code": paper.course_code or "", "exam_type": paper.exam_type, "duration": paper.duration, "total_marks": paper.total_marks, "number_questions": paper.number_questions, "difficulty": paper.difficulty, "bloom_level": paper.bloom_level, "units": parse_units(paper.units), "topics": parse_topics(paper.topics), "question_types": parse_topics(paper.question_types), "marks_distribution": json.loads(paper.marks_distribution or "[]"), "instructions": paper.instructions, "subject_id": paper.subject_id}, "questions": [{"question_text": item.question_text, "section": item.section, "marks": item.marks, "question_type": item.question_type, "unit": item.unit, "topic": item.topic, "difficulty": item.difficulty, "bloom_level": item.bloom_level, "question_order": item.question_order} for item in paper.questions], "analysis": analyze_question_paper([{"question_text": item.question_text, "section": item.section, "marks": item.marks, "question_type": item.question_type, "unit": item.unit, "topic": item.topic, "difficulty": item.difficulty, "bloom_level": item.bloom_level, "question_order": item.question_order} for item in paper.questions], {"topics": parse_topics(paper.topics), "units": parse_units(paper.units), "number_questions": paper.number_questions, "total_marks": paper.total_marks}), "source": "saved_draft"}
        return render_template("question_paper_generator.html", subjects=subjects, exam_types=EXAM_TYPES, durations=DURATIONS, total_marks=TOTAL_MARKS, difficulties=DIFFICULTIES, question_types=QUESTION_TYPES, bloom_levels=BLOOM_LEVELS, initial_paper=initial_paper)

    @app.route("/faculty/question-paper-generator/generate", methods=["POST"])
    @role_required("FACULTY", "ADMIN")
    def generate_question_paper_api():
        try:
            configuration = paper_configuration(request.get_json(silent=True) or {})
            questions, source = generate_question_paper(configuration, app.config["LLM_API_KEY"], app.config["LLM_MODEL"], app.config["LLM_BASE_URL"])
            analysis = analyze_question_paper(questions, configuration)
            return jsonify({"configuration": configuration, "questions": questions, "analysis": analysis, "source": source})
        except (TypeError, ValueError) as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/faculty/question-paper-generator/save", methods=["POST"])
    @role_required("FACULTY", "ADMIN")
    def save_question_paper_api():
        payload = request.get_json(silent=True) or {}
        try:
            configuration = paper_configuration(payload.get("configuration") or payload)
            questions = payload.get("questions") or []
            analysis = analyze_question_paper(questions, configuration)
            if analysis["problems"]:
                return jsonify({"error": "Fix paper quality issues before saving.", "problems": analysis["problems"]}), 400
            is_new = not payload.get("paper_id")
            paper = accessible_paper(payload["paper_id"]) if payload.get("paper_id") else QuestionPaper()
            subject_id = payload.get("subject_id")
            subject = next((item for item in paper_subjects() if item.id == int(subject_id)), None) if subject_id else None
            if subject_id and subject is None:
                abort(403)
            if not paper.id:
                db.session.add(paper)
                paper.created_by_user_id = current_user.id
                paper.created_by = current_user.faculty_profile.id if current_user.role.upper() == "FACULTY" else None
            paper.title = configuration.get("title") or f"{configuration['subject']} - {configuration['exam_type']}"
            paper.subject = configuration["subject"]
            paper.subject_id = subject.id if subject else None
            paper.course_code = configuration["course_code"]
            paper.exam_type = configuration["exam_type"]
            paper.duration = configuration["duration"]
            paper.total_marks = configuration["total_marks"]
            paper.number_questions = configuration["number_questions"]
            paper.difficulty = configuration["difficulty"]
            paper.bloom_level = configuration["bloom_level"]
            paper.units = ", ".join(configuration["units"])
            paper.topics = ", ".join(configuration["topics"])
            paper.question_types = ", ".join(configuration["question_types"])
            paper.marks_distribution = json.dumps(configuration["marks_distribution"])
            paper.instructions = configuration["instructions"]
            paper.status = "DRAFT"
            paper.questions.clear()
            for item in questions:
                paper.questions.append(Question(question_text=item["question_text"].strip(), section=item.get("section", "Section A"), marks=int(item["marks"]), question_type=item.get("question_type", "Short Answer"), unit=item.get("unit", "Data unavailable"), topic=item.get("topic", "Data unavailable"), difficulty=item.get("difficulty", configuration["difficulty"]), bloom_level=item.get("bloom_level", configuration["bloom_level"]), question_order=int(item["question_order"])))
                if is_new:
                    db.session.add(QuestionBank(question_text=item["question_text"].strip(), subject=configuration["subject"], course_code=configuration["course_code"], unit=item.get("unit", "Data unavailable"), topic=item.get("topic", "Data unavailable"), marks=int(item["marks"]), question_type=item.get("question_type", "Short Answer"), difficulty=item.get("difficulty", configuration["difficulty"]), bloom_level=item.get("bloom_level", configuration["bloom_level"]), created_by=current_user.faculty_profile.id if current_user.role.upper() == "FACULTY" else None, created_by_user_id=current_user.id))
            db.session.commit()
            return jsonify({"id": paper.id, "status": paper.status, "url": url_for("view_question_paper", paper_id=paper.id)})
        except (KeyError, TypeError, ValueError) as error:
            db.session.rollback()
            return jsonify({"error": str(error)}), 400

    @app.route("/faculty/question-papers")
    @role_required("FACULTY", "ADMIN")
    def question_papers():
        query = QuestionPaper.query.order_by(QuestionPaper.updated_at.desc())
        if current_user.role.upper() == "FACULTY":
            query = query.filter((QuestionPaper.created_by == current_user.faculty_profile.id) | (QuestionPaper.created_by_user_id == current_user.id))
        return render_template("question_papers.html", papers=query.all())

    @app.route("/faculty/question-papers/<int:paper_id>")
    @role_required("FACULTY", "ADMIN")
    def view_question_paper(paper_id):
        return render_template("question_paper_view.html", paper=accessible_paper(paper_id))

    @app.route("/faculty/question-papers/<int:paper_id>/finalize", methods=["POST"])
    @role_required("FACULTY", "ADMIN")
    def finalize_question_paper(paper_id):
        paper = accessible_paper(paper_id)
        paper.status = "FINALIZED"
        db.session.commit()
        return jsonify({"id": paper.id, "status": paper.status})

    @app.route("/faculty/question-papers/<int:paper_id>/delete", methods=["POST"])
    @role_required("FACULTY", "ADMIN")
    def delete_question_paper(paper_id):
        paper = accessible_paper(paper_id)
        db.session.delete(paper)
        db.session.commit()
        return jsonify({"deleted": True})

    @app.route("/faculty/question-papers/<int:paper_id>/duplicate", methods=["POST"])
    @role_required("FACULTY", "ADMIN")
    def duplicate_question_paper(paper_id):
        original = accessible_paper(paper_id)
        paper = QuestionPaper(title=f"Copy of {original.title}", subject=original.subject, subject_id=original.subject_id, course_code=original.course_code, exam_type=original.exam_type, duration=original.duration, total_marks=original.total_marks, number_questions=original.number_questions, difficulty=original.difficulty, bloom_level=original.bloom_level, units=original.units, topics=original.topics, question_types=original.question_types, marks_distribution=original.marks_distribution, instructions=original.instructions, created_by=current_user.faculty_profile.id if current_user.role.upper() == "FACULTY" else None, created_by_user_id=current_user.id)
        db.session.add(paper)
        db.session.flush()
        for item in original.questions:
            db.session.add(Question(paper_id=paper.id, question_text=item.question_text, section=item.section, marks=item.marks, question_type=item.question_type, unit=item.unit, topic=item.topic, difficulty=item.difficulty, bloom_level=item.bloom_level, question_order=item.question_order))
        db.session.commit()
        return jsonify({"id": paper.id, "url": url_for("view_question_paper", paper_id=paper.id)})

    @app.route("/faculty/question-bank")
    @role_required("FACULTY", "ADMIN")
    def question_bank():
        query = QuestionBank.query.order_by(QuestionBank.created_at.desc())
        if current_user.role.upper() == "FACULTY":
            query = query.filter((QuestionBank.created_by == current_user.faculty_profile.id) | (QuestionBank.created_by_user_id == current_user.id))
        search = (request.args.get("q") or "").strip()
        if search:
            query = query.filter(QuestionBank.question_text.ilike(f"%{search}%"))
        return render_template("question_bank.html", questions=query.all())

    @app.route("/faculty/question-bank/<int:question_id>/delete", methods=["POST"])
    @role_required("FACULTY", "ADMIN")
    def delete_question_bank_item(question_id):
        item = QuestionBank.query.get_or_404(question_id)
        if current_user.role.upper() == "FACULTY" and item.created_by != current_user.faculty_profile.id:
            abort(403)
        db.session.delete(item)
        db.session.commit()
        return jsonify({"deleted": True})

    @app.route("/students/<int:student_id>")
    @role_required("FACULTY", "ADMIN")
    def student_profile(student_id):
        student = Student.query.get_or_404(student_id)
        if current_user.role.upper() == "FACULTY" and current_user.faculty_profile.department_id != student.department_id:
            abort(403)
        return render_template("student_profile.html", student=student, risk=risk_model.predict(student), recommendations=get_recommendations(student), chart=chart_json(student), weak_subjects=subject_averages(student)[:3], trend=performance_trend(student), risk_factors=risk_model.feature_impact(student))

    @app.route("/faculty/students/<int:student_id>/ai-insight", methods=["POST"])
    @role_required("FACULTY", "ADMIN")
    def faculty_ai_insight(student_id):
        student = Student.query.get_or_404(student_id)
        if current_user.role.upper() == "FACULTY" and current_user.faculty_profile.department_id != student.department_id:
            abort(403)
        explanation = explain_risk(student)
        return jsonify({"student": student.user.name, "explanation": explanation["explanation"], "main_factors": explanation["main_factors"], "recommended_actions": explanation["recommended_actions"], "prototype": explanation["prototype"]})

    @app.route("/admin")
    @app.route("/admin/dashboard")
    @role_required("ADMIN")
    def admin_dashboard():
        selected_department = request.args.get("department", type=int)
        selected_year = request.args.get("year", type=int)
        selected_section = request.args.get("section", "")
        selected_risk = request.args.get("risk", "")
        all_students = Student.query.order_by(Student.student_id).all()
        students = all_students
        is_filtered = bool(selected_department or selected_year or selected_section or selected_risk)
        filtered = []
        for student in students:
            risk = risk_model.predict(student)
            if selected_department and student.department_id != selected_department:
                continue
            if selected_year and student.year != selected_year:
                continue
            if selected_section and student.section != selected_section:
                continue
            if selected_risk and risk["level"] != selected_risk:
                continue
            filtered.append(student)
        analytics = build_admin_analytics(filtered)
        alerts = AttendanceNotification.query.join(Student).join(Attendance).order_by(AttendanceNotification.created_at.desc()).all()
        total_alerts = len(alerts)
        sent_alerts = sum(1 for alert in alerts if alert.status in {"SENT", "DEMO"})
        failed_alerts = sum(1 for alert in alerts if alert.status == "FAILED")
        demo_alerts = sum(1 for alert in alerts if alert.status == "DEMO")
        invalid_alerts = sum(1 for alert in alerts if alert.status == "INVALID_NUMBER")
        todays_alerts = sum(1 for alert in alerts if alert.attendance.attendance_date == date.today())
        return render_template("admin_dashboard.html", analytics=analytics, campus_student_count=len(all_students), faculty_count=Faculty.query.count(), department_count=Department.query.count(), departments=Department.query.order_by(Department.name).all(), years=sorted({student.year for student in all_students}), sections=sorted({student.section for student in all_students}), selected_department=selected_department, selected_year=selected_year, selected_section=selected_section, selected_risk=selected_risk, is_filtered=is_filtered, alert_summary={"total": total_alerts, "sent": sent_alerts, "failed": failed_alerts, "demo": demo_alerts, "invalid": invalid_alerts, "today": todays_alerts})

    @app.route("/admin/attendance-notifications")
    @role_required("ADMIN")
    def admin_attendance_notifications():
        selected_date = request.args.get("date")
        selected_branch = request.args.get("branch", "").strip()
        selected_section = request.args.get("section", "").strip()
        selected_faculty = request.args.get("faculty", "").strip()
        selected_subject = request.args.get("subject", "").strip()
        selected_status = request.args.get("status", "").strip()
        query = (AttendanceNotification.query
            .join(Student, AttendanceNotification.student_id == Student.id)
            .join(Attendance, AttendanceNotification.attendance_id == Attendance.id)
            .join(Subject, Attendance.subject_id == Subject.id)
            .join(Department, Student.department_id == Department.id)
            .outerjoin(Faculty, Subject.faculty_id == Faculty.id))
        if selected_date:
            try:
                query = query.filter(Attendance.attendance_date == date.fromisoformat(selected_date))
            except ValueError:
                pass
        if selected_branch:
            query = query.filter(Department.code == selected_branch.upper())
        if selected_section:
            query = query.filter(Student.section == selected_section.upper())
        if selected_faculty:
            query = query.filter(Faculty.id == int(selected_faculty))
        if selected_subject:
            query = query.filter(Attendance.subject_id == int(selected_subject))
        if selected_status:
            query = query.filter(AttendanceNotification.status == selected_status.upper())
        notifications = query.order_by(AttendanceNotification.created_at.desc()).all()
        return render_template("admin_attendance_notifications.html", notifications=notifications, selected={"date": selected_date, "branch": selected_branch, "section": selected_section, "faculty": selected_faculty, "subject": selected_subject, "status": selected_status}, branches=sorted({department.code for department in Department.query.all()}), sections=sorted({student.section for student in Student.query.all()}), faculties=Faculty.query.order_by(Faculty.employee_id).all(), subjects=Subject.query.order_by(Subject.code).all(), statuses=["PENDING", "SENT", "FAILED", "DEMO", "INVALID_NUMBER", "ALREADY_SENT"])

    @app.route("/admin/attendance-notifications/<int:notification_id>/retry", methods=["POST"])
    @role_required("ADMIN")
    def retry_attendance_notification(notification_id):
        notification = AttendanceNotification.query.get_or_404(notification_id)
        student = notification.student
        cleaned_number = validate_mobile(student.parent_mobile)
        if not cleaned_number:
            notification.status = "INVALID_NUMBER"
            notification.error_message = "Parent number invalid"
            notification.sent_at = None
            db.session.commit()
            flash("The parent number is invalid. Update the student profile before retrying.", "warning")
            return redirect(url_for("admin_attendance_notifications"))
        result = send_sms(to_mobile=cleaned_number, message=notification.message, provider=notification.provider, mode=current_app.config.get("SMS_MODE", "demo"))
        notification.provider = result.get("provider", notification.provider)
        notification.status = result.get("status", "FAILED")
        notification.provider_message_id = result.get("provider_message_id")
        notification.error_message = result.get("message") if not result.get("success") else None
        if result.get("success"):
            notification.sent_at = datetime.now(timezone.utc)
        db.session.commit()
        flash(f"Retry completed. Status: {notification.status}", "success")
        return redirect(url_for("admin_attendance_notifications"))

    def command_center_data(students):
        return build_campus_command_center(students, Faculty.query.all(), Department.query.all(), Attendance.query.all(), Mark.query.all(), Assignment.query.all(), RiskPrediction.query.all())

    @app.route("/admin/campus-command-center")
    @role_required("ADMIN")
    def admin_campus_command_center():
        students = Student.query.order_by(Student.student_id).all()
        analytics = command_center_data(students)
        return render_template("admin_campus_command_center.html", analytics=analytics)

    @app.route("/admin/campus-command-center/ask", methods=["POST"])
    @role_required("ADMIN")
    def admin_campus_command_center_ask():
        students = Student.query.order_by(Student.student_id).all()
        analytics = command_center_data(students)
        payload = request.get_json(silent=True) or {}
        return jsonify(answer_campus_question(payload.get("question", ""), analytics))

    @app.route("/admin/campus-command-center/department/<int:department_id>")
    @role_required("ADMIN")
    def admin_campus_command_center_department(department_id):
        department = Department.query.get_or_404(department_id)
        analytics = command_center_data(Student.query.filter_by(department_id=department_id).all())
        return render_template("admin_command_center_department.html", department=department, analytics=analytics)

    def what_if_students(scope, department_id=None, section=None):
        query = Student.query.order_by(Student.student_id)
        if scope == "Department" and department_id:
            query = query.filter_by(department_id=department_id)
        students = query.all()
        if scope == "Section" and section:
            students = [student for student in students if student.section == section]
        return students

    def what_if_payload(payload):
        metric = payload.get("metric", "Attendance")
        if metric not in METRICS:
            raise ValueError("Select a supported metric.")
        scope = payload.get("scope", "Campus-wide")
        if scope not in {"Campus-wide", "Department", "Section"}:
            raise ValueError("Select a supported scope.")
        try:
            adjustment = float(payload.get("adjustment", 0))
        except (TypeError, ValueError):
            raise ValueError("Adjustment must be numeric.")
        if not -100 <= adjustment <= 100:
            raise ValueError("Adjustment must be between -100 and 100 percentage points.")
        custom_value = payload.get("custom_value")
        if custom_value not in (None, ""):
            try:
                custom_value = float(custom_value)
            except (TypeError, ValueError):
                raise ValueError("Custom value must be numeric.")
            if not 0 <= custom_value <= 100:
                raise ValueError("Custom value must be between 0 and 100.")
        department_id = payload.get("department_id", type=int) if hasattr(payload, "get") and not isinstance(payload, dict) else payload.get("department_id")
        section = (payload.get("section") or "").strip() or None
        if scope == "Department" and not department_id:
            raise ValueError("Select a department.")
        if scope == "Section" and not section:
            raise ValueError("Select a section.")
        return metric, scope, int(department_id) if department_id else None, section, adjustment, custom_value

    @app.route("/admin/what-if-simulator")
    @role_required("ADMIN")
    def admin_what_if_simulator():
        return render_template("admin_what_if_simulator.html", metrics=METRICS, adjustments=ADJUSTMENTS, departments=Department.query.order_by(Department.code).all(), sections=sorted({student.section for student in Student.query.all()}))

    @app.route("/admin/what-if-simulator/simulate", methods=["POST"])
    @role_required("ADMIN")
    def simulate_what_if():
        try:
            payload = request.get_json(silent=True) or {}
            metric, scope, department_id, section, adjustment, custom_value = what_if_payload(payload)
            students = what_if_students(scope, department_id, section)
            records = prepare_simulation_data(students, metric)
            simulation = run_simulation(records, metric, adjustment, custom_value)
            if simulation.get("error"):
                return jsonify(simulation), 400
            comparison_adjustments = payload.get("comparison_adjustments") or [5, 10, 15]
            scenarios = [run_simulation(records, metric, float(item)) for item in comparison_adjustments]
            department = db.session.get(Department, department_id) if department_id else None
            simulation.update({"scope": scope, "scope_value": (department.code if department else section if section else "Campus-wide"), "scenarios": scenarios, "explanation_details": generate_explanation(simulation)})
            return jsonify(simulation)
        except (TypeError, ValueError) as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/admin/what-if-simulator/save", methods=["POST"])
    @role_required("ADMIN")
    def save_what_if_scenario():
        try:
            payload = request.get_json(silent=True) or {}
            metric, scope, department_id, section, adjustment, custom_value = what_if_payload(payload)
            records = prepare_simulation_data(what_if_students(scope, department_id, section), metric)
            simulation = run_simulation(records, metric, adjustment, custom_value)
            if simulation.get("error"):
                return jsonify(simulation), 400
            department = db.session.get(Department, department_id) if department_id else None
            scenario = WhatIfScenario(scenario_name=(payload.get("scenario_name") or f"{metric} {adjustment:+g}%")[:160], metric=metric, scope=scope, scope_value=department.code if department else section if section else "Campus-wide", adjustment=simulation["adjustment"], original_value=simulation["original_value"], simulated_value=simulation["simulated_value"], estimated_risk=simulation["estimated_risk"], estimated_performance=simulation["estimated_performance"], model_name=simulation["model"], created_by=current_user.id)
            db.session.add(scenario)
            db.session.commit()
            return jsonify({"id": scenario.id, "message": "Scenario saved."})
        except (TypeError, ValueError) as error:
            db.session.rollback()
            return jsonify({"error": str(error)}), 400

    @app.route("/admin/what-if-simulator/history")
    @role_required("ADMIN")
    def what_if_history():
        return render_template("what_if_history.html", scenarios=WhatIfScenario.query.order_by(WhatIfScenario.created_at.desc()).all())

    def sync_early_warning_alerts():
        students = Student.query.order_by(Student.student_id).all()
        data = prepare_data(students, Attendance.query.all(), Mark.query.all(), Assignment.query.all())
        findings = detect_anomalies(data)
        stored = {item.alert_key: item for item in EarlyWarningAlert.query.all()}
        for finding in findings:
            item = stored.get(finding["alert_key"])
            if item is None:
                item = EarlyWarningAlert(alert_key=finding["alert_key"], status="NEW")
                db.session.add(item)
            item.alert_type = finding["alert_type"]
            item.title = finding["title"]
            item.severity = finding["severity"]
            item.metric = finding["metric"]
            item.department_id = finding["department_id"]
            item.department_name = finding["department_name"]
            item.section = finding["section"]
            item.current_value = finding["current_value"]
            item.previous_value = finding["previous_value"]
            item.change_percent = finding["change_percent"]
            item.explanation = finding["explanation"]
            item.recommendation = finding["recommendation"]
            item.supporting_data = json.dumps(finding["supporting_data"])
            item.historical_values = json.dumps(finding["historical_values"])
        db.session.commit()
        return EarlyWarningAlert.query.order_by(EarlyWarningAlert.detected_at.desc()).all()

    @app.route("/admin/early-warning")
    @role_required("ADMIN")
    def admin_early_warning():
        alerts = sync_early_warning_alerts()
        severity = request.args.get("severity", "")
        alert_type = request.args.get("alert_type", "")
        status = request.args.get("status", "")
        department_id = request.args.get("department", type=int)
        if severity:
            alerts = [item for item in alerts if item.severity == severity]
        if alert_type:
            alerts = [item for item in alerts if item.alert_type == alert_type]
        if status:
            alerts = [item for item in alerts if item.status == status]
        if department_id:
            alerts = [item for item in alerts if item.department_id == department_id]
        counts = {level: sum(item.severity == level for item in alerts) for level in ("CRITICAL", "HIGH", "MEDIUM", "INFORMATIONAL")}
        counts["RESOLVED"] = sum(item.status == "RESOLVED" for item in alerts)
        counts["NEW"] = sum(item.status == "NEW" for item in alerts)
        radar = {"Academic": sum(item.alert_type in {"PERFORMANCE", "SUBJECT_PERFORMANCE"} for item in alerts), "Attendance": sum(item.alert_type == "ATTENDANCE" for item in alerts), "Assignments": 0, "Departments": sum(item.department_id is not None for item in alerts), "Subjects": sum(item.alert_type == "SUBJECT_PERFORMANCE" for item in alerts)}
        return render_template("admin_early_warning.html", alerts=alerts, counts=counts, radar=radar, departments=Department.query.order_by(Department.code).all(), alert_types=sorted({item.alert_type for item in alerts}), statuses=("NEW", "INVESTIGATING", "RESOLVED", "DISMISSED"), selected_severity=severity, selected_type=alert_type, selected_status=status, selected_department=department_id)

    @app.route("/admin/early-warning/history")
    @role_required("ADMIN")
    def admin_early_warning_history():
        alerts = EarlyWarningAlert.query.order_by(EarlyWarningAlert.detected_at.desc()).all()
        return render_template("admin_early_warning_history.html", alerts=alerts)

    @app.route("/admin/early-warning/<int:alert_id>")
    @role_required("ADMIN")
    def admin_early_warning_detail(alert_id):
        alert = EarlyWarningAlert.query.get_or_404(alert_id)
        return render_template("admin_early_warning_detail.html", alert=alert, explanation=explain_anomaly({"title": alert.title, "previous_value": alert.previous_value, "current_value": alert.current_value, "change_percent": alert.change_percent, "explanation": alert.explanation, "supporting_data": json.loads(alert.supporting_data or "[]"), "recommendation": alert.recommendation}), historical_values=json.loads(alert.historical_values or "[]"))

    @app.route("/admin/early-warning/<int:alert_id>/status", methods=["POST"])
    @role_required("ADMIN")
    def update_early_warning_status(alert_id):
        alert = EarlyWarningAlert.query.get_or_404(alert_id)
        status = (request.get_json(silent=True) or {}).get("status", "").upper()
        if status not in {"NEW", "INVESTIGATING", "RESOLVED", "DISMISSED"}:
            return jsonify({"error": "Invalid alert status."}), 400
        alert.status = status
        db.session.commit()
        return jsonify({"id": alert.id, "status": alert.status})

    def intervention_students(department_id=None, section=None):
        query = Student.query
        if department_id:
            query = query.filter_by(department_id=department_id)
        students = query.order_by(Student.student_id).all()
        return [student for student in students if not section or student.section == section]

    def intervention_dates(value):
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            raise ValueError("Dates must use YYYY-MM-DD format.")

    def intervention_context(payload):
        department_id = int(payload["department_id"]) if payload.get("department_id") else None
        section = (payload.get("section") or "").strip() or None
        alert = db.session.get(EarlyWarningAlert, payload.get("alert_id")) if payload.get("alert_id") else None
        if alert and not department_id:
            department_id = alert.department_id
        if alert and not section and alert.section not in {None, "All sections"}:
            section = alert.section
        students = intervention_students(department_id, section)
        metrics = calculate_scope_metrics(students)
        problem_type = payload.get("problem_type") or ("Early warning alert" if alert else "Declining performance")
        if problem_type not in PROBLEM_TYPES:
            raise ValueError("Select a supported problem type.")
        return department_id, section, alert, students, metrics, problem_type

    def intervention_status(item):
        if item.status in {"PLANNED", "IN_PROGRESS"} and item.target_date and item.target_date < date.today():
            return "OVERDUE"
        return item.status

    @app.route("/admin/intervention-planner")
    @role_required("ADMIN")
    def admin_intervention_planner():
        alert = db.session.get(EarlyWarningAlert, request.args.get("alert_id", type=int)) if request.args.get("alert_id") else None
        departments = Department.query.order_by(Department.code).all()
        interventions = Intervention.query.order_by(Intervention.updated_at.desc()).all()
        for item in interventions:
            item.display_status = intervention_status(item)
        counts = {"active": sum(item.display_status == "IN_PROGRESS" for item in interventions), "high": sum(item.priority == "HIGH" and item.display_status not in {"COMPLETED", "CANCELLED"} for item in interventions), "overdue": sum(item.display_status == "OVERDUE" for item in interventions), "completed": sum(item.display_status == "COMPLETED" for item in interventions), "positive": sum("POSITIVE" in (item.outcome or "") for item in interventions), "awaiting": sum(not item.after_metrics or item.after_metrics == "{}" for item in interventions if item.display_status == "COMPLETED")}
        filters = {"department": request.args.get("department", type=int), "priority": request.args.get("priority", ""), "status": request.args.get("status", ""), "problem_type": request.args.get("problem_type", "")}
        filtered = [item for item in interventions if (not filters["department"] or item.department_id == filters["department"]) and (not filters["priority"] or item.priority == filters["priority"]) and (not filters["status"] or item.display_status == filters["status"]) and (not filters["problem_type"] or item.problem_type == filters["problem_type"])]
        return render_template("admin_intervention_planner.html", interventions=filtered, all_interventions=interventions, counts=counts, departments=departments, faculties=Faculty.query.order_by(Faculty.employee_id).all(), problems=PROBLEM_TYPES, priorities=PRIORITIES, statuses=STATUSES, sections=sorted({student.section for student in Student.query.all()}), alert=alert, filters=filters)

    @app.route("/admin/intervention-planner/recommend", methods=["POST"])
    @role_required("ADMIN")
    def recommend_intervention_api():
        try:
            payload = request.get_json(silent=True) or {}
            department_id, section, alert, students, metrics, problem_type = intervention_context(payload)
            recommendation = recommend_intervention(problem_type, metrics, alert)
            return jsonify({"metrics": metrics, "recommendation": recommendation, "department_id": department_id, "section": section, "alert_id": alert.id if alert else None})
        except (KeyError, TypeError, ValueError) as error:
            return jsonify({"error": str(error)}), 400

    @app.route("/admin/intervention-planner/create", methods=["POST"])
    @role_required("ADMIN")
    def create_intervention():
        try:
            payload = request.get_json(silent=True) or {}
            department_id, section, alert, students, metrics, problem_type = intervention_context(payload)
            assigned_to = int(payload["assigned_to"]) if payload.get("assigned_to") else None
            if assigned_to and not db.session.get(Faculty, assigned_to):
                raise ValueError("Select an existing faculty member.")
            priority = payload.get("priority") or recommend_intervention(problem_type, metrics, alert)["priority"]
            if priority not in PRIORITIES:
                raise ValueError("Invalid priority.")
            item = Intervention(title=(payload.get("title") or f"{problem_type} intervention")[:180], description=(payload.get("description") or "").strip(), problem_type=problem_type, department_id=department_id, section=section, priority=priority, assigned_to=assigned_to, responsible_role=(payload.get("responsible_role") or "Faculty")[:60], start_date=intervention_dates(payload.get("start_date")), target_date=intervention_dates(payload.get("target_date")), before_metrics=json.dumps(metrics), source_alert_id=alert.id if alert else None, created_by=current_user.id)
            db.session.add(item)
            db.session.flush()
            db.session.add(InterventionEvent(intervention_id=item.id, event_type="CREATED", note="Intervention plan created and awaiting admin approval.", created_by=current_user.id))
            db.session.commit()
            return jsonify({"id": item.id, "status": item.status, "url": url_for("intervention_detail", intervention_id=item.id)})
        except (KeyError, TypeError, ValueError) as error:
            db.session.rollback()
            return jsonify({"error": str(error)}), 400

    @app.route("/admin/intervention-planner/<int:intervention_id>")
    @role_required("ADMIN")
    def intervention_detail(intervention_id):
        item = Intervention.query.get_or_404(intervention_id)
        return render_template("intervention_detail.html", intervention=item, before=json.loads(item.before_metrics or "{}"), after=json.loads(item.after_metrics or "{}"), events=item.events, display_status=intervention_status(item))

    @app.route("/admin/intervention-planner/<int:intervention_id>/approve", methods=["POST"])
    @role_required("ADMIN")
    def approve_intervention(intervention_id):
        item = Intervention.query.get_or_404(intervention_id)
        item.status = "IN_PROGRESS"
        item.progress = max(item.progress, 0)
        db.session.add(InterventionEvent(intervention_id=item.id, event_type="APPROVED", note="Admin approved the intervention plan.", created_by=current_user.id))
        db.session.commit()
        return jsonify({"status": item.status})

    @app.route("/admin/intervention-planner/<int:intervention_id>/update", methods=["POST"])
    @role_required("ADMIN")
    def update_intervention(intervention_id):
        item = Intervention.query.get_or_404(intervention_id)
        payload = request.get_json(silent=True) or {}
        try:
            progress = int(payload.get("progress", item.progress))
        except (TypeError, ValueError):
            return jsonify({"error": "Progress must be a whole number."}), 400
        if not 0 <= progress <= 100:
            return jsonify({"error": "Progress must be between 0 and 100."}), 400
        item.progress = progress
        status = payload.get("status")
        if status in STATUSES:
            item.status = status
        if item.progress == 100:
            item.status = "COMPLETED"
        db.session.add(InterventionEvent(intervention_id=item.id, event_type="PROGRESS", note=(payload.get("note") or f"Progress updated to {item.progress}%.")[:500], created_by=current_user.id))
        db.session.commit()
        return jsonify({"status": intervention_status(item), "progress": item.progress})

    @app.route("/admin/intervention-planner/<int:intervention_id>/measure", methods=["POST"])
    @role_required("ADMIN")
    def measure_intervention(intervention_id):
        item = Intervention.query.get_or_404(intervention_id)
        students = intervention_students(item.department_id, item.section)
        after = calculate_scope_metrics(students)
        result = measure_outcome(json.loads(item.before_metrics or "{}"), after)
        item.after_metrics = json.dumps(after)
        item.outcome = json.dumps(result)
        db.session.add(InterventionEvent(intervention_id=item.id, event_type="MEASURED", note=result["text"], created_by=current_user.id))
        db.session.commit()
        return jsonify({"outcome": result, "after": after})

    @app.route("/admin/ai-insight", methods=["POST"])
    @role_required("ADMIN")
    def admin_ai_insight():
        selected_department = request.args.get("department", type=int)
        selected_year = request.args.get("year", type=int)
        selected_section = request.args.get("section", "")
        selected_risk = request.args.get("risk", "")
        students = Student.query.all()
        filtered = [student for student in students if (not selected_department or student.department_id == selected_department) and (not selected_year or student.year == selected_year) and (not selected_section or student.section == selected_section) and (not selected_risk or risk_model.predict(student)["level"] == selected_risk)]


        return jsonify({"insight": build_campus_insight(build_admin_analytics(filtered)), "prototype": True})

    @app.route("/admin/campus-pulse")
    @role_required("ADMIN")
    def admin_campus_pulse():
        pulse = build_campus_pulse(Student.query.all())
        return render_template("admin_campus_pulse.html", pulse=pulse)

    @app.route("/admin/campus-pulse/insight", methods=["POST"])
    @role_required("ADMIN")
    def admin_campus_pulse_insight():
        pulse = build_campus_pulse(Student.query.all())
        return jsonify({"insight": build_pulse_insight(pulse), "prototype": True})

    @app.route("/campus-pulse")
    @role_required("STUDENT", "FACULTY", "ADMIN")
    def campus_pulse():
        if current_user.role.upper() == "ADMIN":
            students = Student.query.all()
        elif current_user.role.upper() == "FACULTY":
            students = Student.query.filter_by(department_id=current_user.faculty_profile.department_id).all()
        else:
            students = [current_user.student_profile]
        metrics = {"attendance": round(sum(s.attendance for s in students) / len(students), 1), "grade": round(sum(s.average_grade for s in students) / len(students), 1), "engagement": round(sum(s.engagement for s in students) / len(students), 1)} if students else {"attendance": 0, "grade": 0, "engagement": 0}
        return render_template("campus_pulse.html", metrics=metrics)

    @app.route("/health")
    def health():
        return jsonify({"status": "ok"})

    @app.route("/notifications")
    @role_required("STUDENT", "FACULTY", "ADMIN")
    def notifications():
        items = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).all()
        for item in items:
            item.is_read = True
        db.session.commit()
        return render_template("notifications.html", notifications=items)

    @app.route("/admin/attendance-notifications/summary")
    @role_required("ADMIN")
    def admin_attendance_notifications_summary():
        alerts = AttendanceNotification.query.order_by(AttendanceNotification.created_at.desc()).all()
        payload = {
            "total": len(alerts),
            "sent": sum(1 for alert in alerts if alert.status in {"SENT", "DEMO"}),
            "failed": sum(1 for alert in alerts if alert.status == "FAILED"),
            "demo": sum(1 for alert in alerts if alert.status == "DEMO"),
            "invalid": sum(1 for alert in alerts if alert.status == "INVALID_NUMBER"),
            "today": sum(1 for alert in alerts if alert.attendance.attendance_date == date.today()),
        }
        return jsonify(payload)


app = create_app()

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "false").lower() in {"1", "true", "yes", "on"}
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=debug)

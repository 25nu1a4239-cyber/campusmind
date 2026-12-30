from datetime import date, datetime, timezone

from sqlalchemy import UniqueConstraint
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash


db = SQLAlchemy()

subject_faculty = db.Table(
    "subject_faculty",
    db.Column("subject_id", db.Integer, db.ForeignKey("subject.id"), primary_key=True),
    db.Column("faculty_id", db.Integer, db.ForeignKey("faculty.id"), primary_key=True),
)


def utc_now():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False, default="student")
    created_at = db.Column(db.DateTime, default=utc_now)

    student_profile = db.relationship("Student", back_populates="user", uselist=False, cascade="all, delete-orphan")
    faculty_profile = db.relationship("Faculty", back_populates="user", uselist=False, cascade="all, delete-orphan")
    notifications = db.relationship("Notification", back_populates="user", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), unique=True, nullable=False)
    student_id = db.Column(db.String(40), unique=True, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("department.id"), nullable=False)
    section = db.Column(db.String(20), nullable=False, default="A")
    program = db.Column(db.String(120), nullable=False)
    year = db.Column(db.Integer, nullable=False, default=1)
    parent_name = db.Column(db.String(120), nullable=True)
    parent_mobile = db.Column(db.String(30), nullable=True)
    relationship = db.Column(db.String(60), nullable=True, default="Parent")
    engagement = db.Column(db.Float, default=65.0)
    wellbeing = db.Column(db.Float, default=70.0)
    user = db.relationship("User", back_populates="student_profile")
    department = db.relationship("Department", back_populates="students")
    attendances = db.relationship("Attendance", back_populates="student", cascade="all, delete-orphan")
    attendance_notifications = db.relationship("AttendanceNotification", back_populates="student", cascade="all, delete-orphan")
    marks = db.relationship("Mark", back_populates="student", cascade="all, delete-orphan")
    assignments = db.relationship("Assignment", back_populates="student", cascade="all, delete-orphan")
    student_skills = db.relationship("StudentSkill", back_populates="student", cascade="all, delete-orphan")
    career_goals = db.relationship("CareerGoal", back_populates="student", cascade="all, delete-orphan")
    risk_predictions = db.relationship("RiskPrediction", back_populates="student", cascade="all, delete-orphan")
    recommendations = db.relationship("Recommendation", back_populates="student", cascade="all, delete-orphan")
    chat_history = db.relationship("ChatHistory", back_populates="student", cascade="all, delete-orphan")
    study_plan_tasks = db.relationship("StudyPlanTask", back_populates="student", cascade="all, delete-orphan")
    learning_paths = db.relationship("LearningPath", back_populates="student", cascade="all, delete-orphan")
    learning_assessments = db.relationship("LearningAssessment", back_populates="student", cascade="all, delete-orphan")
    feedback_records = db.relationship("StudentFeedback", back_populates="student", cascade="all, delete-orphan")
    mock_interviews = db.relationship("MockInterview", back_populates="student", cascade="all, delete-orphan")
    evaluator_submissions = db.relationship("AssignmentSubmission", back_populates="student", cascade="all, delete-orphan")
    pdf_study_materials = db.relationship("PDFStudyMaterial", back_populates="student", cascade="all, delete-orphan")
    pdf_quizzes = db.relationship("PDFQuiz", back_populates="student", cascade="all, delete-orphan")

    @property
    def attendance(self):
        if not self.attendances:
            return 0.0
        return sum(item.present for item in self.attendances) / len(self.attendances) * 100

    @property
    def average_grade(self):
        if not self.marks:
            return 0.0
        return sum(item.percentage for item in self.marks) / len(self.marks)

    @property
    def career_goal(self):
        active = next((goal for goal in self.career_goals if goal.is_primary), None)
        return active.title if active else "Explore possibilities"

    @property
    def skill_list(self):
        return [item.skill.name for item in self.student_skills]


class Department(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    students = db.relationship("Student", back_populates="department")
    faculty = db.relationship("Faculty", back_populates="department")
    subjects = db.relationship("Subject", back_populates="department")


class Faculty(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), unique=True, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("department.id"), nullable=False)
    employee_id = db.Column(db.String(40), unique=True, nullable=False)
    designation = db.Column(db.String(100), nullable=False)
    user = db.relationship("User", back_populates="faculty_profile")
    department = db.relationship("Department", back_populates="faculty")
    subjects = db.relationship("Subject", back_populates="faculty")
    assigned_subjects = db.relationship("Subject", secondary=subject_faculty, back_populates="faculty_members")
    feedback_records = db.relationship("StudentFeedback", back_populates="faculty", cascade="all, delete-orphan")
    question_papers = db.relationship("QuestionPaper", back_populates="faculty_creator", cascade="all, delete-orphan")
    question_bank_items = db.relationship("QuestionBank", back_populates="faculty_creator", cascade="all, delete-orphan")
    assigned_interventions = db.relationship("Intervention", back_populates="assignee", foreign_keys="Intervention.assigned_to")
    evaluator_assignments = db.relationship("EvaluatorAssignment", back_populates="faculty", cascade="all, delete-orphan")
    timetable_entries = db.relationship("Timetable", back_populates="faculty", cascade="all, delete-orphan")


class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(db.Integer, db.ForeignKey("department.id"), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey("faculty.id"))
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(160), nullable=False)
    credits = db.Column(db.Integer, default=3)
    section = db.Column(db.String(20), nullable=False, default="A")
    department = db.relationship("Department", back_populates="subjects")
    faculty = db.relationship("Faculty", back_populates="subjects")
    faculty_members = db.relationship("Faculty", secondary=subject_faculty, back_populates="assigned_subjects")
    attendances = db.relationship("Attendance", back_populates="subject", cascade="all, delete-orphan")
    marks = db.relationship("Mark", back_populates="subject", cascade="all, delete-orphan")
    assignments = db.relationship("Assignment", back_populates="subject", cascade="all, delete-orphan")
    feedback_records = db.relationship("StudentFeedback", back_populates="subject")
    timetable_entries = db.relationship("Timetable", back_populates="subject_record")


class Timetable(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    day = db.Column(db.String(20), nullable=False, index=True)
    time_slot = db.Column(db.String(20), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), index=True)
    subject = db.Column(db.String(160), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey("faculty.id"), nullable=False, index=True)
    branch = db.Column(db.String(40), nullable=False, default="CSE", index=True)
    section = db.Column(db.String(20), nullable=False, index=True)
    room = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)
    subject_record = db.relationship("Subject", back_populates="timetable_entries")
    faculty = db.relationship("Faculty", back_populates="timetable_entries")


class TimetableDemoStudent(db.Model):
    __tablename__ = "timetable_demo_student"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    roll_number = db.Column(db.String(40), unique=True, nullable=False)
    branch = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2)
    section = db.Column(db.String(20), nullable=False, default="A")
    data_source = db.Column(db.String(40), nullable=False, default="timetable_demo")


class TimetableDemoFaculty(db.Model):
    __tablename__ = "timetable_demo_faculty"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    branch = db.Column(db.String(40), nullable=False, index=True)
    data_source = db.Column(db.String(40), nullable=False, default="timetable_demo")


class TimetableMaster(db.Model):
    __tablename__ = "timetable_master"
    id = db.Column(db.Integer, primary_key=True)
    branch = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2, index=True)
    section = db.Column(db.String(20), nullable=False, index=True)
    day = db.Column(db.String(20), nullable=False, index=True)
    period = db.Column(db.String(20), nullable=False)
    time_slot = db.Column(db.String(20), nullable=False)
    subject = db.Column(db.String(160), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey("timetable_demo_faculty.id"), nullable=False, index=True)
    room = db.Column(db.String(80), nullable=False)
    data_source = db.Column(db.String(40), nullable=False, default="timetable_demo")
    faculty = db.relationship("TimetableDemoFaculty")


class Attendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    attendance_date = db.Column(db.Date, nullable=False, default=date.today)
    present = db.Column(db.Boolean, nullable=False, default=True)
    student = db.relationship("Student", back_populates="attendances")
    subject = db.relationship("Subject", back_populates="attendances")
    notifications = db.relationship("AttendanceNotification", back_populates="attendance", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("student_id", "subject_id", "attendance_date", name="uq_attendance_day"),)


class AttendanceNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    attendance_id = db.Column(db.Integer, db.ForeignKey("attendance.id"), nullable=False, index=True)
    parent_name = db.Column(db.String(120), nullable=False, default="Parent/Guardian")
    parent_mobile = db.Column(db.String(30), nullable=False, default="")
    message = db.Column(db.Text, nullable=False, default="")
    provider = db.Column(db.String(60), nullable=False, default="msg91")
    status = db.Column(db.String(30), nullable=False, default="PENDING")
    provider_message_id = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    sent_at = db.Column(db.DateTime, nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    student = db.relationship("Student", back_populates="attendance_notifications")
    attendance = db.relationship("Attendance", back_populates="notifications")
    __table_args__ = (UniqueConstraint("student_id", "attendance_id", name="uq_student_attendance_notification"),)


class Mark(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    assessment_name = db.Column(db.String(120), nullable=False)
    score = db.Column(db.Float, nullable=False)
    max_score = db.Column(db.Float, nullable=False, default=100)
    student = db.relationship("Student", back_populates="marks")
    subject = db.relationship("Subject", back_populates="marks")

    @property
    def percentage(self):
        return self.score / self.max_score * 100 if self.max_score else 0


class Assignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    submitted_at = db.Column(db.DateTime)
    score = db.Column(db.Float)
    status = db.Column(db.String(30), nullable=False, default="pending")
    student = db.relationship("Student", back_populates="assignments")
    subject = db.relationship("Subject", back_populates="assignments")


class EvaluatorAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(180), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    course_branch = db.Column(db.String(120), nullable=False, default="")
    section = db.Column(db.String(20), nullable=False, default="A")
    unit_topic = db.Column(db.String(180), nullable=False, default="")
    description = db.Column(db.Text, nullable=False, default="")
    instructions = db.Column(db.Text, nullable=False, default="")
    reference_answer = db.Column(db.Text, nullable=False, default="")
    max_marks = db.Column(db.Integer, nullable=False, default=100)
    deadline = db.Column(db.DateTime, nullable=False)
    difficulty = db.Column(db.String(30), nullable=False, default="Intermediate")
    assignment_type = db.Column(db.String(30), nullable=False, default="Theory")
    programming_language = db.Column(db.String(30), nullable=False, default="None")
    created_by = db.Column(db.Integer, db.ForeignKey("faculty.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    faculty = db.relationship("Faculty", back_populates="evaluator_assignments")
    subject = db.relationship("Subject")
    criteria = db.relationship("RubricCriterion", back_populates="assignment", cascade="all, delete-orphan", order_by="RubricCriterion.id")
    submissions = db.relationship("AssignmentSubmission", back_populates="assignment", cascade="all, delete-orphan", order_by="AssignmentSubmission.submitted_at")


class RubricCriterion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey("evaluator_assignment.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    weight = db.Column(db.Float, nullable=False)
    assignment = db.relationship("EvaluatorAssignment", back_populates="criteria")


class AssignmentSubmission(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey("evaluator_assignment.id"), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    submission_text = db.Column(db.Text, nullable=False, default="")
    file_path = db.Column(db.String(500))
    original_filename = db.Column(db.String(255))
    submitted_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="SUBMITTED")
    assignment = db.relationship("EvaluatorAssignment", back_populates="submissions")
    student = db.relationship("Student", back_populates="evaluator_submissions")
    evaluations = db.relationship("AssignmentEvaluation", back_populates="submission", cascade="all, delete-orphan", order_by="AssignmentEvaluation.evaluation_version")


class AssignmentEvaluation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey("assignment_submission.id"), nullable=False, index=True)
    ai_score = db.Column(db.Float)
    final_score = db.Column(db.Float)
    ai_feedback = db.Column(db.Text, nullable=False, default="")
    faculty_feedback = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(30), nullable=False, default="AI_EVALUATED")
    finalized_by = db.Column(db.Integer, db.ForeignKey("faculty.id"))
    finalized_at = db.Column(db.DateTime)
    evaluation_version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    submission = db.relationship("AssignmentSubmission", back_populates="evaluations")
    criteria = db.relationship("CriterionEvaluation", back_populates="evaluation", cascade="all, delete-orphan", order_by="CriterionEvaluation.id")


class CriterionEvaluation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    evaluation_id = db.Column(db.Integer, db.ForeignKey("assignment_evaluation.id"), nullable=False)
    criterion_id = db.Column(db.Integer, db.ForeignKey("rubric_criterion.id"), nullable=False)
    suggested_marks = db.Column(db.Float, nullable=False, default=0)
    final_marks = db.Column(db.Float)
    evidence = db.Column(db.Text, nullable=False, default="")
    feedback = db.Column(db.Text, nullable=False, default="")
    improvement = db.Column(db.Text, nullable=False, default="")
    evaluation = db.relationship("AssignmentEvaluation", back_populates="criteria")
    criterion = db.relationship("RubricCriterion")


class Skill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    category = db.Column(db.String(60), nullable=False, default="general")
    student_skills = db.relationship("StudentSkill", back_populates="skill", cascade="all, delete-orphan")


class CareerGoal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    target_role = db.Column(db.String(160), nullable=False)
    is_primary = db.Column(db.Boolean, default=False)
    student = db.relationship("Student", back_populates="career_goals")


class StudentSkill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id"), nullable=False)
    proficiency = db.Column(db.Float, default=50)
    student = db.relationship("Student", back_populates="student_skills")
    skill = db.relationship("Skill", back_populates="student_skills")
    __table_args__ = (UniqueConstraint("student_id", "skill_id", name="uq_student_skill"),)


class RiskPrediction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    score = db.Column(db.Float, nullable=False)
    level = db.Column(db.String(30), nullable=False)
    explanation = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=utc_now)
    student = db.relationship("Student", back_populates="risk_predictions")


class Recommendation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    kind = db.Column(db.String(30), default="info")
    is_complete = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utc_now)
    student = db.relationship("Student", back_populates="recommendations")


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    kind = db.Column(db.String(30), default="info")
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utc_now)

    user = db.relationship("User", back_populates="notifications")


class ChatHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)
    student = db.relationship("Student", back_populates="chat_history")


class StudyPlanTask(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    day_number = db.Column(db.Integer, nullable=False)
    day_label = db.Column(db.String(30), nullable=False)
    subject = db.Column(db.String(160), nullable=False)
    topic = db.Column(db.String(240), nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False)
    priority = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    is_completed = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=utc_now)
    student = db.relationship("Student", back_populates="study_plan_tasks")


class LearningPath(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    priority = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.Text, nullable=False, default="")
    baseline_score = db.Column(db.Float)
    analysis_level = db.Column(db.String(120), nullable=False, default="Subject-level")
    is_current = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)
    student = db.relationship("Student", back_populates="learning_paths")
    subject = db.relationship("Subject")
    steps = db.relationship("LearningPathStep", back_populates="learning_path", cascade="all, delete-orphan", order_by="LearningPathStep.step_order")
    assessments = db.relationship("LearningAssessment", back_populates="learning_path", cascade="all, delete-orphan", order_by="LearningAssessment.created_at")


class LearningPathStep(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    learning_path_id = db.Column(db.Integer, db.ForeignKey("learning_path.id"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    step_order = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="NOT_STARTED")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    completed_at = db.Column(db.DateTime)
    learning_path = db.relationship("LearningPath", back_populates="steps")


class LearningAssessment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    learning_path_id = db.Column(db.Integer, db.ForeignKey("learning_path.id"), nullable=False)
    topic = db.Column(db.String(180), nullable=False)
    questions = db.Column(db.Text, nullable=False, default="[]")
    answers = db.Column(db.Text, nullable=False, default="{}")
    score = db.Column(db.Float)
    total_marks = db.Column(db.Integer, nullable=False, default=5)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    student = db.relationship("Student", back_populates="learning_assessments")
    learning_path = db.relationship("LearningPath", back_populates="assessments")


class MockInterview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    target_role = db.Column(db.String(160), nullable=False)
    interview_type = db.Column(db.String(30), nullable=False)
    difficulty = db.Column(db.String(30), nullable=False)
    mode = db.Column(db.String(30), nullable=False, default="PRACTICE")
    programming_language = db.Column(db.String(30), nullable=False, default="None")
    total_questions = db.Column(db.Integer, nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    instant_feedback = db.Column(db.Boolean, nullable=False, default=True)
    adaptive = db.Column(db.Boolean, nullable=False, default=True)
    current_question = db.Column(db.Integer, nullable=False, default=1)
    overall_score = db.Column(db.Float)
    status = db.Column(db.String(20), nullable=False, default="IN_PROGRESS")
    report_data = db.Column(db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    completed_at = db.Column(db.DateTime)
    student = db.relationship("Student", back_populates="mock_interviews")
    questions = db.relationship("InterviewQuestion", back_populates="interview", cascade="all, delete-orphan", order_by="InterviewQuestion.question_order")


class InterviewQuestion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    interview_id = db.Column(db.Integer, db.ForeignKey("mock_interview.id"), nullable=False, index=True)
    question_text = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(60), nullable=False)
    difficulty = db.Column(db.String(30), nullable=False)
    question_order = db.Column(db.Integer, nullable=False)
    is_follow_up = db.Column(db.Boolean, nullable=False, default=False)
    student_answer = db.Column(db.Text, nullable=False, default="")
    relevance_score = db.Column(db.Float)
    technical_score = db.Column(db.Float)
    completeness_score = db.Column(db.Float)
    clarity_score = db.Column(db.Float)
    feedback = db.Column(db.Text, nullable=False, default="")
    improvement_areas = db.Column(db.Text, nullable=False, default="[]")
    evaluated_data = db.Column(db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    interview = db.relationship("MockInterview", back_populates="questions")


class StudentFeedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey("faculty.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"))
    feedback_type = db.Column(db.String(60), nullable=False)
    tone = db.Column(db.String(30), nullable=False)
    length = db.Column(db.String(20), nullable=False)
    strengths = db.Column(db.Text, nullable=False, default="")
    improvement_areas = db.Column(db.Text, nullable=False, default="")
    recommendations = db.Column(db.Text, nullable=False, default="")
    feedback_text = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="DRAFT")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    student = db.relationship("Student", back_populates="feedback_records")
    faculty = db.relationship("Faculty", back_populates="feedback_records")
    subject = db.relationship("Subject", back_populates="feedback_records")


class QuestionPaper(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(180), nullable=False)
    subject = db.Column(db.String(160), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"))
    course_code = db.Column(db.String(40))
    exam_type = db.Column(db.String(40), nullable=False)
    duration = db.Column(db.String(40), nullable=False)
    total_marks = db.Column(db.Integer, nullable=False)
    number_questions = db.Column(db.Integer, nullable=False)
    difficulty = db.Column(db.String(30), nullable=False)
    bloom_level = db.Column(db.String(30), nullable=False)
    units = db.Column(db.Text, nullable=False, default="")
    topics = db.Column(db.Text, nullable=False, default="")
    question_types = db.Column(db.Text, nullable=False, default="")
    marks_distribution = db.Column(db.Text, nullable=False, default="[]")
    instructions = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="DRAFT")
    created_by = db.Column(db.Integer, db.ForeignKey("faculty.id"))
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)
    faculty_creator = db.relationship("Faculty", back_populates="question_papers")
    user_creator = db.relationship("User", foreign_keys=[created_by_user_id])
    subject_record = db.relationship("Subject")
    questions = db.relationship("Question", back_populates="paper", cascade="all, delete-orphan", order_by="Question.question_order")


class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    paper_id = db.Column(db.Integer, db.ForeignKey("question_paper.id"), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    section = db.Column(db.String(80), nullable=False, default="Section A")
    marks = db.Column(db.Integer, nullable=False)
    question_type = db.Column(db.String(40), nullable=False)
    unit = db.Column(db.String(40), nullable=False, default="Data unavailable")
    topic = db.Column(db.String(160), nullable=False)
    difficulty = db.Column(db.String(20), nullable=False)
    bloom_level = db.Column(db.String(20), nullable=False)
    question_order = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    paper = db.relationship("QuestionPaper", back_populates="questions")


class QuestionBank(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question_text = db.Column(db.Text, nullable=False)
    subject = db.Column(db.String(160), nullable=False)
    course_code = db.Column(db.String(40))
    unit = db.Column(db.String(40), nullable=False, default="Data unavailable")
    topic = db.Column(db.String(160), nullable=False)
    marks = db.Column(db.Integer, nullable=False)
    question_type = db.Column(db.String(40), nullable=False)
    difficulty = db.Column(db.String(20), nullable=False)
    bloom_level = db.Column(db.String(20), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("faculty.id"))
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    faculty_creator = db.relationship("Faculty", back_populates="question_bank_items")
    user_creator = db.relationship("User", foreign_keys=[created_by_user_id])


class WhatIfScenario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    scenario_name = db.Column(db.String(160), nullable=False)
    metric = db.Column(db.String(60), nullable=False)
    scope = db.Column(db.String(30), nullable=False, default="Campus-wide")
    scope_value = db.Column(db.String(120))
    adjustment = db.Column(db.Float, nullable=False)
    original_value = db.Column(db.Float)
    simulated_value = db.Column(db.Float)
    estimated_risk = db.Column(db.Float)
    estimated_performance = db.Column(db.Float)
    model_name = db.Column(db.String(120), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    creator = db.relationship("User", foreign_keys=[created_by])


class EarlyWarningAlert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    alert_key = db.Column(db.String(180), unique=True, nullable=False, index=True)
    alert_type = db.Column(db.String(60), nullable=False)
    title = db.Column(db.String(220), nullable=False)
    severity = db.Column(db.String(20), nullable=False)
    metric = db.Column(db.String(80), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("department.id"))
    department_name = db.Column(db.String(120))
    section = db.Column(db.String(30))
    current_value = db.Column(db.Float)
    previous_value = db.Column(db.Float)
    change_percent = db.Column(db.Float)
    explanation = db.Column(db.Text, nullable=False)
    recommendation = db.Column(db.Text, nullable=False)
    supporting_data = db.Column(db.Text, nullable=False, default="[]")
    historical_values = db.Column(db.Text, nullable=False, default="[]")
    status = db.Column(db.String(20), nullable=False, default="NEW")
    detected_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)
    department = db.relationship("Department")


class Intervention(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    problem_type = db.Column(db.String(60), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("department.id"))
    section = db.Column(db.String(30))
    priority = db.Column(db.String(20), nullable=False, default="MEDIUM")
    assigned_to = db.Column(db.Integer, db.ForeignKey("faculty.id"))
    responsible_role = db.Column(db.String(60), nullable=False, default="Faculty")
    start_date = db.Column(db.Date)
    target_date = db.Column(db.Date)
    status = db.Column(db.String(20), nullable=False, default="PLANNED")
    progress = db.Column(db.Integer, nullable=False, default=0)
    before_metrics = db.Column(db.Text, nullable=False, default="{}")
    after_metrics = db.Column(db.Text, nullable=False, default="{}")
    outcome = db.Column(db.Text, nullable=False, default="")
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    source_alert_id = db.Column(db.Integer, db.ForeignKey("early_warning_alert.id"))
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)
    department = db.relationship("Department")
    assignee = db.relationship("Faculty", back_populates="assigned_interventions", foreign_keys=[assigned_to])
    creator = db.relationship("User", foreign_keys=[created_by])
    source_alert = db.relationship("EarlyWarningAlert")
    events = db.relationship("InterventionEvent", back_populates="intervention", cascade="all, delete-orphan", order_by="InterventionEvent.created_at")


class InterventionEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    intervention_id = db.Column(db.Integer, db.ForeignKey("intervention.id"), nullable=False)
    event_type = db.Column(db.String(40), nullable=False)
    note = db.Column(db.Text, nullable=False, default="")
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    intervention = db.relationship("Intervention", back_populates="events")
    creator = db.relationship("User", foreign_keys=[created_by])


class PDFStudyMaterial(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    stored_file_reference = db.Column(db.String(255), nullable=False)
    page_count = db.Column(db.Integer, nullable=False, default=0)
    extracted_text = db.Column(db.Text, nullable=False, default="")
    page_text = db.Column(db.Text, nullable=False, default="[]")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    student = db.relationship("Student", back_populates="pdf_study_materials")
    quizzes = db.relationship("PDFQuiz", back_populates="study_material", cascade="all, delete-orphan")


class PDFQuiz(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    study_material_id = db.Column(db.Integer, db.ForeignKey("pdf_study_material.id"), nullable=False, index=True)
    question_count = db.Column(db.Integer, nullable=False)
    difficulty = db.Column(db.String(20), nullable=False)
    question_type = db.Column(db.String(20), nullable=False)
    time_limit = db.Column(db.Integer)
    score = db.Column(db.Integer)
    percentage = db.Column(db.Float)
    time_taken = db.Column(db.Integer)
    status = db.Column(db.String(20), nullable=False, default="IN_PROGRESS")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    completed_at = db.Column(db.DateTime)
    student = db.relationship("Student", back_populates="pdf_quizzes")
    study_material = db.relationship("PDFStudyMaterial", back_populates="quizzes")
    questions = db.relationship("PDFQuizQuestion", back_populates="quiz", cascade="all, delete-orphan", order_by="PDFQuizQuestion.question_order")


class PDFQuizQuestion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey("pdf_quiz.id"), nullable=False, index=True)
    question_order = db.Column(db.Integer, nullable=False)
    question = db.Column(db.Text, nullable=False)
    options = db.Column(db.Text, nullable=False, default="[]")
    correct_answer = db.Column(db.Text, nullable=False)
    explanation = db.Column(db.Text, nullable=False, default="")
    topic = db.Column(db.String(180), nullable=False, default="PDF content")
    difficulty = db.Column(db.String(20), nullable=False, default="Mixed")
    source_page = db.Column(db.Integer)
    source_quote = db.Column(db.Text, nullable=False, default="")
    student_answer = db.Column(db.Text)
    is_correct = db.Column(db.Boolean)
    quiz = db.relationship("PDFQuiz", back_populates="questions")

import random
from datetime import date, datetime, timedelta, timezone

from models import (
    Assignment, AssignmentEvaluation, AssignmentSubmission, Attendance, CareerGoal, ChatHistory, CriterionEvaluation,
    Department, Faculty, EvaluatorAssignment, Mark, Notification, Recommendation, RiskPrediction, RubricCriterion,
    Skill, Student, StudentFeedback, StudentSkill, Subject, Timetable, User, db,
)
from recommendations import risk_model
from timetable import seed_demo_timetable

PASSWORD = "demo123"
STUDENT_PASSWORD = "webcap"

FIRST_NAMES = [
    "Aarav", "Aditi", "Ananya", "Arjun", "Bhavya", "Charan", "Diya", "Esha", "Farah", "Gaurav",
    "Hansa", "Ishaan", "Jiya", "Karan", "Lavanya", "Mehul", "Naina", "Om", "Pooja", "Qasim",
    "Riya", "Saanvi", "Tanish", "Uma", "Vikram", "Waseem", "Yash", "Zoya", "Aisha", "Kabir",
    "Rohan", "Sneha", "Nikhil", "Priya", "Siddharth", "Tanvi", "Varun", "Anvi", "Krishna", "Mira",
    "Parth", "Suhana", "Ira", "Dev", "Nisha", "Aditya", "Harsh", "Chetan", "Laxmi", "Ritika",
]
LAST_NAMES = [
    "Sharma", "Patel", "Reddy", "Iyer", "Nair", "Khan", "Singh", "Verma", "Rao", "Das",
    "Menon", "Chopra", "Joshi", "Saxena", "Gupta", "Ibrahim", "Mishra", "Nandan", "Prasad", "Arora",
]
PARENT_FIRST_NAMES = [
    "Anand", "Bharti", "Chetna", "Dinesh", "Geeta", "Harish", "Jaya", "Kiran", "Leela", "Manoj",
    "Nandini", "Prakash", "Renu", "Suresh", "Uma", "Vinod", "Yamini", "Zubair", "Sonia", "Rajesh",
]
RELATIONSHIPS = ["Father", "Mother", "Guardian", "Parent"]

DEMO_EVALUATOR_PREFIX = "[DEMO] "
DEMO_ASSIGNMENT_TOPICS = (
    ("Concept Foundations", "Theory"),
    ("Applied Practice", "Problem Solving"),
    ("Case Analysis", "Case Study"),
    ("Implementation Lab", "Programming"),
)
DEMO_RUBRICS = (
    ("Concept Understanding", "Accurate explanation of the core subject concepts.", 30),
    ("Application", "Uses the subject concepts correctly in the assigned context.", 30),
    ("Analysis", "Explains reasoning, evidence, and interpretation clearly.", 20),
    ("Communication", "Presents a complete, structured, and readable response.", 20),
)


def seed_assignment_demo_data():
    faculties = Faculty.query.order_by(Faculty.id).all()
    created_assignments = 0
    created_submissions = 0
    created_evaluations = 0
    created_reviews = 0
    for faculty in faculties:
        timetable_entries = Timetable.query.filter_by(faculty_id=faculty.id).all()
        subject_ids = []
        sections = set()
        for entry in timetable_entries:
            if entry.subject_id and entry.subject_id not in subject_ids:
                subject_ids.append(entry.subject_id)
            if entry.branch and entry.section:
                sections.add((entry.branch, entry.section))
        subject = db.session.get(Subject, subject_ids[0]) if subject_ids else None
        if subject is None:
            subject = next((item for item in faculty.assigned_subjects if item.faculty_id == faculty.id), None)
        if subject is None:
            subject = faculty.subjects[0] if faculty.subjects else None
        if subject is None:
            continue
        if not sections:
            sections = {(faculty.department.code, subject.section or "A")}
        taught_sections = sorted(sections)
        rng = random.Random(8100 + faculty.id)
        assignment_count = 2 + (faculty.id % 3)
        existing_assignments = {
            item.title: item
            for item in EvaluatorAssignment.query.filter_by(created_by=faculty.id).all()
            if item.title.startswith(DEMO_EVALUATOR_PREFIX)
        }
        for assignment_index in range(assignment_count):
            topic, assignment_type = DEMO_ASSIGNMENT_TOPICS[assignment_index % len(DEMO_ASSIGNMENT_TOPICS)]
            branch, section = taught_sections[assignment_index % len(taught_sections)]
            title = f"{DEMO_EVALUATOR_PREFIX}{subject.name}: {topic}"
            assignment = existing_assignments.get(title)
            if assignment is None:
                created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=5 + assignment_index * 4 + faculty.id % 4)
                deadline = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=assignment_index * 3 - (faculty.id % 4))
                difficulty = ("Easy", "Medium", "Hard")[((faculty.id + assignment_index) % 3)]
                max_marks = 100
                assignment = EvaluatorAssignment(
                    title=title,
                    subject_id=subject.id,
                    course_branch=branch,
                    section=section,
                    unit_topic=topic,
                    description=f"A fictional demo assessment on {topic.lower()} for {subject.name}.",
                    instructions=f"Explain the relevant {subject.name} concepts, show your reasoning, and support the answer with subject-specific examples.",
                    reference_answer=f"A strong response connects {topic.lower()} to the recorded learning outcomes for {subject.name}.",
                    max_marks=max_marks,
                    deadline=deadline,
                    difficulty=difficulty,
                    assignment_type=assignment_type,
                    programming_language="Python" if assignment_type == "Programming" else "None",
                    created_by=faculty.id,
                    created_at=created_at,
                )
                db.session.add(assignment)
                db.session.flush()
                for name, description, weight in DEMO_RUBRICS:
                    db.session.add(RubricCriterion(assignment_id=assignment.id, name=name, description=description, weight=weight))
                db.session.flush()
                existing_assignments[title] = assignment
                created_assignments += 1

            students = Student.query.join(Department).filter(
                Department.code == assignment.course_branch,
                Student.section == assignment.section,
            ).order_by(Student.id).all()
            for student in students:
                submission = AssignmentSubmission.query.filter_by(
                    assignment_id=assignment.id,
                    student_id=student.id,
                ).first()
                if submission is not None:
                    continue
                submitted_at = assignment.created_at + timedelta(days=1 + rng.randint(0, 5))
                submission = AssignmentSubmission(
                    assignment_id=assignment.id,
                    student_id=student.id,
                    submission_text=f"Demo response from {student.user.name}: {assignment.unit_topic} is explained with concepts, examples, and a short application to {assignment.subject.name}.",
                    submitted_at=submitted_at,
                    status="SUBMITTED",
                )
                db.session.add(submission)
                db.session.flush()
                created_submissions += 1
                if rng.random() < 0.16:
                    continue
                score = round(max(42, min(97, 66 + rng.randint(-14, 22) + (student.id % 7))), 1)
                evaluation = AssignmentEvaluation(
                    submission_id=submission.id,
                    ai_score=score,
                    ai_feedback=(f"Demo AI evaluation: the response addresses {assignment.unit_topic.lower()} with relevant evidence. "
                                 "Add one more concrete example to strengthen the explanation."),
                    status="AI_EVALUATED",
                    evaluation_version=1,
                    created_at=submitted_at + timedelta(hours=2),
                )
                db.session.add(evaluation)
                db.session.flush()
                criterion_scores = [0.82, 0.76, 0.70, 0.84]
                for criterion, fraction in zip(assignment.criteria, criterion_scores):
                    suggested = round(min(criterion.weight, criterion.weight * max(0.45, min(0.98, fraction + (score - 75) / 250))), 1)
                    db.session.add(CriterionEvaluation(
                        evaluation_id=evaluation.id,
                        criterion_id=criterion.id,
                        suggested_marks=suggested,
                        evidence=f"The demo submission includes subject-relevant discussion of {assignment.unit_topic.lower()}.",
                        feedback="The response provides usable evidence for this criterion.",
                        improvement="Add a more specific example or justification.",
                    ))
                submission.status = "AI_EVALUATED"
                created_evaluations += 1
                if rng.random() < 0.62:
                    evaluation.status = "FACULTY_REVIEWED"
                    evaluation.final_score = round(max(0, min(100, score + rng.randint(-3, 4))), 1)
                    evaluation.faculty_feedback = "Demo faculty review: good progress. Clarify the practical reasoning in the next revision."
                    evaluation.finalized_by = faculty.id
                    evaluation.finalized_at = submitted_at + timedelta(days=2)
                    submission.status = "FACULTY_REVIEWED"
                    created_reviews += 1
    db.session.commit()
    return {"assignments": created_assignments, "submissions": created_submissions, "evaluations": created_evaluations, "reviews": created_reviews}


def random_student_details(index):
    rng = random.Random(101 + index * 17)
    first_name = rng.choice(FIRST_NAMES)
    last_name = rng.choice(LAST_NAMES)
    parent_first_name = rng.choice(PARENT_FIRST_NAMES)
    parent_last_name = rng.choice(LAST_NAMES)
    mobile = f"9{rng.randint(10000000, 99999999)}"
    return {
        "name": f"{first_name} {last_name}",
        "email": f"{first_name.lower()}.{last_name.lower()}{index}@campusmind.local",
        "parent_name": f"{parent_first_name} {parent_last_name}",
        "parent_mobile": mobile,
        "relationship": rng.choice(RELATIONSHIPS),
    }


def random_student_metrics(index):
    rng = random.Random(202 + index * 29)
    attendance_rate = rng.randint(58, 97)
    engagement = rng.randint(45, 95)
    wellbeing = rng.randint(52, 96)
    average_mark = rng.randint(50, 93)
    return {
        "attendance_rate": attendance_rate,
        "engagement": engagement,
        "wellbeing": wellbeing,
        "average_mark": average_mark,
        "grade_variation": rng.randint(-8, 12),
        "assignment_completion": rng.randint(35, 96),
        "risk_factor": rng.uniform(0.1, 0.9),
    }


def seed_demo_academic_data():
    from timetable import DAYS

    students = Student.query.order_by(Student.id).all()
    timetable_entries = Timetable.query.order_by(Timetable.day, Timetable.time_slot).all()
    if not students or not timetable_entries:
        return

    existing_marks = {
        (item.student_id, item.subject_id, item.assessment_name)
        for item in Mark.query.with_entities(Mark.student_id, Mark.subject_id, Mark.assessment_name).all()
    }
    existing_attendance = {
        (item.student_id, item.subject_id, item.attendance_date)
        for item in Attendance.query.with_entities(
            Attendance.student_id,
            Attendance.subject_id,
            Attendance.attendance_date,
        ).all()
    }
    existing_assignments = {
        (item.student_id, item.subject_id)
        for item in Assignment.query.with_entities(Assignment.student_id, Assignment.subject_id).all()
    }
    existing_skills = {
        (item.student_id, item.skill_id)
        for item in StudentSkill.query.with_entities(StudentSkill.student_id, StudentSkill.skill_id).all()
    }
    existing_goals = {item.student_id for item in CareerGoal.query.with_entities(CareerGoal.student_id).all()}
    existing_risks = {item.student_id for item in RiskPrediction.query.with_entities(RiskPrediction.student_id).all()}
    existing_recommendations = {
        item.student_id
        for item in Recommendation.query.with_entities(Recommendation.student_id).all()
    }
    existing_chat = {item.student_id for item in ChatHistory.query.with_entities(ChatHistory.student_id).all()}

    for student in students:
        if not student.department or not student.section:
            continue
        valid_entries = [
            entry for entry in timetable_entries
            if entry.branch == student.department.code
            and entry.section == student.section
            and entry.subject_id is not None
        ]
        subject_map = {}
        for entry in valid_entries:
            subject_map.setdefault(entry.subject_id, entry.subject_record or entry.subject)

        rng = random.Random(4000 + student.id)
        attendance_target = rng.randint(70, 98)
        day_names = sorted({entry.day for entry in valid_entries})
        round_dates = []
        for offset in range(1, 12):
            for day_name in day_names:
                day_index = DAYS.index(day_name)
                target_date = date.today() - timedelta(days=(offset * 7) + ((date.today().weekday() - day_index) % 7))
                if target_date not in round_dates:
                    round_dates.append(target_date)

        for subject_id, subject_name in subject_map.items():
            subject_score_base = rng.randint(58, 92)
            for assessment_name, shift in (
                ("Internal exam", -4),
                ("Assignment", 8),
                ("Quiz", -6),
                ("Lab activity", 3),
            ):
                key = (student.id, subject_id, assessment_name)
                if key not in existing_marks:
                    score = max(35, min(98, subject_score_base + shift + rng.randint(-10, 12)))
                    db.session.add(Mark(student_id=student.id, subject_id=subject_id, assessment_name=assessment_name, score=score, max_score=100))
                    existing_marks.add(key)
            for index, class_date in enumerate(sorted(round_dates)[:8]):
                key = (student.id, subject_id, class_date)
                if key not in existing_attendance:
                    present = rng.random() < attendance_target / 100
                    if index % 5 == 0 and attendance_target < 80:
                        present = False
                    db.session.add(Attendance(student_id=student.id, subject_id=subject_id, attendance_date=class_date, present=present))
                    existing_attendance.add(key)
            key = (student.id, subject_id)
            if key not in existing_assignments:
                subject_label = subject_name.name if hasattr(subject_name, "name") else str(subject_name)
                due_days = 7 + (student.id % 5)
                assignment_status = rng.choices(["submitted", "pending", "late"], weights=[60, 30, 10], k=1)[0]
                db.session.add(Assignment(
                    student_id=student.id,
                    subject_id=subject_id,
                    title=f"{subject_label} demo task",
                    due_date=date.today() + timedelta(days=due_days),
                    status=assignment_status,
                    submitted_at=datetime.now(timezone.utc) if assignment_status == "submitted" else None,
                    score=max(45, min(98, subject_score_base + rng.randint(-5, 6))) if assignment_status == "submitted" else None,
                ))
                existing_assignments.add(key)

        student.engagement = min(95, max(42, student.engagement or attendance_target - 5))
        student.wellbeing = min(95, max(45, student.wellbeing or attendance_target + 2))

    skill_names = ["Python", "SQL", "Communication", "Research", "Data visualization"]
    careers = ["Software Developer", "Data Analyst", "AI/ML Engineer", "Cybersecurity Engineer", "Product Designer"]
    skills = {name: Skill.query.filter_by(name=name).first() for name in skill_names}
    for student in students:
        for skill_name in skill_names[:3]:
            skill = skills.get(skill_name)
            key = (student.id, skill.id) if skill else None
            if key is not None and key not in existing_skills:
                db.session.add(StudentSkill(student_id=student.id, skill_id=skill.id, proficiency=min(95, max(35, 55 + student.id % 35))))
                existing_skills.add(key)
        if student.id not in existing_goals:
            db.session.add(CareerGoal(student_id=student.id, title=careers[student.id % len(careers)], target_role=careers[student.id % len(careers)], is_primary=True))
            existing_goals.add(student.id)
        if student.id not in existing_risks:
            risk = risk_model.predict(student)
            db.session.add(RiskPrediction(student_id=student.id, score=risk["score"], level=risk["level"], explanation="Generated from attendance, marks, engagement, and wellbeing signals."))
            existing_risks.add(student.id)
        if student.id not in existing_recommendations:
            db.session.add(Recommendation(student_id=student.id, title="Review your weekly signals", message="Use your dashboard signals to choose one small action for the next seven days.", kind="insight"))
            existing_recommendations.add(student.id)
        if student.id not in existing_chat:
            db.session.add(ChatHistory(student_id=student.id, question="How can I keep momentum this week?", answer="Choose one focused study block and pair it with a feedback conversation."))
            existing_chat.add(student.id)
    db.session.commit()


def add_user(name, email, role, password=None):
    user = User(name=name, email=email, role=role)
    user.set_password(password or PASSWORD)
    db.session.add(user)
    db.session.flush()
    return user


def seed(app=None):
    if app is None:
        from app import create_app
        app = create_app()
    with app.app_context():
        db.drop_all()
        db.create_all()

        department_specs = [
            ("Computer Science and Engineering", "CSE"),
            ("Business Analytics", "BA"),
            ("Design and Media", "DM"),
        ]
        departments = {code: Department(name=name, code=code) for name, code in department_specs}
        skill_specs = [
            ("Python", "technical"), ("SQL", "technical"), ("Data visualization", "technical"),
            ("Research", "transferable"), ("Communication", "transferable"),
            ("Figma", "creative"), ("Storytelling", "creative"), ("Project management", "transferable"),
        ]
        skills = {name: Skill(name=name, category=category) for name, category in skill_specs}
        db.session.add_all([*departments.values(), *skills.values()])
        db.session.flush()

        faculty_specs = [
            ("Dr. Amina Okafor", "faculty@campusmind.local", "FAC-1001", "CSE", "Senior Lecturer", "CSE101"),
            ("Prof. Ravi Menon", "faculty1@campusmind.local", "FAC-1002", "BA", "Associate Professor", "EVS101"),
            ("Ms. Elena Torres", "faculty2@campusmind.local", "FAC-1003", "DM", "Industry Mentor", "MEN101"),
            ("Mr. Kiran Rao", "faculty3@campusmind.local", "FAC-1004", "CSE", "Assistant Professor", "CSE205"),
            ("Ms. Priya Sharma", "faculty4@campusmind.local", "FAC-1005", "CSE", "Assistant Professor", "CSE210"),
            ("Mr. Arjun Kumar", "faculty5@campusmind.local", "FAC-1006", "CSE", "Lecturer", "CSE220"),
            ("Dr. Neeraj Singh", "faculty6@campusmind.local", "FAC-1007", "CSE", "Senior Lecturer", "CSE230"),
            ("Prof. Sneha Reddy", "faculty7@campusmind.local", "FAC-1008", "CSE", "Associate Professor", "CSE240"),
        ]
        faculty = {}
        faculty_by_department = {}
        for name, email, employee_id, department_code, designation, subject_code in faculty_specs:
            user = add_user(name, email, "FACULTY")
            profile = Faculty(user_id=user.id, department_id=departments[department_code].id, employee_id=employee_id, designation=designation)
            db.session.add(profile)
            db.session.flush()
            faculty[subject_code] = profile
            faculty_by_department.setdefault(department_code, []).append(profile)

        subject_specs = [
            ("CSE101", "Discrete Mathematics & Graph Theory", "CSE", "A"),
            ("CSE205", "Universal Human Values", "CSE", "B"),
            ("CSE210", "Principles of Artificial Intelligence", "CSE", "A"),
            ("CSE220", "Advanced Data Structures and Algorithm", "CSE", "B"),
            ("CSE230", "Object Oriented Programming through Java", "CSE", "A"),
            ("CSE240", "Python Programming", "CSE", "B"),
            ("EVS101", "Environmental Science", "BA", "A"),
            ("MEN101", "Mentor", "DM", "A"),
        ]
        subjects = {}
        for code, name, department_code, section in subject_specs:
            subject = Subject(code=code, name=name, department_id=departments[department_code].id, faculty_id=faculty[code].id, section=section, credits=3)
            db.session.add(subject)
            subjects[code] = subject
        db.session.flush()

        students = []
        for index in range(1, 67):
            student_id = f"25NU1A{4200 + index}"
            details = random_student_details(index)
            metrics = random_student_metrics(index)
            name = details["name"]
            email = details["email"]
            department_code = ["CSE", "BA", "DM"][((index - 1) % 3)]
            section = ["A", "B", "A", "B"][((index - 1) % 4)]
            year = ((index - 1) % 4) + 1
            attendance_rate = metrics["attendance_rate"]
            average_mark = metrics["average_mark"]
            grade = max(40, min(98, average_mark + metrics["grade_variation"]))
            career = ["Data Analyst", "Software Developer", "Product Designer", "AI/ML Engineer", "Cybersecurity Engineer", "UX Researcher"][index % 6]
            skill_names = [
                ["Python", "SQL", "Communication"],
                ["Data visualization", "Research", "Storytelling"],
                ["Figma", "Communication", "Research"],
                ["Project management", "SQL", "Storytelling"],
                ["Python", "Research", "Figma"],
                ["SQL", "Data visualization", "Communication"],
            ][index % 6]
            user = add_user(name, email, "STUDENT", STUDENT_PASSWORD)
            demo_mobile = details["parent_mobile"]
            student = Student(
                user_id=user.id,
                student_id=student_id,
                department_id=departments[department_code].id,
                section=section,
                program=departments[department_code].name,
                year=year,
                parent_name=details["parent_name"],
                relationship=details["relationship"],
                parent_mobile=demo_mobile,
                engagement=metrics["engagement"],
                wellbeing=metrics["wellbeing"],
            )
            db.session.add(student)
            db.session.flush()
            primary_subjects = [subject for subject in subjects.values() if subject.department_id == student.department_id]
            for subject_index, subject in enumerate(primary_subjects[:4]):
                subject_score = max(35, min(98, grade + (subject_index * 3) + random.randint(-10, 10)))
                attendance_days = random.randint(7, 12)
                present_days = round(attendance_days * (attendance_rate / 100))
                present_days = max(0, min(attendance_days, present_days))
                for day_index in range(attendance_days):
                    present = day_index < present_days
                    db.session.add(Attendance(student_id=student.id, subject_id=subject.id, attendance_date=date.today() - timedelta(days=day_index * 3 + index), present=present))
                db.session.add(Mark(student_id=student.id, subject_id=subject.id, assessment_name="Internal assessment", score=subject_score, max_score=100))
                db.session.add(Mark(student_id=student.id, subject_id=subject.id, assessment_name="Quiz and participation", score=max(32, min(99, subject_score + random.randint(-7, 8))), max_score=100))
                status = random.choices(["submitted", "pending", "late"], weights=[60, 30, 10], k=1)[0]
                submission_score = subject_score if status == "submitted" else None
                db.session.add(Assignment(student_id=student.id, subject_id=subject.id, title=f"{subject.name} applied project", due_date=date.today() + timedelta(days=7 + subject_index), status=status, submitted_at=datetime.now(timezone.utc) if status == "submitted" else None, score=submission_score))
            for skill_index, skill_name in enumerate(skill_names):
                db.session.add(StudentSkill(student_id=student.id, skill_id=skills[skill_name].id, proficiency=min(95, max(35, average_mark + skill_index * 4 + random.randint(-6, 8)))))
            db.session.add(CareerGoal(student_id=student.id, title=career, target_role=career, is_primary=True))
            risk = risk_model.predict(student)
            db.session.add(RiskPrediction(student_id=student.id, score=risk["score"], level=risk["level"], explanation="Generated from attendance, marks, engagement, and wellbeing signals."))
            db.session.add(Recommendation(student_id=student.id, title="Review your weekly signals", message="Use your dashboard signals to choose one small action for the next seven days.", kind="insight"))
            db.session.add(Notification(user_id=user.id, title="Your weekly insight is ready", message="CampusMind spotted a useful next step in your learning signals.", kind="insight"))
            db.session.add(ChatHistory(student_id=student.id, question="How can I keep momentum this week?", answer="Choose one focused study block and pair it with a feedback conversation."))
            students.append(student)

        admin_user = add_user("Admin User", "admin@campusmind.local", "ADMIN", "admin123")
        for faculty_name, faculty_email, employee_id, department_code, designation, subject_code in faculty_specs:
            user = User.query.filter_by(email=faculty_email).first()
            if user:
                user.set_password("faculty123")
        seed_demo_timetable(faculty_by_department)
        db.session.commit()
        evaluator_counts = seed_assignment_demo_data()
        print(f"Seeded {len(departments)} departments, {len(subjects)} subjects, {len(students)} students, and {len(faculty)} faculty profiles.")
        print(f"Evaluator demo: {evaluator_counts['assignments']} assignments, {evaluator_counts['submissions']} submissions, {evaluator_counts['evaluations']} AI evaluations, {evaluator_counts['reviews']} faculty reviews.")
        print(f"Admin demo: {admin_user.email} / admin123")
        print(f"Faculty demo: {faculty_specs[0][1]} / faculty123")
        print(f"Student demo: 25NU1A4201 / {STUDENT_PASSWORD}")


if __name__ == "__main__":
    seed()

from flask import Flask

from models import AssignmentSubmission, Department, Faculty, Student, Subject, Timetable, User, db
from seed_data import seed_assignment_demo_data


def test_demo_assignment_seeding_submits_for_every_course_student_idempotently():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="test",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)

    with app.app_context():
        db.create_all()
        department = Department(name="Test Engineering", code="TEST")
        db.session.add(department)
        db.session.flush()

        faculty_user = User(name="Test Faculty", email="faculty@test.local", role="FACULTY")
        faculty_user.set_password("test")
        db.session.add(faculty_user)
        db.session.flush()
        faculty = Faculty(
            user_id=faculty_user.id,
            department_id=department.id,
            employee_id="TEST-FACULTY",
            designation="Lecturer",
        )
        db.session.add(faculty)
        db.session.flush()

        subject = Subject(
            department_id=department.id,
            faculty_id=faculty.id,
            code="TEST101",
            name="Test Subject",
            section="A",
        )
        db.session.add(subject)
        db.session.flush()
        db.session.add(Timetable(
            day="Monday",
            time_slot="09:00-09:50",
            subject_id=subject.id,
            subject=subject.name,
            faculty_id=faculty.id,
            branch=department.code,
            section="A",
            room="Test Room",
        ))

        students = []
        for index in range(3):
            user = User(name=f"Student {index}", email=f"student{index}@test.local", role="STUDENT")
            user.set_password("test")
            db.session.add(user)
            db.session.flush()
            student = Student(
                user_id=user.id,
                student_id=f"TEST-{index}",
                department_id=department.id,
                section="A",
                program=department.name,
                year=1,
            )
            db.session.add(student)
            students.append(student)
        db.session.commit()

        first_run = seed_assignment_demo_data()
        submission_count = AssignmentSubmission.query.count()
        missing_submission = AssignmentSubmission.query.filter_by(student_id=students[0].id).first()
        db.session.delete(missing_submission)
        db.session.commit()

        second_run = seed_assignment_demo_data()

        assert first_run["assignments"] > 0
        assert first_run["submissions"] > 0
        assert second_run["assignments"] == 0
        assert second_run["submissions"] == 1
        assert AssignmentSubmission.query.count() == submission_count
        for student in students:
            assert AssignmentSubmission.query.filter_by(student_id=student.id).count() > 0

        db.session.remove()
        db.drop_all()

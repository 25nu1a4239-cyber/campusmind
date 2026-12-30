from app import create_app
from models import Attendance, Mark, Student, db
from seed_data import seed_demo_academic_data


def test_seed_demo_academic_data_populates_student_records():
    app = create_app()
    with app.app_context():
        db.session.query(Attendance).delete()
        db.session.query(Mark).delete()
        db.session.commit()

        seed_demo_academic_data()

        students = Student.query.all()
        assert students
        for student in students:
            assert student.user is not None
            assert student.user.name
            assert student.user.email
            assert student.student_id
            assert student.department_id
            assert student.section
            assert student.program
            assert student.year
            assert student.parent_name
            assert student.parent_mobile
            assert student.relationship
            assert student.engagement is not None
            assert student.wellbeing is not None
            assert student.attendance > 0
            assert student.average_grade > 0
            assert student.attendances
            assert student.marks
            assert student.assignments
            assert student.student_skills
            assert student.career_goals
            assert student.risk_predictions
            assert student.recommendations

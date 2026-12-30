import os
import shutil
import tempfile
from types import SimpleNamespace

import pytest


@pytest.fixture(scope="module")
def timetable_app():
    from app import create_app

    database_dir = tempfile.mkdtemp(prefix="campusmind-timetable-")
    old_database_url = os.environ.get("DATABASE_URL")
    old_demo_mode = os.environ.get("DEMO_MODE")
    os.environ["DATABASE_URL"] = f"sqlite:///{database_dir}/test.db"
    os.environ["DEMO_MODE"] = "false"
    app = create_app()
    try:
        yield app
    finally:
        if old_database_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old_database_url
        if old_demo_mode is None:
            os.environ.pop("DEMO_MODE", None)
        else:
            os.environ["DEMO_MODE"] = old_demo_mode
        shutil.rmtree(database_dir, ignore_errors=True)


def test_timetable_conflicts_use_faculty_section_and_room():
    from app import timetable_conflict

    def entry(faculty_id, branch, section, room="R101"):
        return SimpleNamespace(id=None, faculty_id=faculty_id, branch=branch, section=section, room=room)

    assert timetable_conflict([entry(1, "CSM", "A")], 2, "CSM", "B", "R102") is False
    assert timetable_conflict([entry(1, "CSM", "A")], 1, "CSM", "B", "R102") is True
    assert timetable_conflict([entry(1, "CSM", "A")], 2, "CSM", "A", "R102") is True
    assert timetable_conflict([entry(1, "CSM", "A")], 2, "CSM", "B", "R101") is True
    assert timetable_conflict([entry(1, "CSE", "A")], 2, "CSM", "A", "R102") is False


def test_generation_allocates_and_persists_distinct_faculty(timetable_app):
    from models import Department, Faculty, Subject, Timetable, User, db
    from timetable import CLASS_SLOTS, COLLEGE_BRANCHES, COLLEGE_SECTIONS, generate_complete_timetable

    with timetable_app.app_context():
        department = Department.query.filter_by(code="CSE").first()
        if department is None:
            department = Department(name="Computer Science and Engineering", code="CSE")
            db.session.add(department)
            db.session.flush()

        user = User.query.filter_by(email="test.primary@campusmind.local").first()
        if user is None:
            user = User(name="Primary Faculty", email="test.primary@campusmind.local", role="FACULTY")
            user.set_password("faculty123")
            db.session.add(user)
            db.session.flush()

        faculty = Faculty.query.filter_by(employee_id="TEST-001").first()
        if faculty is None:
            faculty = Faculty(user_id=user.id, department_id=department.id, employee_id="TEST-001", designation="Lecturer")
            db.session.add(faculty)
            db.session.flush()
        else:
            faculty.user_id = user.id
            faculty.department_id = department.id
            faculty.designation = "Lecturer"

        subject = Subject.query.filter_by(code="DMGT").first()
        if subject is None:
            subject = Subject(code="DMGT", name="Discrete Mathematics & Graph Theory", department_id=department.id, faculty_id=faculty.id)
            db.session.add(subject)
        else:
            subject.name = "Discrete Mathematics & Graph Theory"
            subject.department_id = department.id
            subject.faculty_id = faculty.id
        db.session.flush()
        if faculty not in subject.faculty_members:
            subject.faculty_members.append(faculty)
        for branch_code in COLLEGE_BRANCHES:
            branch_department = Department.query.filter_by(code=branch_code).first()
            if branch_department is None:
                branch_department = Department(name=f"{branch_code} Department", code=branch_code)
                db.session.add(branch_department)
                db.session.flush()
            if not Subject.query.filter_by(department_id=branch_department.id).first():
                core_user = User(
                    name=f"{branch_code} Core Faculty",
                    email=f"core.{branch_code.lower()}@campusmind.local",
                    role="FACULTY",
                )
                core_user.set_password("faculty123")
                db.session.add(core_user)
                db.session.flush()
                core_faculty = Faculty(
                    user_id=core_user.id,
                    department_id=branch_department.id,
                    employee_id=f"{branch_code}-CORE",
                    designation="Lecturer",
                )
                db.session.add(core_faculty)
                db.session.flush()
                db.session.add(Subject(
                    code=f"{branch_code}-CORE",
                    name=f"{branch_code} Core Subject",
                    department_id=branch_department.id,
                    faculty_id=core_faculty.id,
                ))
        db.session.commit()

        generate_complete_timetable()
        faculty_ids = {item.id for item in subject.faculty_members}
        rows = Timetable.query.filter_by(day="Monday", time_slot=CLASS_SLOTS[0], subject_id=subject.id).all()
        assert len(rows) == len(COLLEGE_SECTIONS)
        assert len({item.faculty_id for item in rows}) == len(rows)

        generate_complete_timetable()
        assert {item.id for item in subject.faculty_members} == faculty_ids

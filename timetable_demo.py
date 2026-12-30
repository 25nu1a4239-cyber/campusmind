from models import Department, Subject, TimetableDemoFaculty, TimetableDemoStudent, TimetableMaster, db
from timetable import CLASS_SLOTS, DAYS, TIME_LABELS


FACULTY_NAMES = ("Dr. Rahul Kumar", "Priya Sharma", "Arjun Rao", "Anjali Devi", "S. Kiran", "Ravi Teja")


def seed_timetable_demo():
    if TimetableDemoStudent.query.count() or TimetableMaster.query.count():
        return
    departments = Department.query.order_by(Department.code).all()
    if not departments:
        return
    faculty_by_branch = {}
    for index, department in enumerate(departments):
        faculty = TimetableDemoFaculty(name=FACULTY_NAMES[index % len(FACULTY_NAMES)], branch=department.code)
        db.session.add(faculty)
        db.session.flush()
        faculty_by_branch[department.code] = faculty

    sample_number = 1
    for department in departments:
        for section in ("A", "B"):
            db.session.add(TimetableDemoStudent(name=f"Timetable Student {sample_number}", roll_number=f"TM{sample_number:03d}", branch=department.code, year=2, section=section))
            sample_number += 1
        subjects = Subject.query.filter_by(department_id=department.id).order_by(Subject.code).all()
        if not subjects:
            continue
        faculty = faculty_by_branch[department.code]
        for day_index, day in enumerate(DAYS):
            for slot_index, slot in enumerate(CLASS_SLOTS):
                subject = subjects[(day_index + slot_index) % len(subjects)]
                section = "A" if day_index % 2 == 0 else "B"
                db.session.add(TimetableMaster(branch=department.code, year=2, section=section, day=day, period=f"P{slot_index + 1 if slot_index < 4 else slot_index + 2}", time_slot=slot, subject=subject.name, faculty_id=faculty.id, room=f"{department.code}-2{index if (index := day_index % 3) else 1:02d}"))
    db.session.commit()


def demo_entries(branch, year, section, faculty_id=None):
    query = TimetableMaster.query.filter_by(branch=branch, year=year, section=section)
    if faculty_id:
        query = query.filter_by(faculty_id=faculty_id)
    return query.order_by(TimetableMaster.day, TimetableMaster.time_slot).all()


def demo_days():
    return DAYS


def demo_time_labels():
    return TIME_LABELS
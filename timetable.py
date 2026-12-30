from datetime import date, datetime, timedelta

from sqlalchemy import inspect, text


DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
TIME_SLOTS = (
    ("09:00-09:50", "9:00 - 9:50"),
    ("09:50-10:40", "9:50 - 10:40"),
    ("10:40-11:30", "10:40 - 11:30"),
    ("11:30-12:20", "11:30 - 12:20"),
    ("12:20-13:10", "12:20 - 1:10"),
    ("13:10-14:00", "1:10 - 2:00"),
    ("14:00-14:50", "2:00 - 2:50"),
    ("14:50-15:40", "2:50 - 3:40"),
)
CLASS_SLOTS = tuple(slot[0] for slot in TIME_SLOTS if slot[0] != "12:20-13:10")
LUNCH_SLOT = "12:20-13:10"
TIME_LABELS = dict(TIME_SLOTS)
COLLEGE_BRANCHES = ("CSE", "CSE(AIML)", "CSM", "CSD", "ECE", "EEE", "IT", "MECH", "CIVIL", "BA", "DM")
COLLEGE_SECTIONS = ("A", "B", "C")
COLLEGE_ROOMS = tuple([f"R-10{i}" for i in range(1, 6)] + [f"R-20{i}" for i in range(1, 6)] + [f"LAB-{i}" for i in range(1, 5)] + [f"R-30{i}" for i in range(1, 5)] + [f"R-40{i}" for i in range(1, 5)] + [f"R-50{i}" for i in range(1, 5)] + [f"R-60{i}" for i in range(1, 8)])


def timetable_grid(entries):
    return {(entry.day, entry.time_slot): entry for entry in entries}


def _is_placeholder_subject(subject):
    return subject.code.startswith("TT") or subject.name.startswith("College Core ")


def ensure_college_catalog():
    from models import Department, Subject, Timetable, db

    for code in COLLEGE_BRANCHES:
        if Department.query.filter_by(code=code).first() is None:
            db.session.add(Department(name=code, code=code))
    db.session.flush()
    for subject in Subject.query.all():
        if subject.faculty is not None and subject.faculty not in subject.faculty_members:
            subject.faculty_members.append(subject.faculty)
    for entry in Timetable.query.all():
        if entry.subject_record and entry.faculty not in entry.subject_record.faculty_members:
            entry.subject_record.faculty_members.append(entry.faculty)
    db.session.commit()


def _ensure_subject_faculty_capacity(subject, required_count):
    from models import Faculty, User, db

    if subject.faculty is not None and subject.faculty not in subject.faculty_members:
        subject.faculty_members.append(subject.faculty)
    while len(subject.faculty_members) < required_count:
        index = len(subject.faculty_members) + 1
        employee_id = f"FAC-{subject.code}-{index:02d}"
        while Faculty.query.filter_by(employee_id=employee_id).first() is not None:
            index += 1
            employee_id = f"FAC-{subject.code}-{index:02d}"
        email_index = Faculty.query.count()
        email = "faculty@campusmind.local" if email_index == 0 else f"faculty{email_index}@campusmind.local"
        while User.query.filter_by(email=email).first() is not None:
            email_index += 1
            email = f"faculty{email_index}@campusmind.local"
        user = User(name=f"Demo {subject.code} Faculty {index}", email=email, role="FACULTY")
        user.set_password("faculty123")
        db.session.add(user)
        db.session.flush()
        faculty = Faculty(user_id=user.id, department_id=subject.department_id, employee_id=employee_id, designation="Demo Lecturer")
        db.session.add(faculty)
        db.session.flush()
        subject.faculty_members.append(faculty)


def generate_complete_timetable():
    from models import Department, Subject, Timetable, db

    subject_catalog = {}
    for branch in COLLEGE_BRANCHES:
        department = Department.query.filter_by(code=branch).first()
        subjects = []
        if department:
            subjects = [
                subject for subject in Subject.query.filter_by(department_id=department.id).order_by(Subject.id).all()
                if subject.faculty_id and not _is_placeholder_subject(subject)
            ]
        if not subjects:
            raise ValueError(f"A subject with an assigned faculty member is required for branch {branch}.")
        subject_catalog[branch] = subjects
    sections = [(branch, section) for branch in COLLEGE_BRANCHES for section in COLLEGE_SECTIONS]
    planned = {}
    for day_index, day in enumerate(DAYS):
        for slot_index, time_slot in enumerate(CLASS_SLOTS):
            for section_index, (branch, section) in enumerate(sections):
                subjects = subject_catalog[branch]
                subject = subjects[(COLLEGE_SECTIONS.index(section) + slot_index + day_index) % len(subjects)]
                planned.setdefault((day, time_slot, subject.id), 0)
                planned[(day, time_slot, subject.id)] += 1
    for subjects in subject_catalog.values():
        for subject in subjects:
            required_count = max(
                (count for (day, time_slot, subject_id), count in planned.items() if subject_id == subject.id),
                default=1,
            )
            _ensure_subject_faculty_capacity(subject, required_count)
    db.session.flush()
    Timetable.query.delete()
    for day_index, day in enumerate(DAYS):
        for slot_index, time_slot in enumerate(CLASS_SLOTS):
            for section_index, (branch, section) in enumerate(sections):
                subjects = subject_catalog[branch]
                subject_index = (COLLEGE_SECTIONS.index(section) + slot_index + day_index) % len(subjects)
                subject = subjects[subject_index]
                occurrence = 0
                for prior_section in COLLEGE_SECTIONS[:COLLEGE_SECTIONS.index(section)]:
                    prior_subject = subjects[(COLLEGE_SECTIONS.index(prior_section) + slot_index + day_index) % len(subjects)]
                    if prior_subject.id == subject.id:
                        occurrence += 1
                faculty = subject.faculty_members[occurrence]
                room = COLLEGE_ROOMS[section_index % len(COLLEGE_ROOMS)]
                db.session.add(Timetable(day=day, time_slot=time_slot, subject_id=subject.id, subject=subject.name, faculty_id=faculty.id, branch=branch, section=section, room=room))
    db.session.commit()


def ensure_timetable_schema():
    from models import Subject, Timetable, db

    columns = {column["name"] for column in inspect(db.engine).get_columns("timetable")}
    if "branch" not in columns:
        db.session.execute(text("ALTER TABLE timetable ADD COLUMN branch VARCHAR(40) NOT NULL DEFAULT 'CSE'"))
        db.session.commit()
    if "subject_id" not in columns:
        db.session.execute(text("ALTER TABLE timetable ADD COLUMN subject_id INTEGER"))
        db.session.commit()
    with db.session.no_autoflush:
        entries = Timetable.query.all()
        for entry in entries:
            if not entry.branch or entry.branch == "CSE":
                entry.branch = entry.faculty.department.code
            if entry.subject_id is None:
                subject = Subject.query.filter_by(name=entry.subject, faculty_id=entry.faculty_id).first()
                if subject:
                    entry.subject_id = subject.id
    db.session.commit()


def week_dates(offset=0, today=None):
    anchor = today or date.today()
    monday = anchor - timedelta(days=anchor.weekday()) + timedelta(days=offset * 7)
    return [(day, monday + timedelta(days=index)) for index, day in enumerate(DAYS)]


def current_status(now=None):
    moment = now or datetime.now()
    day = DAYS[moment.weekday()] if moment.weekday() < len(DAYS) else None
    minutes = moment.hour * 60 + moment.minute
    if day is None:
        return {"kind": "completed", "day": None, "slot": None, "label": "No classes scheduled today."}
    if minutes < 9 * 60:
        return {"kind": "before", "day": day, "slot": None, "label": "College hours begin at 9:00 AM."}
    if 12 * 60 + 20 <= minutes < 13 * 60 + 10:
        return {"kind": "lunch", "day": day, "slot": LUNCH_SLOT, "label": "🍱 CURRENTLY LUNCH BREAK"}
    for slot in CLASS_SLOTS:
        start, end = (int(value[:2]) * 60 + int(value[3:]) for value in slot.split("-"))
        if start <= minutes < end:
            return {"kind": "class", "day": day, "slot": slot, "label": "CURRENT"}
    return {"kind": "completed", "day": day, "slot": None, "label": "College hours completed."}
def class_period_status(entries, now=None):
    moment = now or datetime.now()
    status = current_status(moment)
    today_entries = {entry.time_slot: entry for entry in entries if entry.day == status["day"]}
    current_entry = today_entries.get(status["slot"]) if status["kind"] == "class" else None
    minutes = moment.hour * 60 + moment.minute
    next_entry = None
    if status["day"]:
        for slot in CLASS_SLOTS:
            start_value = slot.split("-", 1)[0]
            start = int(start_value[:2]) * 60 + int(start_value[3:])
            if start > minutes and slot in today_entries:
                next_entry = today_entries[slot]
                break
    return status, current_entry, next_entry


def _add_demo_entries(faculty_by_department):
    from models import Subject, Timetable, db

    rooms = {"CSE": "Room 204", "BA": "Room 305", "DM": "Studio 1"}
    for department_code, faculties in faculty_by_department.items():
        if not isinstance(faculties, (list, tuple, set)):
            faculties = [faculties]
        subjects = Subject.query.filter_by(department_id=faculties[0].department_id).order_by(Subject.code).all() if faculties else []
        if not subjects:
            continue
        for subject_index, subject in enumerate(subjects):
            if subject.faculty is None:
                continue
            for section_index, section in enumerate(("A", "B")):
                position = subject_index * 2 + section_index
                day = DAYS[position % len(DAYS)]
                time_slot = CLASS_SLOTS[(position // len(DAYS)) % len(CLASS_SLOTS)]
                room = f"{rooms[department_code]}-{section}"
                db.session.add(Timetable(day=day, time_slot=time_slot, subject_id=subject.id, subject=subject.name, faculty_id=subject.faculty_id, branch=department_code, section=section, room=room))


def seed_demo_timetable(faculty_by_department):
    from models import Timetable

    if Timetable.query.count():
        return
    _add_demo_entries(faculty_by_department)


def ensure_demo_timetable(faculty_by_department):
    from models import Faculty, Subject, Timetable, db

    expected = len(COLLEGE_BRANCHES) * len(COLLEGE_SECTIONS) * len(DAYS) * len(CLASS_SLOTS)
    entries = Timetable.query.all()
    slot_keys = [(entry.day, entry.time_slot, entry.faculty_id) for entry in entries]
    section_keys = [(entry.day, entry.time_slot, entry.branch, entry.section) for entry in entries]
    room_keys = [(entry.day, entry.time_slot, entry.room) for entry in entries]
    configured_sections = {(branch, section) for branch in COLLEGE_BRANCHES for section in COLLEGE_SECTIONS}
    valid = (
        len(entries) == expected
        and {(entry.branch, entry.section) for entry in entries} == configured_sections
        and all(entry.subject_record and not _is_placeholder_subject(entry.subject_record) for entry in entries)
        and all(entry.subject_id and entry.subject_record and entry.faculty in entry.subject_record.faculty_members for entry in entries)
        and len(slot_keys) == len(set(slot_keys))
        and len(section_keys) == len(set(section_keys))
        and len(room_keys) == len(set(room_keys))
    )
    if not valid:
        generate_complete_timetable()
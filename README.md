# CampusMindECAP

> Don't just show student data. Understand it. Predict it. Act on it.

A hackathon-ready Flask prototype for student success. It combines SQLite-backed student profiles, a scikit-learn early-warning model, recommendations, Plotly visualizations, and an optional LLM coach.

## Setup

1. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env`. Set `SECRET_KEY`; leave `LLM_API_KEY` empty for local demo mode, or provide an OpenAI-compatible key and optional model/base URL.

For deployment, use a long random `SECRET_KEY`, set `DEMO_MODE=false`, set `SESSION_COOKIE_SECURE=true`, and terminate HTTPS at the reverse proxy. The application rejects startup with demo mode disabled when no secret key is configured. Debug mode is disabled by default; only set `FLASK_DEBUG=true` for local development.

4. Initialize and seed the demo database. This command intentionally resets the SQLite prototype so it can be rerun safely with a clean relational dataset:

   ```powershell
   python seed_data.py
   ```

5. Run the app:

   ```powershell
   python app.py
   ```

Open http://127.0.0.1:5000 and use the role-specific login cards on the landing page.

Faculty demo credentials (seeded in SQLite): usernames `faculty@campusmind.local`, `faculty1@campusmind.local` through `faculty7@campusmind.local`; all use password `faculty123`.
Admin demo credentials (seeded in SQLite): `admin@campusmind.local` / `admin123`.
Student demo credentials: roll number `25NU1A4201` / password `webcap`.

With `DEMO_MODE=true`, an empty SQLite database is automatically populated on first startup. The shared shell displays a `DEMO DATA` badge, and the seeded workflow is ready without manual database editing. Run `python seed_data.py` when you need to reset the demo database before a presentation.

The login page now uses separate routes: `/admin/login`, `/faculty/login`, and `/student/login`. Each route authenticates only the expected role and rejects wrong-role access with `Please use the correct login portal for your account.`. Passwords are stored only as Werkzeug password hashes. Faculty dashboards and student profiles are limited to the faculty member's department; admins can access college-wide analytics.

After login, students go to `/student/dashboard`, faculty go to `/faculty/dashboard`, and admins go to `/admin/dashboard`. Unauthorized role access returns `403` with a friendly page.

The schema in `models.py` includes users, students, faculty, departments, subjects, attendance, marks, assignments, skills, career goals, student skills, risk predictions, recommendations, notifications, and chat history. All dashboard values are loaded through Flask routes and SQLAlchemy relationships.

## Academic risk prototype

The Random Forest model in `ml_model.py` uses attendance percentage, internal marks, assignment completion, previous average, subject average, and recent performance trend. It saves its demo-trained artifact to `risk_model.joblib` and returns `LOW`, `MEDIUM`, or `HIGH` at `/api/predict-risk` for an authenticated student. The result is a hackathon prototype trained on demo data, not a guaranteed academic prediction or a medical assessment.

The student planner at `/student/study-plan` generates seven persisted tasks from the student's weakest subjects, recent marks, attendance, pending assignments, and primary career goal. Each task is limited to a practical study block and can be marked complete; progress is stored in SQLite.

Faculty and admins can create original, data-configured question papers at `/faculty/question-paper-generator`. The generator supports subject/unit/topic selection, exam type, duration, total marks, question count, difficulty, question types, Bloom level, and optional section mark distributions. It uses the existing server-side `LLM_API_KEY` integration when configured and otherwise uses a local topic-driven fallback; no API key is sent to the browser. Paper quality checks cover counts, marks, duplicate text, topic coverage, unit coverage, difficulty, Bloom, and question types. Draft papers can be edited, finalized, duplicated, printed, or exported through the browser's Save as PDF dialog. History is available at `/faculty/question-papers` and reusable saved questions at `/faculty/question-bank`.

The student assistant is available at `/student/ai-assistant`. It sends the logged-in student's stored signals, assignments, skills, career goal, and study plan to the configured LLM server-side, and stores each exchange in `ChatHistory`. Set `LLM_API_KEY` in `.env`; it is never rendered into HTML or browser JavaScript.

Faculty users can access `/faculty/dashboard` for department-scoped student analytics, filters, risk/trend summaries, and academic profiles. Student profiles and `/faculty/students/<student_id>/ai-insight` enforce the faculty member's department authorization; unauthorized student records return `403`.

Admins can access `/admin/dashboard` for college-wide metrics, department/year/section/risk filters, six Plotly aggregate charts, and the Students Requiring Attention queue. `POST /admin/ai-insight` generates an aggregate CampusMind insight from the currently filtered SQLite data.

Admin-only Campus Pulse is available at `/admin/campus-pulse`. It shows academic health, attendance trend, career readiness, aggregate students-at-risk, challenging subjects, and department performance with Plotly charts. `POST /admin/campus-pulse/insight` returns a concise aggregate summary; no individual student names, roll numbers, or profile records are passed to the page.

The admin-only Campus Command Center is available at `/admin/campus-command-center`. It reuses stored students, attendance, marks, assignments, risk predictions, faculty, departments, and career-twin readiness to calculate a transparent campus score, evidence-backed insights, department drill-downs, Plotly trends, and the data-grounded Ask CampusMind panel. Historical assignment and placement trend charts show `Data unavailable` when the database has no dated history for those domains; no values are fabricated.

The admin-only AI What-If Campus Simulator is available at `/admin/what-if-simulator`, with saved scenarios at `/admin/what-if-simulator/history`. It filters the existing student records by campus, department, or section and simulates changes to attendance, marks, assignment completion, academic performance, or placement skill assessment. With enough varied records it uses Linear Regression and reports held-out MAE, RMSE, and R²; otherwise it uses a statistical fallback and displays the limitation. Simulated risk and performance values are estimates of observed relationships, not guaranteed outcomes or causal claims. Remedial Support remains `Data unavailable` when no corresponding dataset exists.

The admin-only AI Early Warning radar is available at `/admin/early-warning`, with persisted alert history at `/admin/early-warning/history` and detail drill-downs at `/admin/early-warning/<alert_id>`. It compares recorded attendance date periods, ordered mark records, and unusual daily attendance rates using threshold checks and Isolation Forest. Assignment-decline alerts are not generated because the current assignment model has no dated completion history. Alerts require minimum historical records, include supporting evidence, and can be marked `NEW`, `INVESTIGATING`, `RESOLVED`, or `DISMISSED` by an admin.

The admin-only AI Intervention Planner is available at `/admin/intervention-planner`. It turns stored risk or early-warning evidence into a reviewed plan, recommends rule-based academic actions, assigns an existing faculty account, and keeps a timeline of creation, approval, progress, and measurement. Plans remain `PLANNED` until an admin approves them. Outcome measurement compares the captured before snapshot with current stored scope metrics and reports `POSITIVE`, `NEUTRAL`, `NEEDS_REVIEW`, or `INSUFFICIENT_DATA`; it never claims causation or fabricates improvement.

Faculty attendance entry is available at `/faculty/attendance`. Faculty see the students in their authorized department, choose one assigned subject, and can save attendance only for the server's current date. The faculty dashboard includes a direct `Record Today's Attendance` action and `Logout` button.

The Time Table module is available from the shared navigation at `/student/timetable`, `/faculty/timetable`, and `/admin/timetable`. It uses the existing `Student.section` and `Faculty` records, keeps lunch fixed at 12:20 PM-1:10 PM, validates the seven class slots, and rejects faculty, section, or room conflicts. Demo mode seeds recurring CSE, Business Analytics, and Design timetable entries.

## AI student feedback generator

Faculty can open `/faculty/student-feedback` to search the student roster, inspect an academic snapshot built from stored attendance, marks, assignments, performance trend, and risk data, and generate a structured feedback draft. Feedback generation supports type, tone, length, and assigned-subject context. The external AI receives only the selected student's academic snapshot; when the API is unavailable, a data-grounded local fallback is used.

The workflow is human-in-the-loop: generated feedback starts as `DRAFT`, saving an edited draft changes it to `REVIEWED`, and only faculty can `FINALIZED` it. Faculty history is available at `/faculty/student-feedback/history`, with server-side ownership checks for view, edit, delete, and finalize actions. Students can access `/student/feedback` and the dashboard panel, but only see finalized feedback belonging to themselves. Drafts never appear in student views.

## Notes

The ML model is intentionally a small, explainable prototype trained on generated examples. Its output is a support signal, not an automated decision. The LLM integration reads credentials only from environment variables and falls back to local guidance when no key is configured.

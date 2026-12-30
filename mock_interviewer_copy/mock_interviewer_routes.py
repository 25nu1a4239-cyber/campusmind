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


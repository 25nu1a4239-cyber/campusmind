from app import create_app, User


def test_admin_ai_insight_risk_filter_works():
    app = create_app()

    with app.app_context():
        admin = User.query.filter_by(role="ADMIN").first()
        assert admin is not None

    with app.test_client() as client:
        login_page = client.get("/admin/login")
        assert login_page.status_code == 200
        with client.session_transaction() as session:
            csrf_token = session["csrf_token"]
        login_response = client.post(
            "/admin/login",
            data={
                "username": admin.email,
                "password": "admin123",
                "csrf_token": csrf_token,
            },
        )
        assert login_response.status_code in (302, 200)
        response = client.post(
            "/admin/ai-insight?risk=LOW",
            headers={"X-CSRFToken": csrf_token},
        )

        assert response.status_code == 200
        payload = response.get_json()
        assert "insight" in payload

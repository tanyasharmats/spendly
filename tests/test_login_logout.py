import pytest

from database.db import create_user, get_db

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
BAD_CREDENTIALS = "Incorrect email or password."
MISSING_FIELDS = "Please fill in all fields."


def assert_signed_in(client, name="Demo User"):
    page = client.get("/terms").text
    assert name in page
    assert "Sign out" in page
    assert "Get started" not in page


def assert_signed_out(client):
    page = client.get("/terms").text
    assert "Sign out" not in page
    assert "Get started" in page


def assert_rejected(client, response, status, message):
    assert response.status_code == status
    assert message in response.text
    assert_signed_out(client)


def count_users():
    conn = get_db()
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()


def test_login_redirects_and_persists_across_pages(client):
    assert_signed_out(client)
    response = client.post("/login", data=DEMO)
    assert response.status_code == 302
    assert response.location == "/profile"

    for path in ["/", "/terms", "/privacy"]:
        page = client.get(path).text
        assert "Demo User" in page
        assert "Sign out" in page
        assert "Get started" not in page


def test_session_holds_only_the_user_id(client):
    client.post("/login", data=DEMO)
    with client.session_transaction() as session:
        assert list(session) == ["user_id"]


def test_email_ignores_case_and_surrounding_spaces(client):
    client.post("/login", data={**DEMO, "email": " DEMO@Spendly.com "})
    assert_signed_in(client)


def test_registered_user_can_sign_in(client):
    account = {"email": "Asha@Example.com", "password": "  s3cret-pass "}
    client.post("/register", data={**account, "name": "Asha Rao"})
    assert_signed_out(client)
    client.post("/login", data=account)
    assert_signed_in(client, "Asha Rao")


@pytest.mark.parametrize(
    "changes",
    [
        {"password": "wrong-password"},
        {"password": " demo123 "},
        {"email": "nobody@example.com"},
        {"email": "' OR '1'='1"},
    ],
)
def test_wrong_credentials_are_rejected(client, changes):
    response = client.post("/login", data={**DEMO, **changes})
    assert_rejected(client, response, 401, BAD_CREDENTIALS)


@pytest.mark.parametrize("field", ["email", "password"])
def test_missing_field_is_rejected(client, field):
    data = {key: value for key, value in DEMO.items() if key != field}
    assert_rejected(client, client.post("/login", data=data), 400, MISSING_FIELDS)


@pytest.mark.parametrize("field, value", [("email", ""), ("email", "   "), ("password", "")])
def test_blank_field_is_rejected(client, field, value):
    response = client.post("/login", data={**DEMO, field: value})
    assert_rejected(client, response, 400, MISSING_FIELDS)


def test_error_refills_email_but_not_password(client):
    response = client.post("/login", data={**DEMO, "password": "wrong-password"})
    assert 'value="demo@spendly.com"' in response.text
    assert "wrong-password" not in response.text


def test_logout_signs_out(client):
    client.post("/login", data=DEMO)
    response = client.post("/logout")
    assert response.status_code == 302
    assert response.location == "/login"
    assert_signed_out(client)


def test_logout_when_signed_out_is_harmless(client):
    response = client.post("/logout")
    assert response.status_code == 302
    assert response.location == "/login"


def test_get_logout_does_not_sign_out(client):
    client.post("/login", data=DEMO)
    assert client.get("/logout").status_code == 405
    assert_signed_in(client)


@pytest.mark.parametrize("path", ["/login", "/register"])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_auth_pages_redirect_when_signed_in(client, path, method):
    client.post("/login", data=DEMO)
    data = {"name": "Asha Rao", "email": "asha@example.com", "password": "s3cret-pass"}
    response = client.open(path, method=method, data=data)
    assert response.status_code == 302
    assert response.location == "/profile"
    assert count_users() == 1
    assert_signed_in(client)


def test_deleted_user_is_signed_out(client):
    user_id = create_user("Asha Rao", "asha@example.com", "s3cret-pass")
    client.post("/login", data={"email": "asha@example.com", "password": "s3cret-pass"})
    assert_signed_in(client, "Asha Rao")

    conn = get_db()
    try:
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()

    assert_signed_out(client)
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_html_in_name_is_escaped_in_navbar(client):
    create_user("<script>alert(1)</script>", "asha@example.com", "s3cret-pass")
    client.post("/login", data={"email": "asha@example.com", "password": "s3cret-pass"})
    page = client.get("/").text
    assert "<script>alert(1)" not in page
    assert "&lt;script&gt;alert(1)" in page

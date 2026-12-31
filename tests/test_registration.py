import pytest
from werkzeug.security import check_password_hash

from database.db import get_db

VALID = {
    "name": "Asha Rao",
    "email": "asha@example.com",
    "password": "s3cret-pass",
}
CONFIRMATION = "Account created. Please sign in."


def fetch_users():
    conn = get_db()
    try:
        return conn.execute("SELECT * FROM users ORDER BY id").fetchall()
    finally:
        conn.close()


def assert_rejected(response, status, message):
    assert response.status_code == status
    assert message in response.text
    # Only the seeded demo user exists.
    assert len(fetch_users()) == 1


def test_get_shows_empty_form(client):
    response = client.get("/register")
    assert response.status_code == 200
    assert "Create your account" in response.text
    assert "auth-error" not in response.text
    assert response.text.count('value=""') == 2


def test_valid_registration_creates_user(client):
    response = client.post(
        "/register",
        data={**VALID, "name": "  Asha Rao ", "email": " Asha@Example.com "},
    )
    assert response.status_code == 302
    assert response.location == "/login?registered=1"

    users = fetch_users()
    assert len(users) == 2
    user = users[-1]
    assert user["name"] == "Asha Rao"
    assert user["email"] == "asha@example.com"
    assert user["created_at"]
    assert user["password_hash"] != VALID["password"]
    assert check_password_hash(user["password_hash"], VALID["password"])


def test_confirmation_only_shown_after_registering(client):
    response = client.post("/register", data=VALID, follow_redirects=True)
    assert CONFIRMATION in response.text
    assert CONFIRMATION not in client.get("/login").text


@pytest.mark.parametrize("field", ["name", "email", "password"])
def test_missing_field_is_rejected(client, field):
    data = {key: value for key, value in VALID.items() if key != field}
    assert_rejected(client.post("/register", data=data), 400, "Please fill in all fields.")


@pytest.mark.parametrize(
    "field, value", [("name", ""), ("name", "   "), ("email", "   "), ("password", "")]
)
def test_blank_field_is_rejected(client, field, value):
    response = client.post("/register", data={**VALID, field: value})
    assert_rejected(response, 400, "Please fill in all fields.")


@pytest.mark.parametrize("email", ["abc", "abc@def", "a@@b.com", "a b@c.com", "@b.com"])
def test_malformed_email_is_rejected(client, email):
    response = client.post("/register", data={**VALID, "email": email})
    assert_rejected(response, 400, "Please enter a valid email address.")


def test_seven_character_password_is_rejected(client):
    response = client.post("/register", data={**VALID, "password": "1234567"})
    assert_rejected(response, 400, "Password must be at least 8 characters.")


def test_eight_character_password_is_accepted(client):
    response = client.post("/register", data={**VALID, "password": "12345678"})
    assert response.status_code == 302


def test_password_whitespace_is_preserved(client):
    client.post("/register", data={**VALID, "password": "  spaced  "})
    assert check_password_hash(fetch_users()[-1]["password_hash"], "  spaced  ")


def test_duplicate_email_is_rejected_ignoring_case(client):
    response = client.post("/register", data={**VALID, "email": "DEMO@spendly.com"})
    assert_rejected(response, 409, "An account with this email already exists.")


@pytest.mark.parametrize("email", ["abc@def", "demo@spendly.com"])
def test_error_refills_name_and_email_but_not_password(client, email):
    response = client.post("/register", data={**VALID, "email": email})
    assert 'value="Asha Rao"' in response.text
    assert f'value="{email}"' in response.text
    assert VALID["password"] not in response.text


def test_sql_in_name_is_stored_as_text(client):
    name = "Robert'); DROP TABLE users;--"
    client.post("/register", data={**VALID, "name": name})
    assert fetch_users()[-1]["name"] == name


def test_html_in_name_is_escaped(client):
    name = '"><script>alert(1)</script>'
    response = client.post("/register", data={**VALID, "name": name, "email": "bad"})
    assert "<script>alert(1)" not in response.text
    assert "&lt;script&gt;alert(1)" in response.text

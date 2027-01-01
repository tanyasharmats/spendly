import re
from datetime import datetime
from pathlib import Path

from database.db import create_user, verify_user

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "profile.html"


def get_profile(client):
    client.post("/login", data=DEMO)
    response = client.get("/profile")
    assert response.status_code == 200
    return response.text


def test_signed_out_user_is_redirected_to_login(client):
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.location == "/login"


def test_shows_user_card(client):
    page = get_profile(client)
    assert '<h1 class="profile-name">Demo User</h1>' in page
    assert "demo@spendly.com" in page
    created_at = datetime.fromisoformat(verify_user(**DEMO)["created_at"])
    assert f"Member since {created_at:%B %Y}" in page


def test_shows_summary_stats(client):
    values = re.findall(r'class="profile-stat-value">([^<]+)<', get_profile(client))
    assert values == ["₹6,799.00", "8", "Shopping"]


def test_transactions_and_categories_add_up_to_the_total(client):
    page = get_profile(client)
    rows = re.findall(r'<td class="profile-amount">₹([\d,.]+)<', page)
    totals = re.findall(r'<span class="profile-amount">₹([\d,.]+)<', page)
    assert len(rows) == 8
    assert len(totals) == 7
    for amounts in (rows, totals):
        assert sum(float(amount.replace(",", "")) for amount in amounts) == 6799


def test_every_category_has_a_color_class(client):
    page = get_profile(client)
    css = client.get("/static/css/style.css").text
    used = set(re.findall(r"cat-[a-z]+", page.split("</head>")[1]))
    assert len(used) == 7
    for name in used:
        assert f".{name} {{" in css


def test_navbar_shows_signed_in_user_and_links_to_profile(client):
    create_user("Asha Rao", "asha@example.com", "s3cret-pass")
    client.post("/login", data={"email": "asha@example.com", "password": "s3cret-pass"})
    page = client.get("/profile").text
    assert '<a href="/profile" class="nav-user">Asha Rao</a>' in page
    assert "Sign out" in page


def test_template_has_no_hex_colors_or_inline_styles():
    source = TEMPLATE.read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", source)
    assert "style=" not in source

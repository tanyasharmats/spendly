"""Tests for the profile page's queries, and for the page showing their results."""

import re
from datetime import date

import pytest

from database import queries
from database.db import create_user, get_db, verify_user

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
ASHA = {"email": "asha@example.com", "password": "s3cret-pass"}
NO_EXPENSES = {"total_spent": 0, "transaction_count": 0, "top_category": "—"}


def add_expense(user_id, amount, category="Food", day="2026-03-08", description="Lunch"):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description),
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def demo_id(app):
    return verify_user(**DEMO)["id"]


@pytest.fixture
def asha_id(app):
    """A second user, with no expenses."""
    return create_user("Asha Rao", **ASHA)


def get_profile(client, user):
    client.post("/login", data=user)
    response = client.get("/profile")
    assert response.status_code == 200
    return response.text


def get_stats(page):
    return re.findall(r'class="profile-stat-value">([^<]+)<', page)


# ------------------------------------------------------------------ #
# Queries                                                             #
# ------------------------------------------------------------------ #

def test_user(asha_id):
    conn = get_db()
    try:
        conn.execute(
            "UPDATE users SET created_at = '2026-01-31 10:00:00' WHERE id = ?", (asha_id,)
        )
        conn.commit()
    finally:
        conn.close()
    assert queries.get_user_by_id(asha_id) == {
        "name": "Asha Rao",
        "email": "asha@example.com",
        "member_since": "January 2026",
    }


def test_unknown_user(app):
    assert queries.get_user_by_id(9999) is None


def test_stats(demo_id):
    assert queries.get_summary_stats(demo_id) == {
        "total_spent": 6799,
        "transaction_count": 8,
        "top_category": "Shopping",
    }


def test_transactions_are_newest_first(demo_id):
    transactions = queries.get_recent_transactions(demo_id)
    month = date.today().strftime("%b %Y")
    assert [t["date"] for t in transactions] == [
        f"{day} {month}" for day in (27, 23, 19, 15, 11, 8, 5, 2)
    ]
    assert transactions[0] == {
        "date": f"27 {month}",
        "description": "Dinner with friends",
        "category": "Food",
        "amount": 780,
    }


def test_transactions_on_the_same_day_show_the_latest_added_first(asha_id):
    for description in ("first", "second", "third"):
        add_expense(asha_id, 10, description=description)
    transactions = queries.get_recent_transactions(asha_id)
    assert [t["description"] for t in transactions] == ["third", "second", "first"]


def test_transactions_are_limited_but_stats_count_all(asha_id):
    for day in range(1, 13):
        add_expense(asha_id, 10, day=f"2026-03-{day:02}")
    transactions = queries.get_recent_transactions(asha_id)
    assert len(transactions) == 10
    assert transactions[0]["date"] == "12 Mar 2026"
    assert len(queries.get_recent_transactions(asha_id, limit=3)) == 3
    assert queries.get_summary_stats(asha_id)["transaction_count"] == 12


def test_breakdown(demo_id):
    breakdown = queries.get_category_breakdown(demo_id)
    # Plain rounding gives Shopping 32 and a sum of 99; Shopping absorbs the rest.
    assert [(c["name"], c["amount"], c["pct"]) for c in breakdown] == [
        ("Shopping", 2200, 33),
        ("Bills", 1800, 26),
        ("Food", 1230, 18),
        ("Health", 650, 10),
        ("Entertainment", 499, 7),
        ("Other", 300, 4),
        ("Transport", 120, 2),
    ]
    assert all(isinstance(c["pct"], int) for c in breakdown)


def test_equal_categories_agree_on_the_top_one(asha_id):
    for category in ("Transport", "Bills", "Food"):
        add_expense(asha_id, 100, category)
    breakdown = queries.get_category_breakdown(asha_id)
    assert [(c["name"], c["pct"]) for c in breakdown] == [
        ("Bills", 34),
        ("Food", 33),
        ("Transport", 33),
    ]
    assert queries.get_summary_stats(asha_id)["top_category"] == "Bills"


def test_user_with_no_expenses(asha_id):
    assert queries.get_summary_stats(asha_id) == NO_EXPENSES
    assert queries.get_recent_transactions(asha_id) == []
    assert queries.get_category_breakdown(asha_id) == []


# ------------------------------------------------------------------ #
# Page                                                                #
# ------------------------------------------------------------------ #

def test_page_shows_demo_data(client):
    page = get_profile(client, DEMO)
    assert '<h1 class="profile-name">Demo User</h1>' in page
    assert "demo@spendly.com" in page
    assert get_stats(page) == ["₹6,799.00", "8", "Shopping"]
    assert page.index("Dinner with friends") < page.index("Groceries")
    percentages = re.findall(r'class="profile-percent">(\d+)%<', page)
    assert len(percentages) == 7
    assert sum(map(int, percentages)) == 100


def test_page_for_new_user(client, asha_id):
    page = get_profile(client, ASHA)
    assert '<h1 class="profile-name">Asha Rao</h1>' in page
    assert ">AR</div>" in page
    assert get_stats(page) == ["₹0.00", "0", "—"]
    assert '<td class="profile-date">' not in page
    assert "<progress" not in page
    assert "Demo User" not in page


def test_users_only_see_their_own_expenses(client, asha_id):
    add_expense(asha_id, 42.5, "Health", description="Vitamins")
    page = get_profile(client, ASHA)
    assert get_stats(page) == ["₹42.50", "1", "Health"]
    assert "Vitamins" in page
    assert "Dinner with friends" not in page

    client.post("/logout")
    page = get_profile(client, DEMO)
    assert get_stats(page) == ["₹6,799.00", "8", "Shopping"]
    assert "Vitamins" not in page


def test_missing_description_shows_a_dash(client, asha_id):
    add_expense(asha_id, 10, description=None)
    assert "<td>—</td>" in get_profile(client, ASHA)


def test_html_in_description_is_escaped(client, asha_id):
    add_expense(asha_id, 10, description="<b>Lunch</b>")
    page = get_profile(client, ASHA)
    assert "<b>Lunch</b>" not in page
    assert "&lt;b&gt;Lunch&lt;/b&gt;" in page


@pytest.mark.parametrize(
    "name, initials",
    [("Asha Rao", "AR"), ("asha", "A"), ("Asha Devi  Rao", "AR")],
)
def test_initials(app, name, initials):
    from app import get_initials

    assert get_initials(name) == initials

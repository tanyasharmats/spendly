"""Tests for the profile page's date filter."""

import re
from datetime import date

import pytest

from database import queries
from database.db import create_user, get_db, verify_user

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
ASHA = {"email": "asha@example.com", "password": "s3cret-pass"}
INVALID_DATE = "Please enter a valid date."
REVERSED_DATES = "The start date must be on or before the end date."


def add_expenses(user_id, *expenses):
    conn = get_db()
    try:
        conn.executemany(
            "INSERT INTO expenses (user_id, date, category, amount) VALUES (?, ?, ?, ?)",
            [(user_id, *expense) for expense in expenses],
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def asha_id(app):
    """A second user, with expenses on and around the edges of March 2026."""
    user_id = create_user("Asha Rao", **ASHA)
    add_expenses(
        user_id,
        ("2026-02-28", "Food", 1),
        ("2026-03-01", "Bills", 20),
        ("2026-03-15", "Health", 20),
        ("2026-03-31", "Transport", 20),
        ("2026-04-01", "Shopping", 1000),
    )
    return user_id


def get_profile(client, user, status=200, **params):
    client.post("/login", data=user)
    response = client.get("/profile", query_string=params)
    assert response.status_code == status
    return response.text


def get_stats(page):
    return re.findall(r'class="profile-stat-value">([^<]+)<', page)


def get_active_presets(page):
    return re.findall(r'is-active" aria-current="true">([^<]+)<', page)


def get_field(page, name):
    return re.search(rf'name="{name}"[^>]* value="([^"]*)"', page).group(1)


# ------------------------------------------------------------------ #
# Queries                                                             #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize(
    "date_from, date_to, days",
    [
        (None, None, ["1 Apr", "31 Mar", "15 Mar", "1 Mar", "28 Feb"]),
        ("2026-03-01", "2026-03-31", ["31 Mar", "15 Mar", "1 Mar"]),
        ("2026-03-15", None, ["1 Apr", "31 Mar", "15 Mar"]),
        (None, "2026-03-01", ["1 Mar", "28 Feb"]),
        ("2026-03-15", "2026-03-15", ["15 Mar"]),
        ("2025-01-01", "2025-12-31", []),
    ],
)
def test_every_query_uses_the_range(asha_id, date_from, date_to, days):
    dates = {"date_from": date_from, "date_to": date_to}
    transactions = queries.get_recent_transactions(asha_id, **dates)
    stats = queries.get_summary_stats(asha_id, **dates)
    breakdown = queries.get_category_breakdown(asha_id, **dates)

    assert [t["date"] for t in transactions] == [f"{day} 2026" for day in days]
    assert stats["transaction_count"] == len(days)
    assert stats["total_spent"] == sum(t["amount"] for t in transactions)
    assert {c["name"] for c in breakdown} == {t["category"] for t in transactions}


def test_percentages_are_recalculated_for_the_range(asha_id):
    breakdown = queries.get_category_breakdown(asha_id, "2026-03-01", "2026-03-31")
    assert [(c["name"], c["pct"]) for c in breakdown] == [
        ("Bills", 34),
        ("Health", 33),
        ("Transport", 33),
    ]


def test_limit_applies_after_the_filter(asha_id):
    add_expenses(asha_id, *[(f"2025-06-{day:02}", "Food", 10) for day in range(1, 13)])
    dates = {"date_from": "2025-06-01", "date_to": "2025-06-30"}
    transactions = queries.get_recent_transactions(asha_id, **dates)
    assert len(transactions) == 10
    assert transactions[0]["date"] == "12 Jun 2025"
    assert queries.get_summary_stats(asha_id, **dates)["transaction_count"] == 12


# ------------------------------------------------------------------ #
# Presets and validation                                              #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize(
    "today, starts, end",
    [
        (date(2026, 8, 31), ["2026-08-01", "2026-06-01", "2026-03-01"], "2026-08-31"),
        (date(2026, 1, 1), ["2026-01-01", "2025-11-01", "2025-08-01"], "2026-01-31"),
        (date(2026, 12, 5), ["2026-12-01", "2026-10-01", "2026-07-01"], "2026-12-31"),
        (date(2026, 2, 10), ["2026-02-01", "2025-12-01", "2025-09-01"], "2026-02-28"),
        (date(2028, 2, 10), ["2028-02-01", "2027-12-01", "2027-09-01"], "2028-02-29"),
    ],
)
def test_presets(app, today, starts, end):
    from app import get_date_presets

    labels = ["This month", "Last 3 months", "Last 6 months"]
    assert get_date_presets(today) == [
        {"label": label, "date_from": start, "date_to": end}
        for label, start in zip(labels, starts)
    ] + [{"label": "All time", "date_from": None, "date_to": None}]


@pytest.mark.parametrize(
    "date_from, date_to, message",
    [
        ("abc", "", INVALID_DATE),
        ("", "2026-02-30", INVALID_DATE),
        ("2026-03-01", "abc", INVALID_DATE),
        ("2026-03-02", "2026-03-01", REVERSED_DATES),
    ],
)
def test_invalid_range_shows_error_and_all_time_data(
    client, asha_id, date_from, date_to, message
):
    page = get_profile(client, ASHA, status=400, date_from=date_from, date_to=date_to)
    assert f'role="alert">{message}<' in page
    assert get_stats(page) == ["₹1,061.00", "5", "Shopping"]
    assert get_active_presets(page) == []
    assert get_field(page, "date_from") == date_from
    assert get_field(page, "date_to") == date_to


def test_compact_date_is_normalised(client, asha_id):
    page = get_profile(client, ASHA, date_from="20260315", date_to="20260331")
    assert get_stats(page) == ["₹40.00", "2", "Health"]
    assert get_field(page, "date_from") == "2026-03-15"


# ------------------------------------------------------------------ #
# Page                                                                #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("params", [{}, {"date_from": "", "date_to": " "}])
def test_no_dates_means_all_time(client, asha_id, params):
    page = get_profile(client, ASHA, **params)
    assert get_stats(page) == ["₹1,061.00", "5", "Shopping"]
    assert get_active_presets(page) == ["All time"]
    assert 'role="alert"' not in page


def test_custom_range(client):
    month = date.today().strftime("%Y-%m")
    page = get_profile(client, DEMO, date_from=f"{month}-05", date_to=f"{month}-11")
    assert get_stats(page) == ["₹2,570.00", "3", "Bills"]
    assert get_field(page, "date_from") == f"{month}-05"
    assert get_field(page, "date_to") == f"{month}-11"
    assert get_active_presets(page) == []
    percentages = re.findall(r'class="profile-percent">(\d+)%<', page)
    assert sum(map(int, percentages)) == 100


@pytest.mark.parametrize("label", ["This month", "Last 3 months", "Last 6 months", "All time"])
def test_preset_links(client, label):
    page = get_profile(client, DEMO)
    link = re.search(rf'<a href="([^"]+)"[^>]*>{label}<', page).group(1)
    page = client.get(link.replace("&amp;", "&")).text
    assert get_active_presets(page) == [label]
    assert get_stats(page) == ["₹6,799.00", "8", "Shopping"]


def test_empty_range(client, asha_id):
    page = get_profile(client, ASHA, date_to="2020-01-01")
    assert get_stats(page) == ["₹0.00", "0", "—"]
    assert page.count("No expenses in this period.") == 2
    assert "No expenses yet." not in page


def test_user_with_no_expenses(client):
    user = {"email": "new@example.com", "password": "s3cret-pass"}
    create_user("New User", **user)
    page = get_profile(client, user)
    assert page.count("No expenses yet.") == 2
    assert "No expenses in this period." not in page


def test_range_never_includes_another_users_expenses(client, asha_id):
    page = get_profile(client, DEMO, date_from="2026-02-28", date_to="2026-04-01", user_id=asha_id)
    assert "₹1,000.00" not in page
    assert "Demo User" in page


def test_signed_out_user_is_redirected_to_login(client):
    response = client.get("/profile?date_from=2026-01-01")
    assert response.status_code == 302
    assert response.location == "/login"


def test_html_in_a_date_is_escaped(client):
    page = get_profile(client, DEMO, status=400, date_from='"><script>alert(1)</script>')
    assert "<script>alert(1)" not in page

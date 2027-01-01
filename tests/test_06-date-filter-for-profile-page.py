"""Spec tests for Step 6: date filter on the profile page.

Based on .claude/specs/06-date-filter-for-profile-page.md.

app is never imported at module level: it is imported only inside tests that
already use the `app` fixture, so the real database is never touched.
"""

import re
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import pytest

from database import db, queries

INVALID_DATE = "Please enter a valid date."
WRONG_ORDER = "The start date must be on or before the end date."
EMPTY_PERIOD = "No expenses in this period."
EMPTY_EVER = "No expenses yet."
PRESET_LABELS = ["This month", "Last 3 months", "Last 6 months", "All time"]

PASSWORD = "password123"
OWNER_EMAIL = "owner@example.com"

# (date, category, amount, description)
FIXED_EXPENSES = [
    ("2025-01-10", "Food", 100.00, "alpha-jan"),
    ("2025-02-15", "Transport", 200.00, "bravo-feb"),
    ("2025-03-20", "Bills", 400.00, "charlie-mar"),
    ("2025-04-25", "Health", 800.00, "delta-apr"),
]
ALL_FIXED = {"alpha-jan", "bravo-feb", "charlie-mar", "delta-apr"}
DEMO_DESCRIPTIONS = {
    "Groceries",
    "Metro card recharge",
    "Electricity bill",
    "Pharmacy",
    "Movie tickets",
    "New shoes",
    "Gift wrapping",
    "Dinner with friends",
}


# ------------------------------------------------------------------ #
# HTML helpers                                                        #
# ------------------------------------------------------------------ #

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "source", "track", "wbr",
}


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = {key: (value or "") for key, value in attrs}
        self.parent = parent
        self.children = []  # Nodes and text strings

    def iter(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.iter()

    def texts(self):
        """Visible text pieces, whitespace-normalised."""
        if self.tag in ("script", "style"):
            return []
        pieces = []
        for child in self.children:
            if isinstance(child, Node):
                pieces.extend(child.texts())
            else:
                normalised = " ".join(child.split())
                if normalised:
                    pieces.append(normalised)
        return pieces

    def text(self):
        return " ".join(self.texts())

    def find_all(self, tag):
        return [node for node in self.iter() if node.tag == tag]

    def ancestors(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = Node("document", [], None)
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in VOID_TAGS:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, attrs, self.current))

    def handle_endtag(self, tag):
        node = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


def parse(response):
    builder = TreeBuilder()
    builder.feed(response.get_data(as_text=True))
    builder.close()
    return builder.root


def row_texts(page):
    """Text of each table data row (header rows and the empty message excluded)."""
    return [
        row.text()
        for row in page.find_all("tr")
        if row.find_all("td") and EMPTY_PERIOD not in row.text() and EMPTY_EVER not in row.text()
    ]


def listed(page, descriptions):
    """Which of the given descriptions appear in the transaction table."""
    rows = row_texts(page)
    return {d for d in descriptions if any(d in row for row in rows)}


def percentages(page):
    return [int(value) for value in re.findall(r"(\d+)\s*%", page.text())]


def date_input(page, name):
    matches = [n for n in page.find_all("input") if n.attrs.get("name") == name]
    assert len(matches) == 1, f"Expected exactly one input named {name}"
    return matches[0]


def preset_links(page):
    links = {}
    for label in PRESET_LABELS:
        matches = [a for a in page.find_all("a") if a.text() == label]
        assert len(matches) == 1, f"Expected exactly one preset link '{label}'"
        links[label] = matches[0]
    return links


def active_presets(page):
    return [
        label
        for label, link in preset_links(page).items()
        if link.attrs.get("aria-current") == "true"
    ]


def alerts(page):
    return [n for n in page.iter() if n.attrs.get("role") == "alert"]


def assert_error(page, message):
    matching = [n for n in alerts(page) if message in n.text()]
    assert matching, f"Expected a role=alert element containing: {message}"
    assert "auth-error" in matching[0].attrs.get("class", "").split(), (
        "Expected the error to use the auth-error class"
    )


# ------------------------------------------------------------------ #
# Date helpers (independent of the app's code)                        #
# ------------------------------------------------------------------ #

def first_of_month(today, months_back):
    year, month = today.year, today.month
    for _ in range(months_back):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return date(year, month, 1)


def last_of_this_month(today):
    # Day 28 plus 4 days always lands in the next month.
    next_month = today.replace(day=28) + timedelta(days=4)
    return next_month.replace(day=1) - timedelta(days=1)


def expected_preset_params(label, today):
    if label == "All time":
        return {}
    months_back = {"This month": 0, "Last 3 months": 2, "Last 6 months": 5}[label]
    return {
        "date_from": first_of_month(today, months_back).isoformat(),
        "date_to": last_of_this_month(today).isoformat(),
    }


def query_params(href):
    return {key: values[0] for key, values in parse_qs(urlsplit(href).query).items()}


# ------------------------------------------------------------------ #
# Database helpers and fixtures                                       #
# ------------------------------------------------------------------ #

def add_expenses(user_id, expenses):
    conn = db.get_db()
    try:
        conn.executemany(
            "INSERT INTO expenses (user_id, date, category, amount, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [(user_id, *expense) for expense in expenses],
        )
        conn.commit()
    finally:
        conn.close()


def snapshot():
    conn = db.get_db()
    try:
        return {
            "users": [tuple(r) for r in conn.execute("SELECT * FROM users ORDER BY id")],
            "expenses": [tuple(r) for r in conn.execute("SELECT * FROM expenses ORDER BY id")],
        }
    finally:
        conn.close()


def login(client, email, password=PASSWORD):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302, "Expected a successful login to redirect"
    return client


@pytest.fixture
def demo_client(client):
    return login(client, "demo@spendly.com", "demo123")


@pytest.fixture
def empty_user(app):
    """A second user with no expenses. Returns the user id."""
    user_id = db.create_user("Olive Owner", OWNER_EMAIL, PASSWORD)
    conn = db.get_db()
    try:
        conn.execute(
            "UPDATE users SET created_at = ? WHERE id = ?",
            ("2024-03-15 10:00:00", user_id),
        )
        conn.commit()
    finally:
        conn.close()
    return user_id


@pytest.fixture
def owner(empty_user):
    """A second user with expenses on fixed dates. Returns the user id."""
    add_expenses(empty_user, FIXED_EXPENSES)
    return empty_user


@pytest.fixture
def owner_client(client, owner):
    return login(client, OWNER_EMAIL)


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    @pytest.mark.parametrize(
        "query",
        [
            "",
            "?date_from=2026-01-01",
            "?date_to=2026-01-31",
            "?date_from=2026-01-01&date_to=2026-01-31",
            "?date_from=abc",
            "?date_from=2026-02-01&date_to=2026-01-01",
        ],
    )
    def test_profile_signed_out_redirects_to_login(self, client, query):
        response = client.get(f"/profile{query}")

        assert response.status_code == 302, "Login check must come before validation"
        assert urlsplit(response.headers["Location"]).path == "/login"

    def test_profile_after_logout_redirects_to_login(self, owner_client):
        owner_client.post("/logout")

        response = owner_client.get("/profile?date_from=2025-01-01")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"


# ------------------------------------------------------------------ #
# Filtering behaviour                                                 #
# ------------------------------------------------------------------ #

class TestFiltering:
    @pytest.mark.parametrize(
        "query",
        ["", "?date_from=&date_to=", "?date_from=", "?date_to=", "?date_from=%20%20&date_to=%20"],
    )
    def test_profile_missing_or_blank_dates_shows_all_time(self, owner_client, query):
        response = owner_client.get(f"/profile{query}")
        page = parse(response)

        assert response.status_code == 200
        assert listed(page, ALL_FIXED) == ALL_FIXED
        assert "₹1,500.00" in page.text()
        assert alerts(page) == [], "Blank dates are not an error"
        assert active_presets(page) == ["All time"]

    @pytest.mark.parametrize(
        "query, expected, total",
        [
            ("date_from=2025-02-15", {"bravo-feb", "charlie-mar", "delta-apr"}, "₹1,400.00"),
            ("date_to=2025-03-20", {"alpha-jan", "bravo-feb", "charlie-mar"}, "₹700.00"),
            ("date_from=2025-02-15&date_to=2025-03-20", {"bravo-feb", "charlie-mar"}, "₹600.00"),
            ("date_from=2025-03-20&date_to=2025-03-20", {"charlie-mar"}, "₹400.00"),
            ("date_from=2025-02-16&date_to=2025-03-19", set(), "₹0.00"),
            ("date_from=2025-02-15&date_to=", {"bravo-feb", "charlie-mar", "delta-apr"}, "₹1,400.00"),
            ("date_from=&date_to=2025-02-15", {"alpha-jan", "bravo-feb"}, "₹300.00"),
        ],
    )
    def test_profile_valid_range_filters_inclusively(self, owner_client, query, expected, total):
        response = owner_client.get(f"/profile?{query}")
        page = parse(response)

        assert response.status_code == 200
        assert listed(page, ALL_FIXED) == expected
        assert len(row_texts(page)) == len(expected)
        assert total in page.text(), f"Expected total {total}"

    def test_profile_compact_iso_date_is_normalised(self, owner_client):
        response = owner_client.get("/profile?date_from=20250215&date_to=20250320")
        page = parse(response)

        assert response.status_code == 200
        assert listed(page, ALL_FIXED) == {"bravo-feb", "charlie-mar"}
        assert date_input(page, "date_from").attrs.get("value") == "2025-02-15"
        assert date_input(page, "date_to").attrs.get("value") == "2025-03-20"

    def test_profile_leap_day_is_a_valid_date(self, owner_client):
        response = owner_client.get("/profile?date_from=2024-02-29")

        assert response.status_code == 200

    def test_profile_range_breakdown_covers_only_range_and_totals_100(self, owner_client):
        page = parse(owner_client.get("/profile?date_from=2025-01-01&date_to=2025-02-28"))

        # Food 100 and Transport 200 out of 300.
        assert sorted(percentages(page)) == [33, 67]
        assert "Bills" not in page.text()
        assert "Health" not in page.text()

    def test_profile_limit_of_ten_applies_after_filter(self, client, empty_user):
        inside = [(f"2025-01-{d:02d}", "Food", 100.00, f"inside-{d:02d}") for d in range(1, 13)]
        # Newer than the range, so limiting before filtering would lose rows.
        outside = [(f"2025-06-{d:02d}", "Bills", 5000.00, f"outside-{d:02d}") for d in range(1, 11)]
        add_expenses(empty_user, inside + outside)
        login(client, OWNER_EMAIL)

        page = parse(client.get("/profile?date_from=2025-01-01&date_to=2025-01-31"))

        names = {expense[3] for expense in inside + outside}
        assert len(row_texts(page)) == 10
        assert listed(page, names) == {f"inside-{d:02d}" for d in range(3, 13)}
        assert "₹1,200.00" in page.text(), "Total must count every expense in the range"
        assert "12" in page.texts(), "Count must include every expense in the range"
        assert percentages(page) == [100]

    @pytest.mark.parametrize(
        "query",
        [
            "",
            "?date_from=2025-02-01&date_to=2025-02-28",
            "?date_from=2030-01-01",
            "?date_from=abc",
        ],
    )
    def test_profile_user_card_does_not_follow_filter(self, owner_client, query):
        text = parse(owner_client.get(f"/profile{query}")).text()

        assert "Olive Owner" in text
        assert OWNER_EMAIL in text
        assert "March 2024" in text

    def test_profile_same_url_twice_keeps_the_range(self, owner_client):
        url = "/profile?date_from=2025-02-01&date_to=2025-03-31"

        first = owner_client.get(url)
        second = owner_client.get(url)

        assert second.status_code == 200
        assert listed(parse(first), ALL_FIXED) == {"bravo-feb", "charlie-mar"}
        assert listed(parse(second), ALL_FIXED) == {"bravo-feb", "charlie-mar"}

    def test_profile_filtered_url_does_not_stick_in_session(self, owner_client):
        owner_client.get("/profile?date_from=2025-02-01&date_to=2025-02-28")

        page = parse(owner_client.get("/profile"))

        assert listed(page, ALL_FIXED) == ALL_FIXED, "The range lives only in the URL"


# ------------------------------------------------------------------ #
# Demo data: definition of done                                       #
# ------------------------------------------------------------------ #

class TestDemoData:
    def test_profile_no_parameters_shows_all_demo_data(self, demo_client):
        page = parse(demo_client.get("/profile"))

        assert listed(page, DEMO_DESCRIPTIONS) == DEMO_DESCRIPTIONS
        assert "₹6,799.00" in page.text()
        assert active_presets(page) == ["All time"]

    def test_profile_this_month_shows_demo_totals(self, demo_client):
        today = date.today()
        params = expected_preset_params("This month", today)

        page = parse(demo_client.get("/profile", query_string=params))
        stats = queries.get_summary_stats(1, **params)

        assert "₹6,799.00" in page.text()
        assert len(row_texts(page)) == 8
        assert stats["transaction_count"] == 8
        assert stats["top_category"] == "Shopping"

    def test_profile_fifth_to_eleventh_includes_both_ends(self, demo_client):
        today = date.today()
        params = {
            "date_from": today.replace(day=5).isoformat(),
            "date_to": today.replace(day=11).isoformat(),
        }

        page = parse(demo_client.get("/profile", query_string=params))
        stats = queries.get_summary_stats(1, **params)

        assert len(row_texts(page)) == 3
        assert listed(page, DEMO_DESCRIPTIONS) == {
            "Metro card recharge",
            "Electricity bill",
            "Pharmacy",
        }
        assert "₹2,570.00" in page.text()
        assert stats["transaction_count"] == 3
        assert stats["top_category"] == "Bills"
        assert len(percentages(page)) == 3
        assert sum(percentages(page)) == 100


# ------------------------------------------------------------------ #
# Validation errors                                                   #
# ------------------------------------------------------------------ #

class TestValidation:
    @pytest.mark.parametrize("field", ["date_from", "date_to"])
    @pytest.mark.parametrize(
        "value",
        [
            "abc",
            "2026-02-30",
            "2025-02-29",
            "2026-13-01",
            "2026-00-10",
            "05/01/2026",
            "2026-01",
            "' OR '1'='1",
            "2026-01-01'; DROP TABLE expenses; --",
            "9" * 1000,
        ],
    )
    def test_profile_invalid_date_returns_400_with_all_time_data(self, owner_client, field, value):
        before = snapshot()

        response = owner_client.get("/profile", query_string={field: value})
        page = parse(response)

        assert response.status_code == 400
        assert_error(page, INVALID_DATE)
        assert listed(page, ALL_FIXED) == ALL_FIXED
        assert "₹1,500.00" in page.text()
        assert snapshot() == before

    @pytest.mark.parametrize(
        "params",
        [
            {"date_from": "abc", "date_to": "2025-01-31"},
            {"date_from": "2025-03-01", "date_to": "abc"},
        ],
    )
    def test_profile_one_invalid_date_discards_the_valid_one(self, owner_client, params):
        response = owner_client.get("/profile", query_string=params)
        page = parse(response)

        assert response.status_code == 400
        assert_error(page, INVALID_DATE)
        assert listed(page, ALL_FIXED) == ALL_FIXED

    @pytest.mark.parametrize(
        "date_from, date_to",
        [("2025-03-02", "2025-03-01"), ("2026-01-01", "2025-12-31")],
    )
    def test_profile_start_after_end_returns_400_with_all_time_data(
        self, owner_client, date_from, date_to
    ):
        response = owner_client.get(
            "/profile", query_string={"date_from": date_from, "date_to": date_to}
        )
        page = parse(response)

        assert response.status_code == 400
        assert_error(page, WRONG_ORDER)
        assert listed(page, ALL_FIXED) == ALL_FIXED
        assert "₹1,500.00" in page.text()

    def test_profile_invalid_date_marks_no_custom_preset_active(self, owner_client):
        page = parse(owner_client.get("/profile?date_from=abc"))

        active = active_presets(page)
        assert set(active) <= {"All time"}, "No date preset may be active after an error"

    def test_profile_submitted_markup_is_escaped(self, owner_client):
        payload = '"><script>alert(1)</script>'

        response = owner_client.get("/profile", query_string={"date_from": payload})

        assert response.status_code == 400
        assert payload not in response.get_data(as_text=True)


# ------------------------------------------------------------------ #
# Filter bar, presets and empty states                                #
# ------------------------------------------------------------------ #

class TestFilterBar:
    def test_profile_filter_bar_sits_between_user_card_and_stats(self, owner_client):
        html = owner_client.get("/profile").get_data(as_text=True)

        card = html.find(OWNER_EMAIL)
        filter_field = html.find('name="date_from"')
        stats = html.find("₹1,500.00")

        assert -1 < card < filter_field < stats

    def test_profile_form_uses_get_with_labelled_date_fields(self, owner_client):
        page = parse(owner_client.get("/profile"))

        for name in ("date_from", "date_to"):
            field = date_input(page, name)
            assert field.attrs.get("type") == "date"
            wrapped = any(node.tag == "label" for node in field.ancestors())
            referenced = "id" in field.attrs and any(
                label.attrs.get("for") == field.attrs["id"] for label in page.find_all("label")
            )
            assert wrapped or referenced, f"{name} needs a label"

            form = next((n for n in field.ancestors() if n.tag == "form"), None)
            assert form is not None, f"{name} must be inside a form"
            assert form.attrs.get("method", "get").lower() == "get"
            assert urlsplit(form.attrs.get("action", "")).path in ("", "/profile")

            buttons = [b.text() for b in form.find_all("button")]
            buttons += [
                i.attrs.get("value") for i in form.find_all("input")
                if i.attrs.get("type") == "submit"
            ]
            assert "Apply" in buttons

    @pytest.mark.parametrize(
        "date_from, date_to",
        [("2025-02-01", "2025-03-31"), ("2025-02-01", ""), ("", "2025-03-31"), ("", "")],
    )
    def test_profile_fields_keep_applied_range(self, owner_client, date_from, date_to):
        page = parse(
            owner_client.get(
                "/profile", query_string={"date_from": date_from, "date_to": date_to}
            )
        )

        assert date_input(page, "date_from").attrs.get("value", "") == date_from
        assert date_input(page, "date_to").attrs.get("value", "") == date_to

    def test_profile_has_no_inline_styles_or_event_handlers(self, owner_client):
        page = parse(owner_client.get("/profile?date_from=2025-01-01"))

        for node in page.iter():
            assert "style" not in node.attrs, f"Inline style on <{node.tag}>"
            assert not any(a.startswith("on") for a in node.attrs), (
                f"Inline JavaScript on <{node.tag}>"
            )


class TestPresets:
    @pytest.mark.parametrize("label", PRESET_LABELS)
    def test_profile_preset_link_has_spec_range(self, owner_client, label):
        today = date.today()

        page = parse(owner_client.get("/profile"))
        href = preset_links(page)[label].attrs["href"]

        assert urlsplit(href).path == "/profile"
        assert query_params(href) == expected_preset_params(label, today)

    @pytest.mark.parametrize("label", PRESET_LABELS)
    def test_profile_chosen_preset_is_the_only_one_marked_active(self, owner_client, label):
        params = expected_preset_params(label, date.today())

        response = owner_client.get("/profile", query_string=params)
        page = parse(response)
        links = preset_links(page)

        assert response.status_code == 200
        assert active_presets(page) == [label]
        active_classes = set(links[label].attrs.get("class", "").split())
        for other in PRESET_LABELS:
            if other != label:
                other_classes = set(links[other].attrs.get("class", "").split())
                assert active_classes - other_classes, "Active preset needs its own class"

    @pytest.mark.parametrize(
        "query",
        ["date_from=2025-02-01&date_to=2025-03-31", "date_from=2025-02-01", "date_to=2025-03-31"],
    )
    def test_profile_custom_range_marks_no_preset(self, owner_client, query):
        page = parse(owner_client.get(f"/profile?{query}"))

        assert active_presets(page) == []

    @pytest.mark.parametrize(
        "label, months_back",
        [("This month", 0), ("Last 3 months", 2), ("Last 6 months", 5)],
    )
    def test_profile_preset_covers_whole_calendar_months(
        self, client, empty_user, label, months_back
    ):
        today = date.today()
        start = first_of_month(today, months_back)
        end = last_of_this_month(today)
        add_expenses(
            empty_user,
            [
                ((start - timedelta(days=1)).isoformat(), "Food", 1.00, "just-before"),
                (start.isoformat(), "Food", 10.00, "first-day"),
                (end.isoformat(), "Food", 20.00, "last-day"),
                ((end + timedelta(days=1)).isoformat(), "Food", 40.00, "just-after"),
            ],
        )
        login(client, OWNER_EMAIL)

        href = preset_links(parse(client.get("/profile")))[label].attrs["href"]
        page = parse(client.get(href))

        names = {"just-before", "first-day", "last-day", "just-after"}
        assert listed(page, names) == {"first-day", "last-day"}
        assert "₹30.00" in page.text()

    @pytest.mark.parametrize(
        "today, starts, end",
        [
            (date(2026, 1, 15), ["2026-01-01", "2025-11-01", "2025-08-01"], "2026-01-31"),
            (date(2026, 2, 28), ["2026-02-01", "2025-12-01", "2025-09-01"], "2026-02-28"),
            (date(2028, 2, 10), ["2028-02-01", "2027-12-01", "2027-09-01"], "2028-02-29"),
            (date(2026, 3, 31), ["2026-03-01", "2026-01-01", "2025-10-01"], "2026-03-31"),
            (date(2026, 6, 1), ["2026-06-01", "2026-04-01", "2026-01-01"], "2026-06-30"),
            (date(2026, 12, 31), ["2026-12-01", "2026-10-01", "2026-07-01"], "2026-12-31"),
        ],
    )
    def test_get_date_presets_fixed_today_handles_month_arithmetic(self, app, today, starts, end):
        from app import get_date_presets

        presets = get_date_presets(today)

        actual = [(p["label"], p["date_from"], p["date_to"]) for p in presets]
        expected = [(label, start, end) for label, start in zip(PRESET_LABELS, starts)]
        expected.append(("All time", None, None))
        assert actual == expected


class TestEmptyStates:
    def test_profile_empty_range_shows_zero_stats_and_period_message(self, owner_client):
        response = owner_client.get("/profile?date_from=2030-01-01&date_to=2030-01-31")
        page = parse(response)

        assert response.status_code == 200
        assert "₹0.00" in page.text()
        assert "0" in page.texts(), "Expected a transaction count of 0"
        assert "—" in page.texts(), "Expected a dash as the top category"
        assert page.text().count(EMPTY_PERIOD) == 2, "Expected it for table and categories"
        assert EMPTY_EVER not in page.text()
        assert row_texts(page) == []

    def test_profile_newly_registered_user_sees_no_expenses_yet(self, client):
        client.post(
            "/register",
            data={"name": "New Person", "email": "new@example.com", "password": PASSWORD},
        )
        login(client, "new@example.com")

        response = client.get("/profile")
        page = parse(response)

        assert response.status_code == 200
        assert page.text().count(EMPTY_EVER) == 2
        assert EMPTY_PERIOD not in page.text()

    @pytest.mark.parametrize("query", ["date_from=2025-01-01", "date_to=2025-01-01"])
    def test_profile_new_user_with_range_sees_period_message(self, client, empty_user, query):
        login(client, OWNER_EMAIL)

        text = parse(client.get(f"/profile?{query}")).text()

        assert text.count(EMPTY_PERIOD) == 2
        assert EMPTY_EVER not in text

    def test_profile_new_user_with_invalid_date_sees_no_expenses_yet(self, client, empty_user):
        login(client, OWNER_EMAIL)

        response = client.get("/profile?date_from=abc")
        text = parse(response).text()

        assert response.status_code == 400
        assert text.count(EMPTY_EVER) == 2, "No range is applied after an error"
        assert EMPTY_PERIOD not in text


# ------------------------------------------------------------------ #
# Data isolation and side effects                                     #
# ------------------------------------------------------------------ #

class TestIsolationAndSideEffects:
    @pytest.mark.parametrize(
        "query",
        [
            "",
            "date_from=2000-01-01",
            "date_to=2999-12-31",
            "date_from=2000-01-01&date_to=2999-12-31",
            "date_from=abc",
            "user_id=1",
            "user_id=1&date_from=2000-01-01",
        ],
    )
    def test_profile_never_shows_another_users_expenses(self, owner_client, query):
        page = parse(owner_client.get(f"/profile?{query}"))

        assert listed(page, DEMO_DESCRIPTIONS) == set()
        assert listed(page, ALL_FIXED) == ALL_FIXED
        assert "₹1,500.00" in page.text()
        assert "demo@spendly.com" not in page.text()

    def test_profile_viewing_with_filters_does_not_change_data(self, owner_client):
        before = snapshot()

        for query in [
            "",
            "date_from=2025-02-01",
            "date_to=2025-02-28",
            "date_from=2025-01-01&date_to=2025-01-31",
            "date_from=2030-01-01",
            "date_from=abc",
            "date_from=2025-02-01&date_to=2025-01-01",
        ]:
            owner_client.get(f"/profile?{query}")

        assert snapshot() == before


# ------------------------------------------------------------------ #
# Query helpers                                                       #
# ------------------------------------------------------------------ #

class TestQueryHelpers:
    def test_helpers_without_dates_cover_all_expenses(self, owner):
        assert queries.get_summary_stats(owner) == {
            "total_spent": 1500,
            "transaction_count": 4,
            "top_category": "Health",
        }
        assert [t["description"] for t in queries.get_recent_transactions(owner)] == [
            "delta-apr", "charlie-mar", "bravo-feb", "alpha-jan",
        ]
        assert [c["name"] for c in queries.get_category_breakdown(owner)] == [
            "Health", "Bills", "Transport", "Food",
        ]

    def test_helpers_none_dates_match_calls_without_dates(self, owner):
        none = {"date_from": None, "date_to": None}

        for helper in (
            queries.get_summary_stats,
            queries.get_recent_transactions,
            queries.get_category_breakdown,
        ):
            assert helper(owner, **none) == helper(owner), helper.__name__

    @pytest.mark.parametrize(
        "kwargs, expected",
        [
            ({"date_from": "2025-03-20"}, ["delta-apr", "charlie-mar"]),
            ({"date_to": "2025-02-15"}, ["bravo-feb", "alpha-jan"]),
            ({"date_from": "2025-02-15", "date_to": "2025-03-20"}, ["charlie-mar", "bravo-feb"]),
            ({"date_from": "2025-01-10", "date_to": "2025-01-10"}, ["alpha-jan"]),
            ({"date_from": "2030-01-01"}, []),
        ],
    )
    def test_helpers_apply_the_same_inclusive_range(self, owner, kwargs, expected):
        amounts = {e[3]: e[2] for e in FIXED_EXPENSES}
        categories = {e[3]: e[1] for e in FIXED_EXPENSES}

        transactions = queries.get_recent_transactions(owner, **kwargs)
        stats = queries.get_summary_stats(owner, **kwargs)
        breakdown = queries.get_category_breakdown(owner, **kwargs)

        assert [t["description"] for t in transactions] == expected
        assert stats["transaction_count"] == len(expected)
        assert stats["total_spent"] == sum(amounts[d] for d in expected)
        assert {c["name"] for c in breakdown} == {categories[d] for d in expected}
        assert sum(c["pct"] for c in breakdown) == (100 if expected else 0)

    def test_helpers_empty_range_return_empty_values(self, owner):
        kwargs = {"date_from": "2030-01-01", "date_to": "2030-12-31"}

        assert queries.get_summary_stats(owner, **kwargs) == {
            "total_spent": 0,
            "transaction_count": 0,
            "top_category": "—",
        }
        assert queries.get_recent_transactions(owner, **kwargs) == []
        assert queries.get_category_breakdown(owner, **kwargs) == []

    def test_category_percentages_uneven_split_still_total_100(self, empty_user):
        add_expenses(
            empty_user,
            [
                ("2025-05-01", "Food", 1.00, "one"),
                ("2025-05-02", "Bills", 1.00, "two"),
                ("2025-05-03", "Health", 1.00, "three"),
                ("2025-07-01", "Other", 97.00, "outside"),
            ],
        )

        breakdown = queries.get_category_breakdown(
            empty_user, date_from="2025-05-01", date_to="2025-05-31"
        )

        assert len(breakdown) == 3
        assert sum(c["pct"] for c in breakdown) == 100
        assert all(c["pct"] in (33, 34) for c in breakdown)

    def test_recent_transactions_limit_applies_within_range(self, empty_user):
        add_expenses(
            empty_user,
            [(f"2025-01-{d:02d}", "Food", 1.00, f"in-{d:02d}") for d in range(1, 13)]
            + [("2025-06-01", "Food", 1.00, "newer")],
        )
        kwargs = {"date_from": "2025-01-01", "date_to": "2025-01-31"}

        transactions = queries.get_recent_transactions(empty_user, **kwargs)
        stats = queries.get_summary_stats(empty_user, **kwargs)

        assert [t["description"] for t in transactions] == [
            f"in-{d:02d}" for d in range(12, 2, -1)
        ]
        assert stats["transaction_count"] == 12

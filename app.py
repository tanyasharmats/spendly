import calendar
import os
import re
import sqlite3
from datetime import date

from flask import Flask, g, redirect, render_template, request, session, url_for

from database import queries
from database.db import (
    create_user,
    get_db,
    get_user_by_id,
    init_db,
    seed_db,
    verify_user,
)

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MIN_PASSWORD_LENGTH = 8

# Anyone who knows the secret key can forge a session, so this public fallback is
# for local development only. Set SECRET_KEY everywhere else.
DEV_ONLY_SECRET_KEY = "dev-only-insecure-key"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or DEV_ONLY_SECRET_KEY
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

with app.app_context():
    init_db()
    seed_db()


@app.before_request
def load_current_user():
    """Set g.user to the signed-in user's row, or None, on every request."""
    user_id = session.get("user_id")
    g.user = get_user_by_id(user_id) if user_id is not None else None
    if user_id is not None and g.user is None:
        # The account no longer exists.
        session.clear()


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


def validate_registration(name, email, password):
    """Return the first error message, or None if the input is valid."""
    if not name or not email or not password:
        return "Please fill in all fields."
    if not EMAIL_PATTERN.fullmatch(email):
        return "Please enter a valid email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    return None


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    error = validate_registration(name, email, password)
    if error:
        return render_template("register.html", error=error, name=name, email=email), 400

    try:
        create_user(name, email, password)
    except sqlite3.IntegrityError:
        error = "An account with this email already exists."
        return render_template("register.html", error=error, name=name, email=email), 409

    return redirect(url_for("login", registered=1))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    if not email or not password:
        error = "Please fill in all fields."
        return render_template("login.html", error=error, email=email), 400

    user = verify_user(email, password)
    if user is None:
        # Same message for both cases, so it does not reveal which one was wrong.
        error = "Incorrect email or password."
        return render_template("login.html", error=error, email=email), 401

    session.clear()
    session["user_id"] = user["id"]
    return redirect(url_for("profile"))


# POST only, so that a link or prefetch cannot sign the user out.
@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


def get_initials(name):
    """Return the first letters of the first and last words, or one letter for one word."""
    words = name.split()
    letters = [word[0] for word in (words[:1] + words[1:][-1:])]
    return "".join(letters).upper()


def parse_date(value):
    """Return the date as YYYY-MM-DD, or None if blank. Raises ValueError if invalid."""
    if not value:
        return None
    # fromisoformat also accepts forms such as 20260105, which would not compare
    # correctly with the stored text, so convert back to one form.
    return date.fromisoformat(value).isoformat()


def validate_date_range(date_from, date_to):
    """Return (date_from, date_to, error). Both dates are None if there is an error."""
    try:
        date_from, date_to = parse_date(date_from), parse_date(date_to)
    except ValueError:
        return None, None, "Please enter a valid date."
    if date_from and date_to and date_from > date_to:
        return None, None, "The start date must be on or before the end date."
    return date_from, date_to, None


def get_date_presets(today):
    """Return the quick filter ranges, in whole calendar months ending with this one."""
    last_day = calendar.monthrange(today.year, today.month)[1]
    date_to = today.replace(day=last_day).isoformat()

    presets = []
    for label, months_back in [("This month", 0), ("Last 3 months", 2), ("Last 6 months", 5)]:
        # Counting in months since year 0 handles ranges that cross a year boundary.
        year, month = divmod(today.year * 12 + today.month - 1 - months_back, 12)
        date_from = date(year, month + 1, 1).isoformat()
        presets.append({"label": label, "date_from": date_from, "date_to": date_to})
    presets.append({"label": "All time", "date_from": None, "date_to": None})
    return presets


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    raw_from = request.args.get("date_from", "").strip()
    raw_to = request.args.get("date_to", "").strip()
    date_from, date_to, error = validate_date_range(raw_from, raw_to)

    presets = get_date_presets(date.today())
    for preset in presets:
        preset["active"] = not error and (
            (preset["date_from"], preset["date_to"]) == (date_from, date_to)
        )

    user_id = session["user_id"]
    user = queries.get_user_by_id(user_id)
    user["initials"] = get_initials(user["name"])

    transactions = queries.get_recent_transactions(
        user_id, date_from=date_from, date_to=date_to
    )
    stats = queries.get_summary_stats(user_id, date_from, date_to)
    categories = queries.get_category_breakdown(user_id, date_from, date_to)

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
        categories=categories,
        presets=presets,
        # After an error, show what was submitted so it can be corrected.
        date_from=raw_from if error else date_from,
        date_to=raw_to if error else date_to,
        filtered=bool(date_from or date_to),
        error=error,
    ), 400 if error else 200


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)

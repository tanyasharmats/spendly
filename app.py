import os
import re
import sqlite3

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


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]
    user = queries.get_user_by_id(user_id)
    user["initials"] = get_initials(user["name"])

    transactions = queries.get_recent_transactions(user_id)
    stats = queries.get_summary_stats(user_id)
    categories = queries.get_category_breakdown(user_id)

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
        categories=categories,
    )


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

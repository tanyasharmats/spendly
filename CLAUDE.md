# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly is a personal expense tracker (amounts in ₹) built with Flask, server-rendered Jinja templates, plain CSS/JS, and SQLite through the standard `sqlite3` module (no ORM). It is a step-by-step teaching project: much of the code is deliberately a stub labelled with the step that will implement it. Implement only the step being asked for, and leave the other stubs in place.

## Commands

Python 3.12 virtualenv in `venv/` (Windows layout; activate with `venv\Scripts\Activate.ps1`).

```
pip install -r requirements.txt
python app.py                                      # dev server with debug, http://localhost:5001
python -m pytest                                   # all tests
python -m pytest tests/test_x.py::test_name        # single test
```

Use `python -m pytest` rather than bare `pytest`: it puts the repo root on the import path. Tests use the `client` fixture from `pytest-flask`, which relies on the `app` fixture in `tests/conftest.py`. That fixture points `DB_PATH` at a temporary database, seeded with only the demo data, before importing `app`. Never import `app` at the top of a test file, because that would touch the real database. No linter or build step is configured.

## Roadmap

Specs live in `.claude/specs/<step>-<slug>.md`. Mark a step complete here once it is implemented.

- [x] Step 1: Database setup
- [x] Step 2: Registration
- [x] Step 3: Login and logout
- [x] Step 4: Profile page (design only, with hardcoded data)
- [x] Step 5: Connect the profile page to the database
- [x] Step 6: Date filter for the profile page
- [ ] Step 7: Add expense
- [ ] Step 8: Edit expense
- [ ] Step 9: Delete expense

## Current state

- `app.py` holds the single module-level `app` and every route (no blueprints or app factory).
- **Working pages:** `/`, `/terms`, `/privacy`, `/register`. Registering creates the user and redirects to `/login?registered=1`, which shows a confirmation; it does not sign the user in.
- **Profile page:** `/profile` requires login and shows the signed-in user's details, stats, 10 most recent transactions, and category breakdown, using `database/queries.py`. Optional `date_from` and `date_to` query parameters (YYYY-MM-DD, inclusive) filter everything except the user details. The preset links come from `get_date_presets()`; an invalid range shows an error with all-time data and returns 400.
- **Login and logout:** `/login` stores only `user_id` in the Flask session and redirects to `/profile`. `/logout` is POST only, so sign out with a form, not a link. `/login` and `/register` redirect to `/profile` when already signed in.
- **Current user:** a `before_request` function sets `g.user` to the signed-in user's row, or `None`, on every request. Use it in views and templates. `/profile` is the only route that requires login: it redirects to `/login` when `session.get("user_id")` is missing.
- **Secret key:** read from the `SECRET_KEY` environment variable, with an insecure development-only fallback in `app.py`.
- **Stub routes returning plain strings:** `/expenses/add` (Step 7), `/expenses/<id>/edit` (Step 8), `/expenses/<id>/delete` (Step 9).
- **Database:** `database/db.py` provides `get_db()` (new connection with `row_factory` and foreign keys enabled; the caller must close it), `init_db()` (creates the tables if missing), `seed_db()` (adds demo user `demo@spendly.com` / `demo123` and 8 expenses, only when `users` is empty), `create_user()` (hashes the password; raises `sqlite3.IntegrityError` on a duplicate email), `get_user_by_id()`, and `verify_user()` (checks an email and password). The last two return a row or `None`. Emails are stored lowercase, so lowercase any email before looking it up. `app.py` calls `init_db()` and `seed_db()` at import time, so importing `app` in a test touches the real database. The file is `expense_tracker.db` in the repo root (`DB_PATH`), and is gitignored.
- **Profile queries:** `database/queries.py` holds read-only helpers that return plain dicts ready for display (dates and `member_since` are already formatted): `get_user_by_id()`, `get_summary_stats()`, `get_recent_transactions()`, and `get_category_breakdown()`. The last three take optional `date_from` and `date_to`, which must already be valid YYYY-MM-DD strings; they share the `IN_DATE_RANGE` condition. Its `get_user_by_id()` omits the password hash and is separate from the one in `db.py`, so call these as `queries.<name>()`.
- **Schema:** `users` (`id`, `name`, `email` unique, `password_hash`, `created_at`) and `expenses` (`id`, `user_id` → `users.id`, `amount` REAL, `category`, `date` as YYYY-MM-DD, `description` nullable, `created_at`). Categories are fixed: Food, Transport, Bills, Health, Entertainment, Shopping, Other.

## Frontend conventions

- Every page extends `templates/base.html`, which provides the navbar, footer, and the blocks `title`, `head`, `content`, and `scripts`. The navbar shows the user's name, linked to `/profile`, and a "Sign out" button when `g.user` is set, otherwise the signed-out links.
- Shared styles are in `static/css/style.css`, divided by section banner comments, with colors, fonts, and radii defined as CSS variables in `:root`. Use those variables instead of hardcoded values. Styles used by only one page can go in a `<style>` in that page's `head` block, as `terms.html`, `privacy.html`, and `profile.html` do.
- Each expense category has a color variable (`--cat-food`) and a class (`cat-food`) that sets `--cat`. For a badge, use `class="category-badge cat-{{ category|lower }}"`. Always show the category name too, because some of the colors have low contrast.

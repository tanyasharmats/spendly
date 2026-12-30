# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly is a personal expense tracker (amounts in ₹) built with Flask, server-rendered Jinja templates, and plain CSS/JS. SQLite is planned but not implemented yet. It is a step-by-step teaching project: much of the code is deliberately a stub labelled with the step that will implement it. Implement only the step being asked for, and leave the other stubs in place.

## Commands

Python 3.12 virtualenv in `venv/` (Windows layout; activate with `venv\Scripts\Activate.ps1`).

```
pip install -r requirements.txt
python app.py                                      # dev server with debug, http://localhost:5001
python -m pytest                                   # all tests
python -m pytest tests/test_x.py::test_name        # single test
```

There are no tests yet, though `pytest` and `pytest-flask` are installed. Use `python -m pytest` rather than bare `pytest`: it puts the repo root on the import path so tests can `import app`. `pytest-flask` needs an `app` fixture, to be defined in a `conftest.py`. No linter or build step is configured.

## Current state

- `app.py` holds the single module-level `app` and every route (no blueprints or app factory).
- **Working pages:** `/`, `/terms`, `/privacy`. `/login` and `/register` only render their forms.
- **Forms not wired up:** the login and register templates POST to `/login` and `/register`, but those routes accept GET only, so submitting returns 405. Both templates already display an `error` variable if one is passed.
- **Stub routes returning plain strings:** `/logout` (Step 3), `/profile` (Step 4), `/expenses/add` (Step 7), `/expenses/<id>/edit` (Step 8), `/expenses/<id>/delete` (Step 9).
- **Database (Step 1):** `database/db.py` contains only comments specifying what to write: `get_db()` (SQLite connection with `row_factory` and foreign keys enabled), `init_db()` (`CREATE TABLE IF NOT EXISTS`), and `seed_db()` (sample development data). `.gitignore` expects the database file to be `expense_tracker.db`.
- No `secret_key` is set, so Flask sessions and `flash` will not work until one is added.

## Frontend conventions

- Every page extends `templates/base.html`, which provides the navbar, footer, and the blocks `title`, `head`, `content`, and `scripts`. The navbar always shows the signed-out links.
- Shared styles are in `static/css/style.css`, divided by section banner comments, with colors, fonts, and radii defined as CSS variables in `:root`. Use those variables instead of hardcoded values. Styles used by only one page can go in a `<style>` in that page's `head` block, as `terms.html` and `privacy.html` do.

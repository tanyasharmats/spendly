# Spec: Registration

## Overview
Make the existing "Create your account" form work. Today `/register` only renders the form, and submitting it returns 405. This step accepts the submission, validates it, stores a new user with a hashed password, and sends them to the sign-in page with a confirmation message. It is the first feature to write user data through the Step 1 database layer, and it creates the accounts that login and logout (Step 3) will authenticate. Registering does not sign the user in, because sessions belong to Step 3.

## Depends on
- Step 1: Database setup (`get_db()`, `init_db()`, and the `users` table)

## Routes
- `POST /register` — validate the form and create the user — public

The existing `GET /register` keeps rendering the empty form. Both methods are handled by the existing `register()` view.

Behaviour of `POST /register`:

| Case | Response |
| --- | --- |
| Valid input | Create the user, then 302 redirect to `/login?registered=1` |
| Invalid input | Re-render `register.html` with `error`, status 400 |
| Email already registered | Re-render `register.html` with `error`, status 409 |

Validation, in this order, stopping at the first failure:

1. Name, email and password are all present: "Please fill in all fields." Name and email are stripped of surrounding whitespace first; the password is never stripped.
2. Email has a basic valid shape (text, one `@`, a domain containing a dot, no whitespace): "Please enter a valid email address."
3. Password has at least 8 characters: "Password must be at least 8 characters."
4. Email is not already in use: "An account with this email already exists."

`POST /login` stays unimplemented (Step 3).

## Database changes
No database changes. The `users` table in `database/db.py` already has `name`, `email` (`NOT NULL UNIQUE`), `password_hash`, and `created_at` with a default.

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html` — refill `name` and `email` after an error, never the password; add `minlength="8"` to the password input; use `url_for('register')` for the form action
  - `templates/login.html` — show "Account created. Please sign in." above the form when `request.args` contains `registered=1`

## Files to change
- `app.py` — accept GET and POST in `register()` and handle the submission
- `database/db.py` — add `create_user(name, email, password)`, which hashes the password, inserts the row, and returns the new user id
- `templates/register.html`
- `templates/login.html`
- `static/css/style.css` — add `.auth-success` beside `.auth-error`

## Files to create
- `tests/conftest.py` — `app` fixture that points `database.db.DB_PATH` at a temporary file and calls `init_db()`
- `tests/test_registration.py` — tests for the cases in the definition of done

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (`generate_password_hash`); never store, log, or re-render the plain password
- Use CSS variables — never hardcode hex values; `.auth-success` can use `--accent` and `--accent-light`
- All templates extend `base.html`
- Lowercase the email before storing it, because the `UNIQUE` constraint is case-sensitive
- Detect duplicates by catching `sqlite3.IntegrityError` from the insert, not only by a prior `SELECT`, so simultaneous submissions cannot cause a 500
- Always close the connection, including on errors, following the `try`/`finally` pattern in `database/db.py`
- Validate on the server even though the inputs have HTML validation attributes
- Do not add `secret_key`, sessions, or `flash`; the confirmation uses the query parameter
- Leave all other stub routes unchanged

## Definition of done
- [ ] `GET /register` shows the empty form
- [ ] Submitting valid details redirects to the sign-in page, which shows "Account created. Please sign in."
- [ ] Opening `/login` directly does not show that message
- [ ] The new row in `users` has the submitted name, a lowercase email, a `created_at` value, and a hash that `check_password_hash` accepts for the submitted password
- [ ] A blank or whitespace-only name, or a missing field, shows "Please fill in all fields."
- [ ] A malformed email such as `abc@def` shows "Please enter a valid email address."
- [ ] A 7-character password is rejected and an 8-character password is accepted
- [ ] Registering `DEMO@spendly.com` shows "An account with this email already exists." and adds no row
- [ ] After any error, name and email are still filled in and the password is empty
- [ ] Invalid submissions sent without the browser form (for example with `curl`) are also rejected, and add no row
- [ ] A name such as `Robert'); DROP TABLE users;--` is stored and shown as plain text
- [ ] `python -m pytest` passes and leaves `expense_tracker.db` unmodified by the test registrations

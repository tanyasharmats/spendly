# Spec: Login and Logout

## Overview
Let registered users sign in and out. Today the sign-in form returns 405 when submitted, `/logout` is a stub, and the navbar always shows the signed-out links. This step checks the submitted email and password against the `users` table, remembers the user in a Flask session, shows who is signed in on every page, and lets them sign out. It follows Registration (Step 2), which creates the accounts, and provides the signed-in user that the profile page (Step 4) and the expense features (Steps 7 to 9) need.

## Depends on
- Step 1: Database setup (`get_db()` and the `users` table)
- Step 2: Registration (accounts with hashed passwords and lowercase emails)

## Routes
- `POST /login` — check the credentials and start a session — public
- `POST /logout` — end the session and redirect to `/login` — public (does nothing harmful when already signed out)

`POST /logout` replaces the `GET /logout` stub, so `GET /logout` returns 405. Logging out changes state, so it must not be triggered by a link, a prefetch, or an image on another site.

Behaviour of `/login` (both methods are handled by the existing `login()` view):

| Case | Response |
| --- | --- |
| `GET`, signed out | Render the form, as today |
| `POST`, valid credentials | Start the session, then 302 redirect to `/` |
| `POST`, email or password missing | Re-render `login.html` with "Please fill in all fields.", status 400 |
| `POST`, unknown email or wrong password | Re-render `login.html` with "Incorrect email or password.", status 401 |
| `GET` or `POST`, already signed in | 302 redirect to `/` |

`/register` also redirects to `/` when the user is already signed in, for both methods. Otherwise its Step 2 behaviour is unchanged.

Login redirects to `/` because `/profile` is still a plain-text stub with no navbar. Step 4 can change the destination.

## Database changes
No database changes. The `users` table in `database/db.py` already has `id`, `name`, `email`, and `password_hash`. Two read-only helper functions are added (see "Files to change").

## Templates
- **Create:** none
- **Modify:**
  - `templates/base.html` — when `g.user` is set, replace "Sign in" and "Get started" with the user's name and a "Sign out" button, which is a small `<form method="POST">` posting to `url_for('logout')`; otherwise keep the current links
  - `templates/login.html` — refill `email` after an error, never the password; use `url_for('login')` for the form action

## Files to change
- `app.py`
  - set `app.secret_key` from the `SECRET_KEY` environment variable, with a clearly named development-only fallback
  - set `SESSION_COOKIE_SAMESITE` to `"Lax"`
  - add a `before_request` function that sets `g.user` from `session["user_id"]`, or to `None`
  - handle GET and POST in `login()`, implement `logout()`, and move it out of the placeholder section
  - redirect signed-in users away from `register()`
- `database/db.py`
  - `get_user_by_id(user_id)` — return the user's row, or `None`
  - `verify_user(email, password)` — return the user's row if the credentials match, otherwise `None`
- `templates/base.html`
- `templates/login.html`
- `static/css/style.css` — navbar styles for the user's name and the sign-out button
- `CLAUDE.md` — mark Step 3 complete and update the "Current state" and navbar notes that this step makes outdated

## Files to create
- `tests/test_login_logout.py` — tests for the cases in the definition of done

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; compare with `check_password_hash`, and never store, log, or re-render the plain password
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Strip and lowercase the email before looking it up; never strip the password
- Do not apply the 8-character minimum at login: the demo password `demo123` has 7 characters
- Use the same message and status for an unknown email and a wrong password
- Store only `user_id` in the session, and call `session.clear()` before setting it and on logout
- If `session["user_id"]` no longer matches a user, clear the session and treat the visitor as signed out
- Always close database connections, following the `try`/`finally` pattern in `database/db.py`
- The "Sign out" button must stay visible on small screens, where `style.css` hides `.nav-links a:not(.nav-cta)`
- Leave the `/profile` and `/expenses/...` stubs unchanged and public; each later step protects its own routes
- Out of scope: "remember me", password reset, `next` redirects, rate limiting, and changing the landing page's "Create free account" buttons for signed-in users

## Definition of done
- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to `/`, and the navbar shows "Demo User" and "Sign out" instead of "Sign in" and "Get started"
- [ ] Signing in as ` DEMO@Spendly.com ` (extra spaces, mixed case) with the correct password also works
- [ ] A newly registered user can sign in with the password they chose
- [ ] The navbar still shows the user as signed in on `/terms` and `/privacy`, and after a page refresh
- [ ] A wrong password and an unknown email both show "Incorrect email or password." with status 401
- [ ] A missing or blank email or password shows "Please fill in all fields." with status 400
- [ ] After any error, the email is still filled in, the password is empty, and the visitor is not signed in
- [ ] "Sign out" leads to the sign-in page, and the navbar shows the signed-out links again
- [ ] Posting to `/logout` while signed out redirects to `/login` without an error
- [ ] `GET /logout` returns 405 and leaves the user signed in
- [ ] Opening `/login` or `/register` while signed in redirects to `/`
- [ ] Deleting the signed-in user's row and reloading shows the signed-out navbar, not an error
- [ ] An email such as `' OR '1'='1` is rejected as incorrect credentials
- [ ] At a phone-sized window width, "Sign out" is visible and works
- [ ] A signed-in user's name containing HTML is shown as plain text in the navbar
- [ ] `python -m pytest` passes, including the existing registration tests, and does not modify `expense_tracker.db`

# Spec: Date Filter for Profile Page

## Overview
Step 6 lets a signed-in user narrow the profile page to a date range. Until now
the page always covers every expense the user has ever recorded. This step adds a
filter bar with quick presets (This month, Last 3 months, Last 6 months, All time)
and a custom From / To range. The summary stats, transaction list, and category
breakdown all follow the chosen range; the user info card does not. The range is
held in the URL query string, so a filtered view can be refreshed, bookmarked,
and navigated with the Back button. It comes before Steps 7–9 so that the page
stays useful once users start adding their own expenses.

## Depends on
- Step 1: Database setup (`expenses.date` is stored as YYYY-MM-DD text)
- Step 3: Login and logout (`session["user_id"]` and the `/profile` guard)
- Step 4: Profile page design (`templates/profile.html`)
- Step 5: Backend routes for profile page (`database/queries.py`)

## Routes
No new routes. The existing route accepts two optional query parameters:
- `GET /profile?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD` — profile page limited to
  the range — logged-in

| Input | Behaviour |
|---|---|
| Both missing or blank | All time, same as today (200) |
| Only `date_from` | From that date onwards (200) |
| Only `date_to` | Up to and including that date (200) |
| Both valid | Inclusive at both ends (200); the same date twice means one day |
| Either one is not a real date (`abc`, `2026-02-30`) | Show "Please enter a valid date." with all-time data (400) |
| `date_from` after `date_to` | Show "The start date must be on or before the end date." with all-time data (400) |

Presets are plain links to `/profile` with these parameters. "Today" is the
server's date:

| Preset | `date_from` | `date_to` |
|---|---|---|
| This month | First day of this month | Last day of this month |
| Last 3 months | First day of the month two months ago | Last day of this month |
| Last 6 months | First day of the month five months ago | Last day of this month |
| All time | Omitted | Omitted |

Ranges use whole calendar months and end on the last day of this month because
the demo data includes dates later in the current month.

## Database changes
No database changes. `expenses.date` is ISO text, so it sorts and compares
correctly as a string.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter bar between the user info card and the summary stats
  - Preset links, with the active one marked by a class and `aria-current="true"`
  - A `GET` form with labelled `<input type="date">` fields named `date_from` and
    `date_to`, and an "Apply" button; the fields keep the applied range
  - The validation error, when there is one, using the existing `auth-error` class
    and `role="alert"`
  - "No expenses in this period." in place of the table rows and of the category
    list when a date range is applied and empty, or "No expenses yet." when no range
    is applied
  - Filter bar styles go in the page's existing `<style>` block, and it must wrap
    cleanly on narrow screens

## Files to change
- `app.py` — read and validate the parameters in `profile()`, build the presets,
  and pass the range to the query helpers
- `database/queries.py` — add optional `date_from=None` and `date_to=None` keyword
  parameters to `get_summary_stats()`, `get_recent_transactions()`, and
  `get_category_breakdown()`
- `templates/profile.html` — the changes listed above
- `CLAUDE.md` — add Step 6 to the roadmap as complete, remove the line saying Step 6
  is not defined, and describe the filter under "Current state"

## Files to create
- `tests/test_date_filter.py` — tests for the query helpers, validation, presets,
  and page

## New dependencies
No new dependencies. Use the standard `datetime` and `calendar` modules.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only. SQL fragments may be joined conditionally, but only
  from fixed strings; dates are always bound with `?`
- Passwords hashed with werkzeug (no changes to auth in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles and no JavaScript; the filter must work with plain links and a form
- Every query keeps `WHERE user_id = ?`. The user always comes from the session,
  never from the query string
- Keep the login check first in `profile()`, before any parameter is read
- Validate in `app.py`; the helpers in `database/queries.py` stay free of Flask
  imports and can assume valid input
- Pass dates to SQL in YYYY-MM-DD form. `date.fromisoformat()` also accepts forms
  such as `20260105`, so convert the parsed value back with `.isoformat()`
- Write the date condition once and share it between the three helpers
- Calling the helpers without dates must behave exactly as before, so the existing
  tests pass unchanged
- The transaction list keeps its limit of 10, applied after the date filter. Stats
  and the breakdown count every expense in the range
- Category percentages are recalculated for the range and still total 100
- Month arithmetic must work across a year boundary (in January, "Last 3 months"
  starts on 1 November of the previous year). Put it in a function that takes
  today's date as an argument, so it can be tested with fixed dates
- Leave the Step 7, 8, and 9 stubs in place

## Definition of done
Sign in as `demo@spendly.com` / `demo123`. Steps marked * assume the database was
seeded this month; otherwise use the month the demo expenses fall in.

- [ ] `/profile` with no parameters shows the same data as before, with "All time" marked active
- [ ] "This month" shows ₹6,799.00, 8 transactions, and top category Shopping *
- [ ] Setting From to the 5th and To to the 11th shows exactly 3 transactions (Transport, Bills, Health), a total of ₹2,570.00, and top category Bills, so both end dates are included *
- [ ] For that range, the category percentages total 100%
- [ ] Setting only From, or only To, filters on that side alone
- [ ] After applying a range, the URL contains it, both fields still show it, and refreshing keeps it
- [ ] Choosing a preset marks it active; a custom range that matches no preset marks none
- [ ] A range with no expenses shows ₹0.00, 0 transactions, "—" as top category, and "No expenses in this period."
- [ ] A newly registered user sees "No expenses yet." on `/profile`
- [ ] `/profile?date_from=abc` shows "Please enter a valid date." with all-time data and does not crash
- [ ] A From date after the To date shows "The start date must be on or before the end date."
- [ ] Opening `/profile?date_from=2026-01-01` while signed out redirects to `/login`
- [ ] A user never sees another user's expenses, whatever the range
- [ ] The filter bar is usable with the keyboard and does not overflow at 375px wide
- [ ] `python -m pytest` passes, including the existing tests without changes

"""Read-only queries for the profile page. Each returns data ready to display."""

from datetime import date, datetime

from database.db import get_db

# Filters on :date_from and :date_to, given as YYYY-MM-DD. Both ends are
# inclusive, and None leaves that end open.
IN_DATE_RANGE = """
    (:date_from IS NULL OR date >= :date_from)
    AND (:date_to IS NULL OR date <= :date_to)
"""


# ------------------------------------------------------------------ #
# User info                                                           #
# ------------------------------------------------------------------ #

def get_user_by_id(user_id):
    """Return a dict with name, email and member_since, or None if there is no such user.

    Unlike database.db.get_user_by_id, this never includes the password hash.
    """
    conn = get_db()
    try:
        user = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()

    if user is None:
        return None
    return {
        "name": user["name"],
        "email": user["email"],
        "member_since": datetime.fromisoformat(user["created_at"]).strftime("%B %Y"),
    }


# ------------------------------------------------------------------ #
# Transaction history                                                 #
# ------------------------------------------------------------------ #

def get_recent_transactions(user_id, limit=10, date_from=None, date_to=None):
    """Return the user's latest expenses, newest first, as a list of dicts."""
    conn = get_db()
    try:
        rows = conn.execute(
            f"""
            SELECT date, description, category, amount
            FROM expenses
            WHERE user_id = :user_id AND {IN_DATE_RANGE}
            ORDER BY date DESC, id DESC
            LIMIT :limit
            """,
            {
                "user_id": user_id,
                "date_from": date_from,
                "date_to": date_to,
                "limit": limit,
            },
        ).fetchall()
    finally:
        conn.close()

    transactions = []
    for row in rows:
        day = date.fromisoformat(row["date"])
        transactions.append(
            {
                "date": f"{day.day} {day.strftime('%b %Y')}",
                "description": row["description"] or "—",
                "category": row["category"],
                "amount": row["amount"],
            }
        )
    return transactions


# ------------------------------------------------------------------ #
# Summary stats                                                       #
# ------------------------------------------------------------------ #

def get_summary_stats(user_id, date_from=None, date_to=None):
    """Return a dict with total_spent, transaction_count and top_category.

    top_category has the highest total; ties go to the first name alphabetically.
    """
    conn = get_db()
    try:
        # Rounded to paise, so float error cannot decide a tie.
        rows = conn.execute(
            f"""
            SELECT category, COUNT(*) AS count, ROUND(SUM(amount), 2) AS total
            FROM expenses
            WHERE user_id = :user_id AND {IN_DATE_RANGE}
            GROUP BY category
            ORDER BY total DESC, category ASC
            """,
            {"user_id": user_id, "date_from": date_from, "date_to": date_to},
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return {"total_spent": 0, "transaction_count": 0, "top_category": "—"}
    return {
        "total_spent": round(sum(row["total"] for row in rows), 2),
        "transaction_count": sum(row["count"] for row in rows),
        "top_category": rows[0]["category"],
    }


# ------------------------------------------------------------------ #
# Category breakdown                                                  #
# ------------------------------------------------------------------ #

def get_category_breakdown(user_id, date_from=None, date_to=None):
    """Return a dict with name, amount and pct per category, largest amount first.

    pct is a whole number. The values always total 100, unless the list is empty.
    """
    conn = get_db()
    try:
        # Rounded to paise, so float error cannot decide a tie.
        rows = conn.execute(
            f"""
            SELECT category, ROUND(SUM(amount), 2) AS total
            FROM expenses
            WHERE user_id = :user_id AND {IN_DATE_RANGE}
            GROUP BY category
            ORDER BY total DESC, category ASC
            """,
            {"user_id": user_id, "date_from": date_from, "date_to": date_to},
        ).fetchall()
    finally:
        conn.close()

    grand_total = sum(row["total"] for row in rows)
    if not grand_total:
        return []

    categories = [
        {
            "name": row["category"],
            "amount": row["total"],
            "pct": round(row["total"] / grand_total * 100),
        }
        for row in rows
    ]
    # Rounding can leave the sum off 100, so the largest category absorbs the difference.
    categories[0]["pct"] += 100 - sum(category["pct"] for category in categories)
    return categories

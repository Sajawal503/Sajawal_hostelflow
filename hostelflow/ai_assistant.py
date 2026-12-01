"""Read-only AI assistant for Sajawal HostelFlow.

The assistant answers only from real database records. It never
invents financial information, and if data is unavailable it says so.
It is read-only: it cannot transfer money, approve payments, change
balances, or delete records. No external API key is required — the
assistant runs locally against the SQLite database. If an external
LLM API key is configured (HOSTELFLOW_AI_API_KEY), a future mode can
use it; the local answers below remain the fallback.
"""
import re

from . import config
from . import database as db
from . import services as svc


def _fmt(n):
    return "Rs. {:,}".format(int(n))


def answer(conn, question):
    """Answer a question from real records. Returns a plain-text answer."""
    q = (question or "").strip().lower()
    if not q:
        return "Please ask a question about the hostel's expenses, members, wallets or payments."

    month = db.today_iso()[:7]

    # Total expenses this month.
    if "month" in q and "expense" in q:
        tot = svc.dashboard_totals(conn, month)
        return ("This month (%s) total expenses are %s, across %s members. "
                "Total expenses overall are %s."
                % (month, _fmt(tot["month_expenses"]),
                   tot["total_members"], _fmt(tot["total_expenses"])))

    # Hostel wallet balance.
    if "hostel wallet" in q and ("balance" in q or "how much" in q or "current" in q):
        bal = svc.wallet_balance(conn, "hostel", "hostel")
        return "The common hostel wallet balance is %s." % _fmt(bal)

    # Pending dues.
    if "pending" in q and ("due" in q or "dues" in q or "member" in q):
        dues = svc.outstanding_dues(conn)
        if not dues:
            return "No member has pending dues right now."
        lines = ["Members with pending dues:"]
        for d in dues:
            lines.append("- %s: %s pending (share %s, paid %s)"
                         % (d["name"], _fmt(d["due"]), _fmt(d["share"]),
                            _fmt(d["paid"])))
        return "\n".join(lines)

    # How much has each member paid.
    if ("each member" in q and "paid" in q) or "member-wise" in q and "paid" in q:
        members = svc.list_members(conn)
        if not members:
            return "There are no members recorded yet."
        lines = ["Payments by member (verified only):"]
        for m in members:
            t = svc.member_totals(conn, m["id"])
            lines.append("- %s: paid %s of %s share, %s pending"
                         % (m["name"], _fmt(t["paid"]), _fmt(t["share"]),
                            _fmt(t["pending"])))
        return "\n".join(lines)

    # Recent transactions.
    if "recent transaction" in q or "recent payment" in q:
        tx = conn.execute(
            "SELECT * FROM wallet_transactions ORDER BY created_at DESC LIMIT 5"
        ).fetchall()
        if not tx:
            return "There are no wallet transactions recorded yet."
        lines = ["Recent wallet transactions:"]
        for t in tx:
            lines.append("- %s %s %s (%s) — %s"
                         % (t["created_at"][:10], t["direction"],
                            _fmt(t["amount"]), t["kind"],
                            t["description"] or ""))
        return "\n".join(lines)

    # Monthly financial summary.
    if "monthly" in q and "summary" in q:
        tot = svc.dashboard_totals(conn, month)
        cats = svc.category_totals(conn, month)
        lines = ["Monthly financial summary for %s:" % month,
                 "- Expenses: %s" % _fmt(tot["month_expenses"]),
                 "- Collected (verified): %s" % _fmt(tot["collected"]),
                 "- Pending dues: %s" % _fmt(tot["pending"]),
                 "- Hostel wallet: %s" % _fmt(tot["hostel_wallet"])]
        if cats:
            top = cats[0]
            lines.append("- Largest category: %s (%s)"
                         % (top["category"], _fmt(top["t"])))
        return "\n".join(lines)

    # Which category costs the most.
    if "category" in q and ("most" in q or "highest" in q or "cost" in q):
        cats = svc.category_totals(conn)
        if not cats or cats[0]["t"] == 0:
            return "No expenses have been recorded yet, so there is no largest category."
        top = cats[0]
        return ("The most expensive category is %s at %s in total."
                % (top["category"], _fmt(top["t"])))

    # A specific member's financial history.
    m = re.search(r"(?:member|about|for)\s+([a-z][a-z ]+)", q)
    if m and ("history" in q or "financial" in q or "dues" in q or "paid" in q):
        name = m.group(1).strip()
        rows = svc.list_members(conn, query=name)
        if not rows:
            return "I could not find a member named '%s'." % name
        member = rows[0]
        t = svc.member_totals(conn, member["id"])
        return ("%s — share %s, paid %s, pending %s, personal wallet %s."
                % (member["name"], _fmt(t["share"]), _fmt(t["paid"]),
                   _fmt(t["pending"]), _fmt(t["wallet"])))

    # Total expenses overall.
    if "total expense" in q or "total expenses" in q:
        tot = svc.dashboard_totals(conn)
        return "Total hostel expenses are %s." % _fmt(tot["total_expenses"])

    return ("I can answer from the hostel records — try asking about this "
            "month's expenses, the hostel wallet balance, pending dues, "
            "what each member has paid, recent transactions, a monthly "
            "summary, the most expensive category, or a member's history. "
            "I cannot transfer money, approve payments, or change records.")

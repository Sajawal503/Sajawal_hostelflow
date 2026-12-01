"""Business logic for Sajawal HostelFlow.

All money is whole Pakistani Rupees (int). Every function that moves
money runs inside one SQLite transaction so a transfer or a payment
can never be half-applied. A payment reference is never treated as
proof of receipt; verification is a separate manual step.
"""
import random
import string

from . import database as db

# Payment methods and statuses (kept as plain constants).
METHODS = ("cash", "jazzcash", "easypaisa")
PAY_STATUSES = ("pending", "submitted", "verified", "rejected", "failed")
HOSTEL_WALLET_ID = "wallet_hostel"


def new_id(prefix="id"):
    return prefix + "".join(
        random.choices(string.ascii_lowercase + string.digits, k=10)
    )


def _round_share(amount, n):
    """Round-half-up to match the original app (Python round() is banker's)."""
    if n <= 0:
        return 0
    return int(amount / n + 0.5)


def audit(conn, action, entity_type="", entity_id="", details="", actor="admin"):
    conn.execute(
        "INSERT INTO audit_logs (timestamp, actor, action, entity_type, entity_id, details)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (db.now_iso(), actor, action, entity_type, entity_id, details),
    )


# ---------------------------------------------------------------- members
def add_member(conn, name, phone="", notes=""):
    name = (name or "").strip()
    if not name:
        raise ValueError("Member name is required.")
    mid = new_id("m")
    conn.execute(
        "INSERT INTO members (id, name, phone, active, notes, created_at)"
        " VALUES (?, ?, ?, 1, ?, ?)",
        (mid, name, (phone or "").strip(), notes or "", db.now_iso()),
    )
    # Every member gets a personal wallet (balance 0).
    conn.execute(
        "INSERT INTO wallets (id, owner_type, owner_id, balance, created_at)"
        " VALUES (?, 'member', ?, 0, ?)",
        ("wallet_" + mid, mid, db.now_iso()),
    )
    audit(conn, "member.add", "member", mid, name)
    return mid


def edit_member(conn, member_id, name=None, phone=None, notes=None):
    row = conn.execute(
        "SELECT * FROM members WHERE id = ?", (member_id,)
    ).fetchone()
    if row is None:
        raise ValueError("Member not found: %s" % member_id)
    name = row["name"] if name is None else (name or "").strip()
    if not name:
        raise ValueError("Member name is required.")
    conn.execute(
        "UPDATE members SET name=?, phone=?, notes=? WHERE id=?",
        (name,
         row["phone"] if phone is None else (phone or "").strip(),
         row["notes"] if notes is None else (notes or ""),
         member_id),
    )
    audit(conn, "member.edit", "member", member_id, name)


def set_member_active(conn, member_id, active):
    conn.execute(
        "UPDATE members SET active=? WHERE id=?", (1 if active else 0, member_id)
    )
    audit(conn, "member.active" if active else "member.inactive",
          "member", member_id, "")


def get_member(conn, member_id):
    return conn.execute(
        "SELECT * FROM members WHERE id = ?", (member_id,)
    ).fetchone()


def list_members(conn, query="", active_only=False):
    sql = "SELECT * FROM members"
    params = []
    clauses = []
    if query:
        clauses.append("(name LIKE ? OR phone LIKE ?)")
        params += ["%" + query + "%", "%" + query + "%"]
    if active_only:
        clauses.append("active = 1")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY name COLLATE NOCASE"
    return conn.execute(sql, params).fetchall()


def delete_member(conn, member_id):
    """Delete a member only if they have no financial history.

    Past expense shares and payments are protected: a member with any
    share or payment record cannot be deleted (deactivate instead).
    """
    n = conn.execute(
        "SELECT COUNT(*) c FROM expense_shares WHERE member_id=?",
        (member_id,),
    ).fetchone()["c"]
    n += conn.execute(
        "SELECT COUNT(*) c FROM expense_payments WHERE member_id=? OR payer_id=?",
        (member_id, member_id),
    ).fetchone()["c"]
    if n > 0:
        raise ValueError(
            "Cannot delete: this member has financial history. "
            "Deactivate the member instead."
        )
    conn.execute("DELETE FROM wallets WHERE owner_type='member' AND owner_id=?",
                 (member_id,))
    conn.execute("DELETE FROM members WHERE id=?", (member_id,))
    audit(conn, "member.delete", "member", member_id, "")


# ---------------------------------------------------------------- expenses
def _category_id(conn, category):
    row = conn.execute(
        "SELECT id FROM expense_categories WHERE name=?", (category,)
    ).fetchone()
    if row is None:
        cur = conn.execute(
            "INSERT INTO expense_categories (name) VALUES (?)", (category,)
        )
        return cur.lastrowid
    return row["id"]


def add_expense(conn, title, amount, member_ids, category="Other",
                description="", date=None, custom_shares=None):
    """Create an expense and its shares.

    Equal split (default): amount divided equally, round-half-up.
    Custom split: custom_shares = {member_id: amount}; must sum to amount.
    Returns the expense id.
    """
    title = (title or "").strip()
    if not title:
        raise ValueError("Expense title is required.")
    amount = int(amount)
    if amount <= 0:
        raise ValueError("Expense amount must be greater than zero.")
    member_ids = list(dict.fromkeys(member_ids or []))
    if not member_ids:
        raise ValueError("Select at least one member.")
    for mid in member_ids:
        if get_member(conn, mid) is None:
            raise ValueError("Unknown member: %s" % mid)

    if custom_shares is not None:
        shares = {}
        for mid in member_ids:
            v = int(custom_shares.get(mid, 0))
            if v < 0:
                raise ValueError("Share amounts cannot be negative.")
            shares[mid] = v
        if sum(shares.values()) != amount:
            raise ValueError(
                "Custom shares sum to Rs. %s but the expense is Rs. %s."
                % (sum(shares.values()), amount)
            )
    else:
        per = _round_share(amount, len(member_ids))
        shares = {mid: per for mid in member_ids}
        # Fix rounding drift on the last share so shares sum exactly.
        drift = amount - sum(shares.values())
        if drift:
            shares[member_ids[-1]] += drift

    eid = new_id("e")
    cat_id = _category_id(conn, category)
    conn.execute(
        "INSERT INTO expenses (id, title, description, amount, category_id, date, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (eid, title, description or "", amount, cat_id,
         date or db.today_iso(), db.now_iso()),
    )
    for mid, amt in shares.items():
        conn.execute(
            "INSERT INTO expense_shares (id, expense_id, member_id, amount_assigned)"
            " VALUES (?, ?, ?, ?)",
            (new_id("s"), eid, mid, amt),
        )
    audit(conn, "expense.add", "expense", eid,
          "%s Rs. %s" % (title, amount))
    return eid


def edit_expense(conn, expense_id, title=None, amount=None, category=None,
                 description=None, date=None):
    row = conn.execute(
        "SELECT * FROM expenses WHERE id=?", (expense_id,)
    ).fetchone()
    if row is None:
        raise ValueError("Expense not found: %s" % expense_id)
    new_title = row["title"] if title is None else (title or "").strip()
    if not new_title:
        raise ValueError("Expense title is required.")
    new_amount = row["amount"] if amount is None else int(amount)
    if new_amount <= 0:
        raise ValueError("Expense amount must be greater than zero.")
    # Re-split equally if the amount changed (shares keep equal split).
    if new_amount != row["amount"]:
        shares = conn.execute(
            "SELECT * FROM expense_shares WHERE expense_id=?",
            (expense_id,),
        ).fetchall()
        mids = [s["member_id"] for s in shares]
        per = _round_share(new_amount, len(mids)) if mids else 0
        for s in shares:
            conn.execute(
                "UPDATE expense_shares SET amount_assigned=? WHERE id=?",
                (per, s["id"]),
            )
        drift = new_amount - per * len(mids)
        if drift and mids:
            last = shares[-1]["id"]
            conn.execute(
                "UPDATE expense_shares SET amount_assigned=amount_assigned+? WHERE id=?",
                (drift, last),
            )
    conn.execute(
        "UPDATE expenses SET title=?, description=?, amount=?, category_id=?, date=? WHERE id=?",
        (new_title,
         row["description"] if description is None else (description or ""),
         new_amount,
         row["category_id"] if category is None else _category_id(conn, category),
         row["date"] if date is None else date,
         expense_id),
    )
    audit(conn, "expense.edit", "expense", expense_id, new_title)


def delete_expense(conn, expense_id):
    """Delete an expense and its shares/payments (admin action, audited)."""
    conn.execute("DELETE FROM expenses WHERE id=?", (expense_id,))
    audit(conn, "expense.delete", "expense", expense_id, "")


def get_expense(conn, expense_id):
    return conn.execute(
        "SELECT e.*, c.name AS category FROM expenses e"
        " LEFT JOIN expense_categories c ON c.id = e.category_id"
        " WHERE e.id=?",
        (expense_id,),
    ).fetchone()


def list_expenses(conn, category=None, month=None, query=""):
    sql = ("SELECT e.*, c.name AS category FROM expenses e"
           " LEFT JOIN expense_categories c ON c.id = e.category_id")
    clauses, params = [], []
    if category:
        clauses.append("c.name = ?")
        params.append(category)
    if month:
        clauses.append("substr(e.date, 1, 7) = ?")
        params.append(month)
    if query:
        clauses.append("(e.title LIKE ? OR e.description LIKE ?)")
        params += ["%" + query + "%", "%" + query + "%"]
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY e.date DESC, e.created_at DESC"
    return conn.execute(sql, params).fetchall()


def expense_shares(conn, expense_id):
    return conn.execute(
        "SELECT s.*, m.name AS member_name FROM expense_shares s"
        " JOIN members m ON m.id = s.member_id WHERE s.expense_id=?"
        " ORDER BY m.name COLLATE NOCASE",
        (expense_id,),
    ).fetchall()


def share_paid_status(conn, expense_id, member_id):
    """Amount paid towards one member's share of one expense (verified only)."""
    row = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expense_payments"
        " WHERE expense_id=? AND member_id=? AND status='verified'",
        (expense_id, member_id),
    ).fetchone()
    return row["t"]


# ------------------------------------------------- flexible payer allocation
def record_payment(conn, expense_id, member_id, payer_id, amount,
                   method="cash", reference="", payment_date=None):
    """Record a payment towards a member's share, by whoever actually paid.

    member_id = the member responsible for the share.
    payer_id  = the member who actually paid (may differ).
    One member may pay for several members; several members may
    contribute towards one member's share. Duplicate references are
    rejected. Status starts as 'pending' until manually verified.
    Returns the payment id.
    """
    if method not in METHODS:
        raise ValueError("Unknown payment method: %s" % method)
    amount = int(amount)
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero.")
    if get_member(conn, member_id) is None or get_member(conn, payer_id) is None:
        raise ValueError("Unknown member in payment.")
    share = conn.execute(
        "SELECT * FROM expense_shares WHERE expense_id=? AND member_id=?",
        (expense_id, member_id),
    ).fetchone()
    if share is None:
        raise ValueError("This member has no share in the expense.")
    already = share_paid_status(conn, expense_id, member_id)
    pending = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expense_payments"
        " WHERE expense_id=? AND member_id=? AND status IN ('pending','submitted')",
        (expense_id, member_id),
    ).fetchone()["t"]
    if already + pending + amount > share["amount_assigned"]:
        raise ValueError(
            "Payment of Rs. %s exceeds the remaining share of Rs. %s."
            % (amount, share["amount_assigned"] - already - pending)
        )
    if reference:
        dup = conn.execute(
            "SELECT COUNT(*) c FROM expense_payments WHERE reference=? AND reference<>''",
            (reference,),
        ).fetchone()["c"]
        if dup:
            raise ValueError("Duplicate payment reference: %s" % reference)
    pid = new_id("p")
    conn.execute(
        "INSERT INTO expense_payments (id, expense_id, member_id, payer_id, amount,"
        " payment_date, reference, method, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
        (pid, expense_id, member_id, payer_id, amount,
         payment_date or db.today_iso(), reference or "", method, db.now_iso()),
    )
    audit(conn, "payment.record", "expense_payment", pid,
          "Rs. %s for %s paid by %s (%s)" % (amount, member_id, payer_id, method))
    return pid


def submit_payment_request(conn, expense_payment_id, reference=""):
    """Move a recorded payment to 'submitted' (member claims they paid)."""
    row = conn.execute(
        "SELECT * FROM expense_payments WHERE id=?", (expense_payment_id,)
    ).fetchone()
    if row is None:
        raise ValueError("Payment not found.")
    if row["status"] not in ("pending",):
        raise ValueError("Only a pending payment can be submitted.")
    conn.execute(
        "UPDATE expense_payments SET status='submitted', reference=? WHERE id=?",
        (reference or row["reference"], expense_payment_id),
    )
    conn.execute(
        "INSERT INTO payment_requests (id, expense_payment_id, member_id, amount,"
        " method, reference, status, submitted_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'submitted', ?)",
        (new_id("pr"), expense_payment_id, row["member_id"], row["amount"],
         row["method"], reference or row["reference"], db.now_iso()),
    )
    audit(conn, "payment.submit", "expense_payment", expense_payment_id, "")


def verify_payment(conn, expense_payment_id, decision, verified_by="admin",
                   note=""):
    """Manual admin verification. A reference alone never verifies money.

    decision: 'verified' or 'rejected'. Updates the payment, the
    matching payment_request, and writes a verification record.
    """
    if decision not in ("verified", "rejected"):
        raise ValueError("Decision must be 'verified' or 'rejected'.")
    row = conn.execute(
        "SELECT * FROM expense_payments WHERE id=?", (expense_payment_id,)
    ).fetchone()
    if row is None:
        raise ValueError("Payment not found.")
    if row["status"] not in ("pending", "submitted"):
        raise ValueError("This payment has already been decided.")
    conn.execute(
        "UPDATE expense_payments SET status=? WHERE id=?",
        (decision, expense_payment_id),
    )
    req = conn.execute(
        "SELECT * FROM payment_requests WHERE expense_payment_id=?",
        (expense_payment_id,),
    ).fetchone()
    if req is not None:
        conn.execute(
            "UPDATE payment_requests SET status=?, verified_at=?, verified_by=? WHERE id=?",
            (decision, db.now_iso(), verified_by, req["id"]),
        )
        conn.execute(
            "INSERT INTO payment_verifications (id, payment_request_id, verified_by, decision, note, verified_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (new_id("pv"), req["id"], verified_by, decision, note or "",
             db.now_iso()),
        )
    audit(conn, "payment." + decision, "expense_payment",
          expense_payment_id, "by %s" % verified_by)


# ---------------------------------------------------------------- wallets
def get_wallet(conn, owner_type, owner_id):
    return conn.execute(
        "SELECT * FROM wallets WHERE owner_type=? AND owner_id=?",
        (owner_type, owner_id),
    ).fetchone()


def wallet_balance(conn, owner_type, owner_id):
    w = get_wallet(conn, owner_type, owner_id)
    return w["balance"] if w else 0


def _wallet_tx(conn, wallet_id, kind, amount, direction,
               counterparty=None, description="", reference=""):
    conn.execute(
        "INSERT INTO wallet_transactions (id, wallet_id, kind, amount, direction,"
        " counterparty_wallet_id, description, reference, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (new_id("wt"), wallet_id, kind, amount, direction,
         counterparty, description or "", reference or "", db.now_iso()),
    )


def wallet_deposit(conn, owner_type, owner_id, amount, description="",
                   reference=""):
    """Add money to a wallet. Returns the new balance."""
    amount = int(amount)
    if amount <= 0:
        raise ValueError("Deposit amount must be greater than zero.")
    w = get_wallet(conn, owner_type, owner_id)
    if w is None:
        raise ValueError("Wallet not found.")
    if reference:
        dup = conn.execute(
            "SELECT COUNT(*) c FROM wallet_transactions WHERE reference=? AND reference<>''",
            (reference,),
        ).fetchone()["c"]
        if dup:
            raise ValueError("Duplicate transaction reference: %s" % reference)
    conn.execute(
        "UPDATE wallets SET balance=balance+? WHERE id=?", (amount, w["id"])
    )
    _wallet_tx(conn, w["id"], "deposit", amount, "in",
               description=description, reference=reference)
    audit(conn, "wallet.deposit", "wallet", w["id"],
          "Rs. %s to %s/%s" % (amount, owner_type, owner_id))
    return w["balance"] + amount


def wallet_withdraw(conn, owner_type, owner_id, amount, description="",
                    reference=""):
    amount = int(amount)
    if amount <= 0:
        raise ValueError("Withdrawal amount must be greater than zero.")
    w = get_wallet(conn, owner_type, owner_id)
    if w is None:
        raise ValueError("Wallet not found.")
    if w["balance"] < amount:
        raise ValueError(
            "Insufficient balance: Rs. %s available." % w["balance"]
        )
    if reference:
        dup = conn.execute(
            "SELECT COUNT(*) c FROM wallet_transactions WHERE reference=? AND reference<>''",
            (reference,),
        ).fetchone()["c"]
        if dup:
            raise ValueError("Duplicate transaction reference: %s" % reference)
    conn.execute(
        "UPDATE wallets SET balance=balance-? WHERE id=?", (amount, w["id"])
    )
    _wallet_tx(conn, w["id"], "withdrawal", amount, "out",
               description=description, reference=reference)
    audit(conn, "wallet.withdraw", "wallet", w["id"],
          "Rs. %s from %s/%s" % (amount, owner_type, owner_id))
    return w["balance"] - amount


def wallet_transfer(conn, from_type, from_id, to_type, to_id, amount,
                    description="", reference=""):
    """Atomic transfer between two wallets (personal<->hostel, personal<->personal).

    Both legs share one reference and are written in the same
    transaction, so a transfer can never be half-applied.
    Returns the reference used.
    """
    amount = int(amount)
    if amount <= 0:
        raise ValueError("Transfer amount must be greater than zero.")
    if (from_type, from_id) == (to_type, to_id):
        raise ValueError("Sender and receiver wallets must differ.")
    src = get_wallet(conn, from_type, from_id)
    dst = get_wallet(conn, to_type, to_id)
    if src is None or dst is None:
        raise ValueError("Wallet not found.")
    if src["balance"] < amount:
        raise ValueError(
            "Insufficient balance: Rs. %s available." % src["balance"]
        )
    ref = reference or new_id("tx")
    dup = conn.execute(
        "SELECT COUNT(*) c FROM wallet_transactions WHERE reference=?",
        (ref,),
    ).fetchone()["c"]
    if dup:
        raise ValueError("Duplicate transaction reference: %s" % ref)
    conn.execute(
        "UPDATE wallets SET balance=balance-? WHERE id=?", (amount, src["id"])
    )
    conn.execute(
        "UPDATE wallets SET balance=balance+? WHERE id=?", (amount, dst["id"])
    )
    _wallet_tx(conn, src["id"], "transfer_out", amount, "out",
               counterparty=dst["id"], description=description, reference=ref)
    _wallet_tx(conn, dst["id"], "transfer_in", amount, "in",
               counterparty=src["id"], description=description, reference=ref)
    audit(conn, "wallet.transfer", "wallet", src["id"],
          "Rs. %s %s/%s -> %s/%s ref %s"
          % (amount, from_type, from_id, to_type, to_id, ref))
    return ref


def wallet_transactions(conn, owner_type, owner_id, limit=100):
    w = get_wallet(conn, owner_type, owner_id)
    if w is None:
        return []
    return conn.execute(
        "SELECT * FROM wallet_transactions WHERE wallet_id=? ORDER BY created_at DESC LIMIT ?",
        (w["id"], limit),
    ).fetchall()


# ------------------------------------------------------------- calculations
def dashboard_totals(conn, month=None):
    """All dashboard figures, computed from real records."""
    month = month or db.today_iso()[:7]
    members = conn.execute(
        "SELECT COUNT(*) t, COALESCE(SUM(active),0) a FROM members"
    ).fetchone()
    total_exp = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expenses"
    ).fetchone()["t"]
    month_exp = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expenses WHERE substr(date,1,7)=?",
        (month,),
    ).fetchone()["t"]
    collected = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expense_payments WHERE status='verified'"
    ).fetchone()["t"]
    # Pending = sum of all assigned shares minus verified payments.
    assigned = conn.execute(
        "SELECT COALESCE(SUM(amount_assigned),0) t FROM expense_shares"
    ).fetchone()["t"]
    pending = max(0, assigned - collected)
    hostel_bal = wallet_balance(conn, "hostel", "hostel")
    recent_exp = list_expenses(conn)[:5]
    recent_tx = conn.execute(
        "SELECT * FROM wallet_transactions ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    return {
        "total_members": members["t"],
        "active_members": members["a"],
        "inactive_members": members["t"] - members["a"],
        "total_expenses": total_exp,
        "month_expenses": month_exp,
        "month": month,
        "collected": collected,
        "pending": pending,
        "hostel_wallet": hostel_bal,
        "recent_expenses": recent_exp,
        "recent_transactions": recent_tx,
    }


def member_totals(conn, member_id):
    """One member's share / paid / pending across all expenses."""
    shares = conn.execute(
        "SELECT COALESCE(SUM(amount_assigned),0) t FROM expense_shares WHERE member_id=?",
        (member_id,),
    ).fetchone()["t"]
    paid = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expense_payments"
        " WHERE member_id=? AND status='verified'",
        (member_id,),
    ).fetchone()["t"]
    return {
        "share": shares,
        "paid": paid,
        "pending": max(0, shares - paid),
        "wallet": wallet_balance(conn, "member", member_id),
    }


def outstanding_dues(conn):
    """Members with pending dues, highest first."""
    rows = conn.execute(
        "SELECT m.id, m.name, m.phone,"
        " COALESCE((SELECT SUM(amount_assigned) FROM expense_shares s WHERE s.member_id=m.id),0) AS share,"
        " COALESCE((SELECT SUM(amount) FROM expense_payments p WHERE p.member_id=m.id AND p.status='verified'),0) AS paid"
        " FROM members m ORDER BY (share - paid) DESC"
    ).fetchall()
    out = []
    for r in rows:
        due = r["share"] - r["paid"]
        if due > 0:
            out.append({"id": r["id"], "name": r["name"], "phone": r["phone"],
                        "share": r["share"], "paid": r["paid"], "due": due})
    return out


def category_totals(conn, month=None):
    sql = ("SELECT c.name AS category, COALESCE(SUM(e.amount),0) t"
           " FROM expenses e LEFT JOIN expense_categories c ON c.id=e.category_id")
    params = []
    if month:
        sql += " WHERE substr(e.date,1,7)=?"
        params.append(month)
    sql += " GROUP BY c.name ORDER BY t DESC"
    return conn.execute(sql, params).fetchall()


def seed_demo(conn):
    """Demo data matching the original app (10 members, 3 expenses)."""
    names = ["Ahmed Raza", "Bilal Ahmed", "Usman Ghani", "Fahad Malik",
             "Hamza Sheikh", "Imran Tariq", "Junaid Aslam", "Kamran Yousuf",
             "Noman Siddiqui", "Sajawal Khan"]
    mids = []
    for i, n in enumerate(names):
        mids.append(add_member(conn, n, "0300123456%d" % i))
    e1 = add_expense(conn, "Monthly Groceries", 3000, mids[:6], "Groceries",
                     date=db.today_iso())
    e2 = add_expense(conn, "Electricity Bill", 4500, mids[:8], "Utilities",
                     date=db.today_iso())
    e3 = add_expense(conn, "Cook Salary", 8500, mids, "Cook / Staff",
                     date=db.today_iso())
    # Mark some shares as paid (verified) for a realistic demo.
    for s in expense_shares(conn, e1)[:6]:
        pid = record_payment(conn, e1, s["member_id"], s["member_id"],
                             s["amount_assigned"], "cash")
        verify_payment(conn, pid, "verified")
    for s in expense_shares(conn, e2)[:3]:
        pid = record_payment(conn, e2, s["member_id"], s["member_id"],
                             s["amount_assigned"], "cash")
        verify_payment(conn, pid, "verified")
    return {"members": mids, "expenses": [e1, e2, e3]}

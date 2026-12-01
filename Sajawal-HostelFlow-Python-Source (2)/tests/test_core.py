"""Tests for Sajawal HostelFlow core (database + services + AI assistant).

Run:  python -m pytest tests/ -v
Only a test that actually runs and passes is marked passed.
"""
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hostelflow import ai_assistant, database as db, reports, services as svc


@pytest.fixture()
def conn(tmp_path):
    path = str(tmp_path / "test.db")
    db.init_db(path)
    c = db.connect(path)
    yield c
    c.close()


def _members(conn, n=4):
    ids = []
    for i in range(n):
        ids.append(svc.add_member(conn, "Member%d" % (i + 1), "0300000000%d" % i))
    conn.commit()
    return ids


def test_member_crud_and_wallet_created(conn):
    mid = svc.add_member(conn, "Sajawal Khan", "03001234567")
    conn.commit()
    m = svc.get_member(conn, mid)
    assert m["name"] == "Sajawal Khan"
    assert m["active"] == 1
    # Every member gets a personal wallet (balance 0).
    assert svc.wallet_balance(conn, "member", mid) == 0
    svc.edit_member(conn, mid, name="Sajawal K.")
    conn.commit()
    assert svc.get_member(conn, mid)["name"] == "Sajawal K."
    svc.set_member_active(conn, mid, False)
    conn.commit()
    assert svc.get_member(conn, mid)["active"] == 0


def test_member_delete_blocked_with_history(conn):
    mids = _members(conn, 2)
    eid = svc.add_expense(conn, "Groceries", 2000, mids, "Groceries")
    conn.commit()
    with pytest.raises(ValueError):
        svc.delete_member(conn, mids[0])


def test_equal_split_and_rounding(conn):
    mids = _members(conn, 3)
    eid = svc.add_expense(conn, "Rent", 1000, mids, "Rent")
    conn.commit()
    shares = svc.expense_shares(conn, eid)
    amounts = sorted(s["amount_assigned"] for s in shares)
    # 1000 / 3 = 333.33 -> 333, 333, 334 (round-half-up + drift fix).
    assert amounts == [333, 333, 334]
    assert sum(amounts) == 1000


def test_custom_split_must_sum(conn):
    mids = _members(conn, 2)
    with pytest.raises(ValueError):
        svc.add_expense(conn, "Custom", 1000, mids, "Other",
                        custom_shares={mids[0]: 600, mids[1]: 300})
    eid = svc.add_expense(conn, "Custom", 1000, mids, "Other",
                          custom_shares={mids[0]: 600, mids[1]: 400})
    conn.commit()
    shares = {s["member_id"]: s["amount_assigned"]
              for s in svc.expense_shares(conn, eid)}
    assert shares[mids[0]] == 600 and shares[mids[1]] == 400


def test_flexible_payer_allocation(conn):
    # Four members share Rs. 4000 (Rs. 1000 each).
    # Sajawal pays Rs. 3000 for himself, Ali and Ahmed; Hamza pays Rs. 1000.
    mids = _members(conn, 4)
    sajawal, ali, ahmed, hamza = mids
    eid = svc.add_expense(conn, "Groceries", 4000, mids, "Groceries")
    conn.commit()
    # Sajawal pays for himself + Ali + Ahmed (3 x 1000).
    for mid in (sajawal, ali, ahmed):
        pid = svc.record_payment(conn, eid, mid, sajawal, 1000, "cash")
        svc.verify_payment(conn, pid, "verified")
    # Hamza pays for himself.
    pid = svc.record_payment(conn, eid, hamza, hamza, 1000, "cash")
    svc.verify_payment(conn, pid, "verified")
    conn.commit()
    # Each member's share is fully paid, but the payer differs.
    for mid in mids:
        assert svc.share_paid_status(conn, eid, mid) == 1000
    # Sajawal paid 3000 in total as payer.
    paid_by_sajawal = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expense_payments"
        " WHERE expense_id=? AND payer_id=? AND status='verified'",
        (eid, sajawal),
    ).fetchone()["t"]
    assert paid_by_sajawal == 3000


def test_multiple_contributors_to_one_share(conn):
    mids = _members(conn, 2)
    eid = svc.add_expense(conn, "Bill", 1000, [mids[0]], "Utilities")
    conn.commit()
    # Two members contribute 600 + 400 towards member 1's 1000 share.
    p1 = svc.record_payment(conn, eid, mids[0], mids[0], 600, "cash")
    p2 = svc.record_payment(conn, eid, mids[0], mids[1], 400, "cash")
    svc.verify_payment(conn, p1, "verified")
    svc.verify_payment(conn, p2, "verified")
    conn.commit()
    assert svc.share_paid_status(conn, eid, mids[0]) == 1000
    # Overpaying is rejected.
    with pytest.raises(ValueError):
        svc.record_payment(conn, eid, mids[0], mids[0], 100, "cash")


def test_duplicate_payment_reference_rejected(conn):
    mids = _members(conn, 2)
    eid = svc.add_expense(conn, "Bill", 2000, mids, "Utilities")
    conn.commit()
    svc.record_payment(conn, eid, mids[0], mids[0], 500, "jazzcash",
                       reference="JC-123")
    conn.commit()
    with pytest.raises(ValueError):
        svc.record_payment(conn, eid, mids[1], mids[1], 500, "jazzcash",
                           reference="JC-123")


def test_payment_verification_workflow(conn):
    mids = _members(conn, 2)
    eid = svc.add_expense(conn, "Bill", 2000, mids, "Utilities")
    conn.commit()
    pid = svc.record_payment(conn, eid, mids[0], mids[0], 1000, "easypaisa",
                             reference="EP-1")
    # A reference alone does not verify money.
    row = conn.execute(
        "SELECT status FROM expense_payments WHERE id=?", (pid,)
    ).fetchone()
    assert row["status"] == "pending"
    svc.submit_payment_request(conn, pid)
    svc.verify_payment(conn, pid, "verified", verified_by="admin")
    conn.commit()
    row = conn.execute(
        "SELECT status FROM expense_payments WHERE id=?", (pid,)
    ).fetchone()
    assert row["status"] == "verified"
    # Cannot verify twice.
    with pytest.raises(ValueError):
        svc.verify_payment(conn, pid, "verified")


def test_wallet_deposit_withdraw_transfer(conn):
    mids = _members(conn, 2)
    a, b = mids
    assert svc.wallet_deposit(conn, "member", a, 5000, "deposit") == 5000
    assert svc.wallet_withdraw(conn, "member", a, 2000, "withdraw") == 3000
    conn.commit()
    with pytest.raises(ValueError):
        svc.wallet_withdraw(conn, "member", a, 9999, "too much")
    # Transfer A -> B (atomic, shared reference).
    ref = svc.wallet_transfer(conn, "member", a, "member", b, 1000, "transfer")
    conn.commit()
    assert svc.wallet_balance(conn, "member", a) == 2000
    assert svc.wallet_balance(conn, "member", b) == 1000
    # Same reference cannot be reused (duplicate prevention).
    with pytest.raises(ValueError):
        svc.wallet_transfer(conn, "member", a, "member", b, 100,
                            reference=ref)
    # Transfer to the common hostel wallet.
    svc.wallet_transfer(conn, "member", a, "hostel", "hostel", 500, "contribution")
    conn.commit()
    assert svc.wallet_balance(conn, "hostel", "hostel") == 500


def test_dashboard_totals_and_dues(conn):
    mids = _members(conn, 2)
    eid = svc.add_expense(conn, "Groceries", 2000, mids, "Groceries")
    conn.commit()
    pid = svc.record_payment(conn, eid, mids[0], mids[0], 1000, "cash")
    svc.verify_payment(conn, pid, "verified")
    conn.commit()
    tot = svc.dashboard_totals(conn)
    assert tot["total_members"] == 2
    assert tot["total_expenses"] == 2000
    assert tot["collected"] == 1000
    assert tot["pending"] == 1000
    dues = svc.outstanding_dues(conn)
    assert len(dues) == 1 and dues[0]["name"] == "Member2"
    assert dues[0]["due"] == 1000


def test_seed_demo_and_persistence(conn):
    out = svc.seed_demo(conn)
    conn.commit()
    assert len(out["members"]) == 10
    assert len(out["expenses"]) == 3
    tot = svc.dashboard_totals(conn)
    assert tot["total_members"] == 10
    assert tot["total_expenses"] == 3000 + 4500 + 8500


def test_ai_assistant_answers_from_real_data(conn):
    mids = _members(conn, 2)
    eid = svc.add_expense(conn, "Groceries", 2000, mids, "Groceries")
    conn.commit()
    ans = ai_assistant.answer(conn, "What are this month's total expenses?")
    assert "2,000" in ans
    ans = ai_assistant.answer(conn, "What is the current hostel wallet balance?")
    assert "Rs. 0" in ans
    ans = ai_assistant.answer(conn, "Which members have pending dues?")
    assert "Member1" in ans and "Member2" in ans
    ans = ai_assistant.answer(conn, "Which expense category costs the most?")
    assert "Groceries" in ans


def test_reports_csv(conn):
    svc.seed_demo(conn)
    conn.commit()
    csv_text = reports.monthly_report_csv(conn, db.today_iso()[:7])
    assert "Sajawal" in csv_text
    assert "Monthly Report" in csv_text
    dues_csv = reports.outstanding_dues_csv(conn)
    assert "Member" in dues_csv


def test_backup_and_restore(tmp_path):
    path = str(tmp_path / "orig.db")
    db.init_db(path)
    c = db.connect(path)
    svc.add_member(c, "Backup Test", "03000000001")
    c.commit()
    c.close()
    bak = db.backup_db(path)
    assert os.path.exists(bak)
    # Delete the original and restore.
    os.remove(path)
    db.restore_db(bak, path)
    c = db.connect(path)
    rows = svc.list_members(c)
    assert len(rows) == 1 and rows[0]["name"] == "Backup Test"
    c.close()

"""Report generation for Sajawal HostelFlow (CSV + PDF, real data only)."""
import csv
import io
import os

from . import services as svc


def _fmt(n):
    return "Rs. {:,}".format(int(n))


def monthly_report_csv(conn, month):
    """Monthly report as CSV text (member-wise share / paid / pending)."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Sajawal HostelFlow — Monthly Report", month])
    w.writerow(["Member", "Share (PKR)", "Paid (PKR)", "Pending (PKR)", "Wallet (PKR)"])
    for m in svc.list_members(conn):
        t = svc.member_totals(conn, m["id"])
        w.writerow([m["name"], t["share"], t["paid"], t["pending"], t["wallet"]])
    tot = svc.dashboard_totals(conn, month)
    w.writerow([])
    w.writerow(["Month expenses (PKR)", tot["month_expenses"]])
    w.writerow(["Total expenses (PKR)", tot["total_expenses"]])
    w.writerow(["Collected verified (PKR)", tot["collected"]])
    w.writerow(["Pending dues (PKR)", tot["pending"]])
    w.writerow(["Hostel wallet (PKR)", tot["hostel_wallet"]])
    return out.getvalue()


def outstanding_dues_csv(conn):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Member", "Phone", "Share (PKR)", "Paid (PKR)", "Due (PKR)"])
    for d in svc.outstanding_dues(conn):
        w.writerow([d["name"], d["phone"], d["share"], d["paid"], d["due"]])
    return out.getvalue()


def wallet_report_csv(conn, owner_type, owner_id):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Kind", "Direction", "Amount (PKR)", "Description", "Reference"])
    for t in svc.wallet_transactions(conn, owner_type, owner_id, limit=1000):
        w.writerow([t["created_at"], t["kind"], t["direction"], t["amount"],
                    t["description"], t["reference"]])
    return out.getvalue()


def monthly_report_pdf(conn, month, dest_path):
    """Monthly report as a simple PDF (reportlab if installed, else plain text)."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas
    except ImportError:
        # Fallback: write the CSV content with a .pdf extension is wrong;
        # instead write a plain-text file and raise a clear error.
        raise RuntimeError(
            "reportlab is not installed; install it for PDF export "
            "(pip install reportlab) or use CSV export."
        )
    tot = svc.dashboard_totals(conn, month)
    c = canvas.Canvas(dest_path, pagesize=A4)
    width, height = A4
    y = height - 20 * mm
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * mm, y, "Sajawal HostelFlow — Monthly Report")
    y -= 8 * mm
    c.setFont("Helvetica", 11)
    c.drawString(20 * mm, y, "Month: %s" % month)
    y -= 10 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(20 * mm, y, "Member")
    c.drawString(70 * mm, y, "Share")
    c.drawString(105 * mm, y, "Paid")
    c.drawString(140 * mm, y, "Pending")
    y -= 6 * mm
    c.setFont("Helvetica", 11)
    for m in svc.list_members(conn):
        t = svc.member_totals(conn, m["id"])
        c.drawString(20 * mm, y, m["name"][:28])
        c.drawString(70 * mm, y, _fmt(t["share"]))
        c.drawString(105 * mm, y, _fmt(t["paid"]))
        c.drawString(140 * mm, y, _fmt(t["pending"]))
        y -= 6 * mm
        if y < 25 * mm:
            c.showPage()
            y = height - 20 * mm
    y -= 4 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(20 * mm, y, "Month expenses: %s" % _fmt(tot["month_expenses"]))
    y -= 6 * mm
    c.drawString(20 * mm, y, "Collected (verified): %s" % _fmt(tot["collected"]))
    y -= 6 * mm
    c.drawString(20 * mm, y, "Pending dues: %s" % _fmt(tot["pending"]))
    y -= 6 * mm
    c.drawString(20 * mm, y, "Hostel wallet: %s" % _fmt(tot["hostel_wallet"]))
    c.save()
    return dest_path

"""Flet frontend for Sajawal HostelFlow.

Run:  .venv/bin/python -m hostelflow.app
      (desktop window; use `flet run` for web/mobile)
All buttons perform real actions against the SQLite database.
No dummy buttons or unfinished pages.
"""
import os
import sys

import flet as ft

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hostelflow import ai_assistant, config, database as db, reports
from hostelflow import services as svc


def fmt(n):
    return "Rs. {:,}".format(int(n or 0))


class App:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = config.APP_NAME
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.window_width = 1200
        self.page.window_height = 800
        db.init_db()
        self.conn = db.connect()
        self.view = "dashboard"
        self.member_query = ""
        self.expense_month = ""
        self.pay_filter = "all"
        self._build_shell()

    # ------------------------------------------------------------ shell
    def _build_shell(self):
        self.content = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO)
        rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=100,
            min_extended_width=200,
            destinations=[
                ft.NavigationRailDestination(icon=ft.Icons.DASHBOARD, label="Dashboard"),
                ft.NavigationRailDestination(icon=ft.Icons.PEOPLE, label="Members"),
                ft.NavigationRailDestination(icon=ft.Icons.RECEIPT_LONG, label="Expenses"),
                ft.NavigationRailDestination(icon=ft.Icons.ACCOUNT_BALANCE_WALLET, label="Wallets"),
                ft.NavigationRailDestination(icon=ft.Icons.PAYMENTS, label="Payments"),
                ft.NavigationRailDestination(icon=ft.Icons.SMART_TOY, label="AI Assistant"),
                ft.NavigationRailDestination(icon=ft.Icons.ASSESSMENT, label="Reports"),
                ft.NavigationRailDestination(icon=ft.Icons.SETTINGS, label="Settings"),
            ],
            on_change=self._nav_change,
        )
        self.page.add(
            ft.Row(
                [rail, ft.VerticalDivider(width=1), self.content],
                expand=True,
            )
        )
        self._show()

    def _nav_change(self, e):
        names = ["dashboard", "members", "expenses", "wallets",
                 "payments", "ai", "reports", "settings"]
        self.view = names[e.control.selected_index]
        self._show()

    def _show(self):
        self.content.controls.clear()
        {
            "dashboard": self._v_dashboard,
            "members": self._v_members,
            "expenses": self._v_expenses,
            "wallets": self._v_wallets,
            "payments": self._v_payments,
            "ai": self._v_ai,
            "reports": self._v_reports,
            "settings": self._v_settings,
        }[self.view]()
        self.page.update()

    def _snack(self, msg):
        self.page.snack_bar = ft.SnackBar(ft.Text(msg))
        self.page.snack_bar.open = True
        self.page.update()

    def _confirm(self, title, msg, on_yes):
        def close(_e):
            self.page.close(dlg)

        def yes(_e):
            self.page.close(dlg)
            on_yes()

        dlg = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Text(msg),
            actions=[
                ft.TextButton("Cancel", on_click=close),
                ft.ElevatedButton("Yes", on_click=yes),
            ],
        )
        self.page.open(dlg)

    # --------------------------------------------------------- dashboard
    def _stat(self, label, value, color=None):
        return ft.Card(
            content=ft.Container(
                content=ft.Column(
                    [ft.Text(label, size=12, color=ft.Colors.GREY_700),
                     ft.Text(value, size=20, weight=ft.FontWeight.BOLD,
                             color=color)],
                    spacing=2,
                ),
                padding=12,
                width=180,
            )
        )

    def _v_dashboard(self):
        tot = svc.dashboard_totals(self.conn, self.expense_month or None)
        cards = ft.Row(
            [
                self._stat("Total Members", str(tot["total_members"])),
                self._stat("Active", str(tot["active_members"]), ft.Colors.GREEN),
                self._stat("Inactive", str(tot["inactive_members"]), ft.Colors.GREY),
                self._stat("Total Expenses", fmt(tot["total_expenses"])),
                self._stat("This Month", fmt(tot["month_expenses"])),
                self._stat("Collected", fmt(tot["collected"]), ft.Colors.GREEN),
                self._stat("Pending", fmt(tot["pending"]), ft.Colors.RED),
                self._stat("Hostel Wallet", fmt(tot["hostel_wallet"]), ft.Colors.BLUE),
            ],
            wrap=True,
        )
        dues = svc.outstanding_dues(self.conn)
        notif = ft.Column(
            [ft.Text("Notifications — pending dues", weight=ft.FontWeight.BOLD)]
            + [
                ft.Text("%s owes %s" % (d["name"], fmt(d["due"])))
                for d in dues[:5]
            ] or [ft.Text("No pending dues. All clear.")]
        )
        recent = ft.Column(
            [ft.Text("Recent expenses", weight=ft.FontWeight.BOLD)]
            + [
                ft.Text("%s — %s (%s)" % (e["date"], e["title"], fmt(e["amount"])))
                for e in tot["recent_expenses"]
            ] or [ft.Text("No expenses yet.")]
        )
        self.content.controls += [
            ft.Text("Dashboard", size=24, weight=ft.FontWeight.BOLD),
            cards,
            ft.Row([notif, recent], spacing=40),
        ]

    # ----------------------------------------------------------- members
    def _v_members(self):
        q = ft.TextField(label="Search name or phone", value=self.member_query,
                         width=300)
        table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text("Name")),
                     ft.DataColumn(ft.Text("Phone")),
                     ft.DataColumn(ft.Text("Status")),
                     ft.DataColumn(ft.Text("Share")),
                     ft.DataColumn(ft.Text("Paid")),
                     ft.DataColumn(ft.Text("Pending")),
                     ft.DataColumn(ft.Text("Wallet")),
                     ft.DataColumn(ft.Text("Actions"))],
            rows=[],
        )

        def refresh():
            rows = []
            for m in svc.list_members(self.conn, query=self.member_query):
                t = svc.member_totals(self.conn, m["id"])
                rows.append(
                    ft.DataRow(cells=[
                        ft.DataCell(ft.Text(m["name"])),
                        ft.DataCell(ft.Text(m["phone"])),
                        ft.DataCell(ft.Text("Active" if m["active"] else "Inactive")),
                        ft.DataCell(ft.Text(fmt(t["share"]))),
                        ft.DataCell(ft.Text(fmt(t["paid"]))),
                        ft.DataCell(ft.Text(fmt(t["pending"]))),
                        ft.DataCell(ft.Text(fmt(t["wallet"]))),
                        ft.DataCell(ft.Row([
                            ft.IconButton(ft.Icons.EDIT,
                                        on_click=lambda e, mid=m["id"]: self._member_form(mid)),
                            ft.IconButton(
                                ft.Icons.POWER_SETTINGS_NEW,
                                on_click=lambda e, mid=m["id"], a=m["active"]: self._toggle_member(mid, a)),
                            ft.IconButton(ft.Icons.DELETE,
                                        on_click=lambda e, mid=m["id"]: self._delete_member(mid)),
                        ])),
                    ])
                )
            table.rows = rows
            self.page.update()

        def do_search(_e):
            self.member_query = q.value or ""
            refresh()

        def add(_e):
            self._member_form(None)

        self._members_refresh = refresh
        self.content.controls += [
            ft.Text("Members", size=24, weight=ft.FontWeight.BOLD),
            ft.Row([q, ft.ElevatedButton("Search", on_click=do_search),
                    ft.ElevatedButton("Add Member", on_click=add)]),
            table,
        ]
        refresh()

    def _member_form(self, member_id):
        m = svc.get_member(self.conn, member_id) if member_id else None
        name = ft.TextField(label="Name", value=m["name"] if m else "")
        phone = ft.TextField(label="Phone", value=m["phone"] if m else "")
        notes = ft.TextField(label="Notes", value=m["notes"] if m else "")

        def save(_e):
            try:
                if member_id:
                    svc.edit_member(self.conn, member_id, name=name.value,
                                    phone=phone.value, notes=notes.value)
                else:
                    svc.add_member(self.conn, name.value, phone.value, notes.value)
                self.conn.commit()
                self.page.close(dlg)
                self._snack("Member saved.")
                self._show()
            except ValueError as ex:
                self._snack(str(ex))

        dlg = ft.AlertDialog(
            title=ft.Text("Edit Member" if member_id else "Add Member"),
            content=ft.Column([name, phone, notes], tight=True),
            actions=[ft.TextButton("Cancel", on_click=lambda e: self.page.close(dlg)),
                     ft.ElevatedButton("Save", on_click=save)],
        )
        self.page.open(dlg)

    def _toggle_member(self, member_id, active):
        svc.set_member_active(self.conn, member_id, not active)
        self.conn.commit()
        self._snack("Member deactivated." if active else "Member activated.")
        self._show()

    def _delete_member(self, member_id):
        def do():
            try:
                svc.delete_member(self.conn, member_id)
                self.conn.commit()
                self._snack("Member deleted.")
                self._show()
            except ValueError as ex:
                self._snack(str(ex))

        self._confirm("Delete member?",
                      "Members with financial history cannot be deleted. "
                      "Deactivate instead if they have expenses or payments.",
                      do)

    # ---------------------------------------------------------- expenses
    def _v_expenses(self):
        table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text("Date")),
                     ft.DataColumn(ft.Text("Title")),
                     ft.DataColumn(ft.Text("Category")),
                     ft.DataColumn(ft.Text("Amount")),
                     ft.DataColumn(ft.Text("Shares")),
                     ft.DataColumn(ft.Text("Actions"))],
            rows=[],
        )

        def refresh():
            rows = []
            for e in svc.list_expenses(self.conn, month=self.expense_month or None):
                n = len(svc.expense_shares(self.conn, e["id"]))
                rows.append(ft.DataRow(cells=[
                    ft.DataCell(ft.Text(e["date"])),
                    ft.DataCell(ft.Text(e["title"])),
                    ft.DataCell(ft.Text(e["category"] or "")),
                    ft.DataCell(ft.Text(fmt(e["amount"]))),
                    ft.DataCell(ft.Text("%d members" % n)),
                    ft.DataCell(ft.Row([
                        ft.IconButton(ft.Icons.VISIBILITY,
                                      on_click=lambda ev, eid=e["id"]: self._expense_detail(eid)),
                        ft.IconButton(ft.Icons.EDIT,
                                      on_click=lambda ev, eid=e["id"]: self._expense_form(eid)),
                        ft.IconButton(ft.Icons.DELETE,
                                      on_click=lambda ev, eid=e["id"]: self._delete_expense(eid)),
                    ])),
                ]))
            table.rows = rows
            self.page.update()

        self._expenses_refresh = refresh
        self.content.controls += [
            ft.Text("Expenses", size=24, weight=ft.FontWeight.BOLD),
            ft.Row([ft.ElevatedButton("Add Expense",
                                      on_click=lambda e: self._expense_form(None))]),
            table,
        ]
        refresh()

    def _expense_form(self, expense_id):
        e = svc.get_expense(self.conn, expense_id) if expense_id else None
        members = svc.list_members(self.conn, active_only=True)
        title = ft.TextField(label="Title", value=e["title"] if e else "")
        amount = ft.TextField(label="Amount (PKR)",
                              value=str(e["amount"]) if e else "",
                              keyboard_type=ft.KeyboardType.NUMBER)
        cats = [c["name"] for c in self.conn.execute(
            "SELECT name FROM expense_categories ORDER BY name").fetchall()]
        category = ft.Dropdown(label="Category", options=[ft.dropdown.Option(c) for c in cats],
                               value=e["category"] if e else "Other")
        desc = ft.TextField(label="Description", value=e["description"] if e else "")
        date = ft.TextField(label="Date (YYYY-MM-DD)",
                            value=e["date"] if e else db.today_iso())
        checks = []
        for m in members:
            cb = ft.Checkbox(label=m["name"], value=True)
            cb.data = m["id"]
            checks.append(cb)

        def save(_ev):
            try:
                mids = [c.data for c in checks if c.value]
                if expense_id:
                    svc.edit_expense(self.conn, expense_id, title=title.value,
                                     amount=int(amount.value or 0),
                                     category=category.value,
                                     description=desc.value, date=date.value)
                else:
                    svc.add_expense(self.conn, title.value, int(amount.value or 0),
                                    mids, category.value, desc.value, date.value)
                self.conn.commit()
                self.page.close(dlg)
                self._snack("Expense saved.")
                self._show()
            except (ValueError, TypeError) as ex:
                self._snack(str(ex))

        dlg = ft.AlertDialog(
            title=ft.Text("Edit Expense" if expense_id else "Add Expense"),
            content=ft.Column(
                [title, amount, category, desc, date,
                 ft.Text("Split equally among checked members:"),
                 ft.Column(checks, scroll=ft.ScrollMode.AUTO, height=180)],
                tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancel", on_click=lambda ev: self.page.close(dlg)),
                     ft.ElevatedButton("Save", on_click=save)],
        )
        self.page.open(dlg)

    def _delete_expense(self, expense_id):
        def do():
            svc.delete_expense(self.conn, expense_id)
            self.conn.commit()
            self._snack("Expense deleted.")
            self._show()

        self._confirm("Delete expense?",
                      "This removes the expense, its shares and its payment records.",
                      do)

    def _expense_detail(self, expense_id):
        e = svc.get_expense(self.conn, expense_id)
        lines = [ft.Text("%s — %s (%s)" % (e["date"], e["title"], fmt(e["amount"])),
                         weight=ft.FontWeight.BOLD)]
        for s in svc.expense_shares(self.conn, expense_id):
            paid = svc.share_paid_status(self.conn, expense_id, s["member_id"])
            lines.append(ft.Text("%s: share %s, paid %s, remaining %s"
                                 % (s["member_name"], fmt(s["amount_assigned"]),
                                    fmt(paid), fmt(s["amount_assigned"] - paid))))
        # Record a payment (flexible payer: payer may differ from member).
        members = svc.list_members(self.conn)
        member_dd = ft.Dropdown(
            label="Member responsible",
            options=[ft.dropdown.Option(m["id"], m["name"]) for m in members])
        payer_dd = ft.Dropdown(
            label="Actually paid by",
            options=[ft.dropdown.Option(m["id"], m["name"]) for m in members])
        pay_amt = ft.TextField(label="Amount (PKR)", keyboard_type=ft.KeyboardType.NUMBER)
        method_dd = ft.Dropdown(label="Method",
                                options=[ft.dropdown.Option(x) for x in svc.METHODS],
                                value="cash")
        ref = ft.TextField(label="Reference (optional)")

        def record(_ev):
            try:
                pid = svc.record_payment(
                    self.conn, expense_id, member_dd.value, payer_dd.value,
                    int(pay_amt.value or 0), method_dd.value, ref.value)
                self.conn.commit()
                self._snack("Payment recorded (pending verification).")
                self.page.close(dlg)
                self._show()
            except (ValueError, TypeError) as ex:
                self._snack(str(ex))

        dlg = ft.AlertDialog(
            title=ft.Text("Expense Details"),
            content=ft.Column(lines + [ft.Divider(),
                                       ft.Text("Record a payment",
                                               weight=ft.FontWeight.BOLD),
                                       member_dd, payer_dd, pay_amt,
                                       method_dd, ref],
                              tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Close", on_click=lambda ev: self.page.close(dlg)),
                     ft.ElevatedButton("Record Payment", on_click=record)],
        )
        self.page.open(dlg)

    # ------------------------------------------------------------ wallets
    def _v_wallets(self):
        hostel = svc.get_wallet(self.conn, "hostel", "hostel")
        rows = []
        for m in svc.list_members(self.conn):
            t = svc.member_totals(self.conn, m["id"])
            rows.append(ft.DataRow(cells=[
                ft.DataCell(ft.Text(m["name"])),
                ft.DataCell(ft.Text(fmt(t["wallet"]))),
                ft.DataCell(ft.Row([
                    ft.ElevatedButton("Deposit",
                                      on_click=lambda ev, mid=m["id"]: self._wallet_op(mid, "deposit")),
                    ft.ElevatedButton("Withdraw",
                                      on_click=lambda ev, mid=m["id"]: self._wallet_op(mid, "withdraw")),
                    ft.ElevatedButton("Transfer",
                                      on_click=lambda ev, mid=m["id"]: self._wallet_transfer(mid)),
                    ft.ElevatedButton("History",
                                      on_click=lambda ev, mid=m["id"]: self._wallet_history(mid)),
                ])),
            ]))
        table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text("Member")),
                     ft.DataColumn(ft.Text("Personal Wallet")),
                     ft.DataColumn(ft.Text("Actions"))],
            rows=rows)
        self.content.controls += [
            ft.Text("Wallets", size=24, weight=ft.FontWeight.BOLD),
            ft.Card(content=ft.Container(
                content=ft.Column([
                    ft.Text("Common Hostel Wallet", weight=ft.FontWeight.BOLD),
                    ft.Text(fmt(hostel["balance"]), size=22),
                    ft.Row([
                        ft.ElevatedButton("Deposit",
                                          on_click=lambda e: self._wallet_op("hostel", "deposit")),
                        ft.ElevatedButton("Withdraw",
                                          on_click=lambda e: self._wallet_op("hostel", "withdraw")),
                        ft.ElevatedButton("History",
                                          on_click=lambda e: self._wallet_history("hostel")),
                    ]),
                ]),
                padding=12)),
            ft.Text("Personal wallets", weight=ft.FontWeight.BOLD),
            table,
        ]

    def _wallet_op(self, owner_id, kind):
        otype = "hostel" if owner_id == "hostel" else "member"
        amt = ft.TextField(label="Amount (PKR)", keyboard_type=ft.KeyboardType.NUMBER)
        desc = ft.TextField(label="Description")

        def go(_ev):
            try:
                if kind == "deposit":
                    svc.wallet_deposit(self.conn, otype, owner_id,
                                       int(amt.value or 0), desc.value)
                else:
                    svc.wallet_withdraw(self.conn, otype, owner_id,
                                        int(amt.value or 0), desc.value)
                self.conn.commit()
                self.page.close(dlg)
                self._snack("Wallet updated.")
                self._show()
            except (ValueError, TypeError) as ex:
                self._snack(str(ex))

        dlg = ft.AlertDialog(
            title=ft.Text("%s — %s" % (kind.title(), owner_id)),
            content=ft.Column([amt, desc], tight=True),
            actions=[ft.TextButton("Cancel", on_click=lambda ev: self.page.close(dlg)),
                     ft.ElevatedButton("Save", on_click=go)],
        )
        self.page.open(dlg)

    def _wallet_transfer(self, from_member_id):
        members = svc.list_members(self.conn)
        to_dd = ft.Dropdown(
            label="Transfer to",
            options=[ft.dropdown.Option("hostel", "Common Hostel Wallet")]
            + [ft.dropdown.Option(m["id"], m["name"]) for m in members
               if m["id"] != from_member_id])
        amt = ft.TextField(label="Amount (PKR)", keyboard_type=ft.KeyboardType.NUMBER)
        desc = ft.TextField(label="Description")

        def go(_ev):
            try:
                to = to_dd.value
                if to == "hostel":
                    svc.wallet_transfer(self.conn, "member", from_member_id,
                                        "hostel", "hostel",
                                        int(amt.value or 0), desc.value)
                else:
                    svc.wallet_transfer(self.conn, "member", from_member_id,
                                        "member", to,
                                        int(amt.value or 0), desc.value)
                self.conn.commit()
                self.page.close(dlg)
                self._snack("Transfer complete.")
                self._show()
            except (ValueError, TypeError) as ex:
                self._snack(str(ex))

        dlg = ft.AlertDialog(
            title=ft.Text("Transfer from personal wallet"),
            content=ft.Column([to_dd, amt, desc], tight=True),
            actions=[ft.TextButton("Cancel", on_click=lambda ev: self.page.close(dlg)),
                     ft.ElevatedButton("Transfer", on_click=go)],
        )
        self.page.open(dlg)

    def _wallet_history(self, owner_id):
        otype = "hostel" if owner_id == "hostel" else "member"
        txs = svc.wallet_transactions(self.conn, otype, owner_id)
        lines = [ft.Text("Transaction history", weight=ft.FontWeight.BOLD)]
        for t in txs:
            lines.append(ft.Text("%s  %s %s %s — %s (ref %s)"
                                 % (t["created_at"][:16], t["direction"],
                                    fmt(t["amount"]), t["kind"],
                                    t["description"] or "", t["reference"] or "-")))
        if not txs:
            lines.append(ft.Text("No transactions yet."))
        dlg = ft.AlertDialog(
            title=ft.Text("Wallet History"),
            content=ft.Column(lines, tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Close", on_click=lambda ev: self.page.close(dlg))],
        )
        self.page.open(dlg)

    # ----------------------------------------------------------- payments
    def _v_payments(self):
        rows = []
        for p in self.conn.execute(
                "SELECT p.*, m.name AS member_name, pp.name AS payer_name"
                " FROM expense_payments p"
                " JOIN members m ON m.id=p.member_id"
                " JOIN members pp ON pp.id=p.payer_id"
                " ORDER BY p.created_at DESC LIMIT 100").fetchall():
            rows.append(ft.DataRow(cells=[
                ft.DataCell(ft.Text(p["payment_date"])),
                ft.DataCell(ft.Text(p["member_name"])),
                ft.DataCell(ft.Text(p["payer_name"])),
                ft.DataCell(ft.Text(fmt(p["amount"]))),
                ft.DataCell(ft.Text(p["method"])),
                ft.DataCell(ft.Text(p["reference"] or "-")),
                ft.DataCell(ft.Text(p["status"])),
                ft.DataCell(ft.Row([
                    ft.ElevatedButton("Verify",
                                      on_click=lambda ev, pid=p["id"]: self._verify(pid, "verified")),
                    ft.ElevatedButton("Reject",
                                      on_click=lambda ev, pid=p["id"]: self._verify(pid, "rejected")),
                ]) if p["status"] in ("pending", "submitted") else ft.Text("—")),
            ]))
        table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text("Date")),
                     ft.DataColumn(ft.Text("Member")),
                     ft.DataColumn(ft.Text("Paid By")),
                     ft.DataColumn(ft.Text("Amount")),
                     ft.DataColumn(ft.Text("Method")),
                     ft.DataColumn(ft.Text("Reference")),
                     ft.DataColumn(ft.Text("Status")),
                     ft.DataColumn(ft.Text("Verify"))],
            rows=rows)
        self.content.controls += [
            ft.Text("Payments", size=24, weight=ft.FontWeight.BOLD),
            ft.Text("A reference number never means money was received. "
                    "Verify each payment manually after checking the actual receipt."),
            table,
        ]

    def _verify(self, payment_id, decision):
        try:
            svc.verify_payment(self.conn, payment_id, decision)
            self.conn.commit()
            self._snack("Payment %s." % decision)
            self._show()
        except ValueError as ex:
            self._snack(str(ex))

    # --------------------------------------------------------- AI assistant
    def _v_ai(self):
        log = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True)
        q = ft.TextField(label="Ask about expenses, wallets, dues, members...",
                         expand=True)

        def ask(_ev):
            if not (q.value or "").strip():
                return
            log.controls.append(ft.Text("You: " + q.value, weight=ft.FontWeight.BOLD))
            ans = ai_assistant.answer(self.conn, q.value)
            log.controls.append(ft.Text("Assistant: " + ans))
            q.value = ""
            self.page.update()

        self.content.controls += [
            ft.Text("AI Assistant (read-only)", size=24, weight=ft.FontWeight.BOLD),
            ft.Text("Answers only from real database records. It cannot move money, "
                    "approve payments, or change records."),
            log,
            ft.Row([q, ft.ElevatedButton("Ask", on_click=ask)]),
        ]

    # ------------------------------------------------------------ reports
    def _v_reports(self):
        month = ft.TextField(label="Month (YYYY-MM)",
                             value=db.today_iso()[:7], width=200)
        out = ft.Text("")

        def export_csv(_ev):
            try:
                text = reports.monthly_report_csv(self.conn, month.value)
                path = os.path.join(config.BASE_DIR,
                                    "monthly_report_%s.csv" % month.value)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                out.value = "CSV saved: " + path
            except Exception as ex:
                out.value = "Error: " + str(ex)
            self.page.update()

        def export_pdf(_ev):
            try:
                path = os.path.join(config.BASE_DIR,
                                    "monthly_report_%s.pdf" % month.value)
                reports.monthly_report_pdf(self.conn, month.value, path)
                out.value = "PDF saved: " + path
            except Exception as ex:
                out.value = "Error: " + str(ex)
            self.page.update()

        def export_dues(_ev):
            try:
                text = reports.outstanding_dues_csv(self.conn)
                path = os.path.join(config.BASE_DIR, "outstanding_dues.csv")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                out.value = "CSV saved: " + path
            except Exception as ex:
                out.value = "Error: " + str(ex)
            self.page.update()

        dues = svc.outstanding_dues(self.conn)
        table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text("Member")),
                     ft.DataColumn(ft.Text("Share")),
                     ft.DataColumn(ft.Text("Paid")),
                     ft.DataColumn(ft.Text("Due"))],
            rows=[ft.DataRow(cells=[
                ft.DataCell(ft.Text(d["name"])),
                ft.DataCell(ft.Text(fmt(d["share"]))),
                ft.DataCell(ft.Text(fmt(d["paid"]))),
                ft.DataCell(ft.Text(fmt(d["due"]))),
            ]) for d in dues])
        self.content.controls += [
            ft.Text("Reports", size=24, weight=ft.FontWeight.BOLD),
            ft.Text("Outstanding dues", weight=ft.FontWeight.BOLD),
            table,
            ft.Row([month,
                    ft.ElevatedButton("Monthly CSV", on_click=export_csv),
                    ft.ElevatedButton("Monthly PDF", on_click=export_pdf),
                    ft.ElevatedButton("Dues CSV", on_click=export_dues)]),
            out,
        ]

    # ------------------------------------------------------------ settings
    def _v_settings(self):
        def backup(_ev):
            path = db.backup_db()
            self._snack("Backup saved: " + path)

        def demo(_ev):
            svc.seed_demo(self.conn)
            self.conn.commit()
            self._snack("Demo data loaded (10 members, 3 expenses).")
            self._show()

        def clear(_ev):
            def do():
                self.conn.execute("DELETE FROM expense_payments")
                self.conn.execute("DELETE FROM expense_shares")
                self.conn.execute("DELETE FROM expenses")
                self.conn.execute("DELETE FROM wallet_transactions")
                self.conn.execute("DELETE FROM wallets WHERE owner_type='member'")
                self.conn.execute("DELETE FROM members")
                self.conn.execute("DELETE FROM payment_requests")
                self.conn.execute("DELETE FROM payment_verifications")
                self.conn.execute("DELETE FROM audit_logs")
                self.conn.execute(
                    "INSERT OR IGNORE INTO wallets (id, owner_type, owner_id, balance, created_at)"
                    " VALUES ('wallet_hostel', 'hostel', 'hostel', 0, ?)",
                    (db.now_iso(),))
                self.conn.commit()
                self._snack("All data cleared.")
                self._show()

            self._confirm("Clear all data?",
                          "This deletes every member, expense, payment and wallet record. "
                          "Back up first if you need it.", do)

        self.content.controls += [
            ft.Text("Settings", size=24, weight=ft.FontWeight.BOLD),
            ft.Text("Developer: %s (%s)" % (config.DEVELOPER_NAME, config.DEVELOPER_EMAIL)),
            ft.Text("Database: %s" % config.DB_PATH),
            ft.Text("Currency: %s" % config.CURRENCY),
            ft.Row([ft.ElevatedButton("Back Up Database", on_click=backup),
                    ft.ElevatedButton("Load Demo Data", on_click=demo),
                    ft.ElevatedButton("Clear All Data", on_click=clear)]),
            ft.Text("AI assistant: read-only, answers from real records only. "
                    "No external API key is required. To use an external AI service, "
                    "set HOSTELFLOW_AI_API_KEY in a .env file (never hard-code it)."),
        ]


def main(page: ft.Page):
    App(page)


if __name__ == "__main__":
    ft.app(target=main)

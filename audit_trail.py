"""Audit trail screen: the read-only log of created, edited and deleted records."""

from datetime import date, datetime
from tkinter import filedialog, messagebox
import customtkinter as ctk
from database.connection import Error
from core.exporting import write_pdf, write_xlsx
from config.theme import ROW_FILL, ROW_HOVER, OUTLINE, ROW_TEXT


ALL_ACTIVITIES = "All Activities"

#: Every record type the screens write to the log. Document uploads and
#: deletions are logged against Expenses and Liquidations; funding-source
#: changes against Funding Sources.
RECORD_TYPES = [
    "All Records",
    "Budgets",
    "Allocations",
    "Expenses",
    "Budget Requests",
    "Liquidations",
    "Funding Sources",
    "Users",
    "Calendar",
    "Sessions",
]

ACTIVITIES = [
    ALL_ACTIVITIES,
    "Created",
    "Updated",
    "Deleted",
    "Uploaded",
    "Approved",
    "Rejected",
    "Released",
    "Disabled",
    "Activated",
    "Deactivated",
    "Login",
    "Logout",
]


class AuditTrailView:
    PAGE_LIMIT = 200

    def audit_conditions(self, table_filter, action_filter, keyword):
        """The WHERE clause shared by the on-screen log and its export."""

        conditions = []
        params = []

        if table_filter != "All Records":
            conditions.append("table_name=%s")
            params.append(table_filter)

        if action_filter != ALL_ACTIVITIES:
            conditions.append("action=%s")
            params.append(action_filter)

        if keyword:
            conditions.append(
                "(username ILIKE %s OR label ILIKE %s "
                "OR old_values ILIKE %s OR new_values ILIKE %s)"
            )
            match = self.like_contains(keyword)
            params.extend([match, match, match, match])

        where = "WHERE " + " AND ".join(conditions) if conditions else ""

        return where, params

    def show_audit_trail(
        self,
        table_filter="All Records",
        action_filter=ALL_ACTIVITIES,
        keyword="",
    ):

        self.clear_content()
        self.set_active("audit")

        self.page_header(
            "Audit Trail",
            "Who did what and when, with the old and new values",
        )

        if not self.require_admin():
            return

        # -------------------------------------------------
        # FILTERS
        # -------------------------------------------------

        filter_card = self.make_card(self.content)
        filter_card.pack(fill="x", padx=5, pady=(0, 10))

        bar = ctk.CTkFrame(filter_card, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=14)

        table_box = self.make_combo(bar, RECORD_TYPES, 160)
        table_box.set(table_filter)
        table_box.pack(side="left", padx=(0, 10))

        action_box = self.make_combo(bar, ACTIVITIES, 140)
        action_box.set(action_filter)
        action_box.pack(side="left", padx=(0, 10))

        search_entry = self.make_entry(bar, 220)
        search_entry.configure(placeholder_text="Search user or record...")

        if keyword:
            search_entry.insert(0, keyword)

        search_entry.pack(side="left", padx=(0, 10))

        def apply_filters():

            self.show_audit_trail(
                table_box.get(), action_box.get(), search_entry.get().strip()
            )

        search_entry.bind("<Return>", lambda event: apply_filters())

        self.make_button(bar, "Reset", self.show_audit_trail, OUTLINE, 90).pack(
            side="right"
        )

        self.make_button(bar, "Search", apply_filters, OUTLINE, 110).pack(
            side="right", padx=(0, 8)
        )

        self.make_button(
            bar,
            "Export Log",
            lambda: self.export_log(
                table_box.get(), action_box.get(), search_entry.get().strip()
            ),
            OUTLINE,
            110,
        ).pack(side="right", padx=(0, 8))

        # -------------------------------------------------
        # LOG TABLE
        # -------------------------------------------------

        where, params = self.audit_conditions(table_filter, action_filter, keyword)

        try:

            rows = self.query(
                f"""
                SELECT log_id, changed_at, username, role, action,
                       table_name, label, old_values, new_values
                FROM audit_logs
                {where}
                ORDER BY changed_at DESC, log_id DESC
                LIMIT {self.PAGE_LIMIT}
            """,
                tuple(params),
                fetch=True,
            )

            match_count = int(
                self.get_total(f"SELECT COUNT(*) FROM audit_logs {where}", tuple(params))
            )

        except Error as error:
            self.db_error(error)
            return

        card = self.make_card(self.content)
        card.pack(fill="x", padx=5, pady=(0, 10))

        subtitle = f"{match_count} change(s) recorded"

        if match_count > self.PAGE_LIMIT:
            subtitle += (
                f"  |  Showing the latest {self.PAGE_LIMIT}. "
                "Use the filters to narrow down."
            )

        self.card_heading(card, "Change Log", subtitle)

        entries = {row[0]: row for row in rows}

        table_rows = []

        for index, row in enumerate(rows):

            (
                log_id,
                when,
                username,
                role,
                action,
                table_name,
                label,
                old_values,
                new_values,
            ) = row

            table_rows.append(
                (
                    index + 1,
                    self.when_text(when),
                    self.shorten(username or "—", 16),
                    action,
                    table_name,
                    self.shorten(label or "—", 22),
                    self.change_summary(action, old_values, new_values),
                )
            )

        def log_actions(frame, index):

            row = entries[rows[index][0]]

            self.small_button(
                frame,
                "View",
                ROW_FILL,
                ROW_HOVER,
                ROW_TEXT,
                lambda r=row: self.view_log_entry(r),
                50,
            ).pack(side="left", padx=2)

        self.data_table(
            card,
            ["#", "Date & Time", "User", "Activity", "Record Type", "Record", "Changes", "View"],
            [1, 4, 2, 2, 3, 5, 6, 2],
            table_rows,
            row_actions=log_actions,
            empty_text="No changes recorded yet.",
            left_cols=(5, 6),
            bold_cols=(3,),
        )

    def export_log(self, table_filter, action_filter, keyword):
        """Save the filtered audit log as a PDF or an Excel workbook."""

        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export Log",
            defaultextension=".xlsx",
            initialfile=f"FundTrack_Audit_Log_{date.today().isoformat()}.xlsx",
            filetypes=[("Excel workbook", "*.xlsx"), ("PDF file", "*.pdf")],
        )

        if not path:
            return

        where, params = self.audit_conditions(table_filter, action_filter, keyword)

        try:
            rows = self.query(
                f"""
                SELECT changed_at, username, role, action, table_name, label,
                       old_values, new_values
                FROM audit_logs
                {where}
                ORDER BY changed_at DESC, log_id DESC
                LIMIT 5000
                """,
                tuple(params),
                fetch=True,
            )
        except Error as error:
            self.db_error(error)
            return

        exported = [
            (
                self.when_text(when),
                username or "—",
                role or "",
                action,
                table_name,
                label or "—",
                self.change_summary(action, old_values, new_values),
            )
            for (
                when,
                username,
                role,
                action,
                table_name,
                label,
                old_values,
                new_values,
            ) in rows
        ]

        columns = [
            "Date & Time",
            "User",
            "Role",
            "Activity",
            "Record Type",
            "Record",
            "Changes",
        ]
        subtitle = (
            f"{table_filter}  |  {action_filter}  |  "
            f"Generated {datetime.now().strftime('%b %d, %Y %I:%M %p')}"
        )

        try:
            if path.lower().endswith(".pdf"):
                write_pdf(
                    path,
                    "FundTrack | Audit Trail",
                    subtitle,
                    columns,
                    exported,
                    weights=[4, 2, 1, 2, 2, 3, 6],
                )
            else:
                write_xlsx(
                    path, "FundTrack | Audit Trail", subtitle, columns, exported
                )
        except OSError as error:
            messagebox.showerror("Export Failed", str(error))
            return

        messagebox.showinfo("Log Exported", f"The audit log was saved to:\n{path}")

    def when_text(self, when):

        if hasattr(when, "strftime"):
            return when.strftime("%b %d, %Y %I:%M %p")

        return str(when)

    def change_summary(self, action, old_values, new_values):

        # One short line for the table; View shows the full values.

        if action == "Deleted":
            return self.shorten(old_values or "—", 52)

        if action in ("Created", "Uploaded"):
            return self.shorten(new_values or "—", 52)

        if old_values and new_values:
            return self.shorten(f"{old_values}  →  {new_values}", 52)

        return self.shorten(new_values or old_values or "—", 52)

    def view_log_entry(self, row):

        (
            log_id,
            when,
            username,
            role,
            action,
            table_name,
            label,
            old_values,
            new_values,
        ) = row

        lines = [
            f"When:  {self.when_text(when)}",
            f"By:  {username or 'unknown'}" + (f" ({role})" if role else ""),
            f"Action:  {action}",
            f"Record:  {label or '—'}",
        ]

        if old_values:
            lines += ["", "Previous values", old_values]

        if new_values:
            lines += ["", "New values", new_values]

        messagebox.showinfo(f"{action} {table_name}", "\n".join(lines))

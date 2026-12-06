"""Liquidation screen: the documents that prove how a recorded expense was paid.

A liquidation supports an expense, so it is never counted as extra spending.
Admin and Staff submit; Admin reviews (Release or Reject), edits Pending
records and deletes Pending or Rejected ones.
"""

from datetime import date, timedelta

import customtkinter as ctk
from database.connection import Error
from config.theme import (
    MUTED,
    PRIMARY_HOVER,
    PRIMARY,
    FONT,
    ROW_FILL,
    ROW_HOVER,
    DARK,
    ROW_TEXT,
)
from core import attachments

# "Released" is this system's approved state and is kept for compatibility with
# existing records. "Overdue" is not stored: it is derived from the deadline so
# the record becomes overdue on its own, without a background job.
STATUS_CHOICES = ["All", "Pending", "Under Review", "Released", "Rejected", "Overdue"]

OPEN_STATUSES = ("Pending", "Under Review")


class LiquidationView:
    @staticmethod
    def _as_date(value):
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value))
        except (TypeError, ValueError):
            return None

    def _liquidation_display_status(self, status, due_date):
        """The status a person should see, including derived Overdue."""

        deadline = self._as_date(due_date)

        if status in OPEN_STATUSES and deadline and deadline < date.today():
            return "Overdue"

        return status

    def _liquidation_expense_options(self, include_expense_id=None):
        """Expenses that still need receipts, each with its open balance.

        A fully documented expense is left out (it cannot take another
        liquidation), except the one a record being edited already uses.
        """

        rows = self.query(
            """
            SELECT e.expense_id, e.allocation_id, e.expense_date, e.description,
                   e.amount,
                   e.amount - COALESCE((
                       SELECT SUM(l.amount) FROM liquidations l
                       WHERE l.expense_id=e.expense_id AND l.status<>'Rejected'
                   ), 0)
            FROM expenses e JOIN allocations a ON e.allocation_id=a.allocation_id
            ORDER BY e.expense_date DESC, e.expense_id DESC
            """, fetch=True
        )
        options = [
            f"{r[0]} - {r[2]} - {str(r[3])[:30]} - "
            f"{self.money(r[4])} ({self.money(r[5])} left)"
            for r in rows
            if float(r[5]) > 0 or r[0] == include_expense_id
        ]
        return options or ["No expenses available"]

    def _parse_liquidation_expense(self, option):
        if not option:
            return None
        try:
            return int(option.split(" - ", 1)[0])
        except (ValueError, IndexError):
            return None

    def _approved_request_options(self):
        """Approved budget requests a liquidation can be linked to."""

        try:
            rows = self.query(
                """
                SELECT br.budget_request_id,
                       COALESCE(e.event_name, br.category_name, 'Request')
                FROM budget_requests br
                LEFT JOIN events e ON br.event_id=e.event_id
                WHERE br.status='Approved'
                ORDER BY br.budget_request_id DESC
                """,
                fetch=True,
            )
        except Error as error:
            self.db_error(error)
            rows = []

        return ["No linked request"] + [f"{row[0]} - {row[1]}" for row in rows]

    @staticmethod
    def _parse_optional_request(option):
        """The request id in an option, or None when nothing is linked."""

        if not option or option == "No linked request":
            return None

        value = str(option).split(" - ", 1)[0]

        return int(value) if value.isdigit() else None

    def _mark_under_review(self, liquidation_id):
        """Move a submitted liquidation into review without approving it."""

        if not self.is_admin():
            self.show_info("Admin only", "Only Admin can review liquidations.")
            return

        row = self.query(
            "SELECT status FROM liquidations WHERE liquidation_id=%s",
            (liquidation_id,),
            True,
        )

        if not row or row[0][0] != "Pending":
            self.show_info(
                "Cannot review", "Only a Pending liquidation can be taken into review."
            )
            return

        updated = self.query(
            "UPDATE liquidations SET status='Under Review', updated_at=CURRENT_TIMESTAMP "
            "WHERE liquidation_id=%s AND status='Pending' RETURNING liquidation_id",
            (liquidation_id,),
            fetch=True,
            commit=True,
        )

        if not updated:
            self.show_info("Already reviewed", "This liquidation was already reviewed.")
            return

        self.audit(
            "Updated",
            "Liquidations",
            liquidation_id,
            f"Liquidation {liquidation_id} taken into review",
            {"Status": "Pending"},
            {"Status": "Under Review", "Reviewed By": self.current_username()},
        )

        self._refresh_liquidation_list()

    def _liquidation_history(self, liquidation_id):
        """Every review decision recorded for one liquidation."""

        try:
            rows = self.query(
                """
                SELECT h.action, h.old_status, h.new_status, h.remarks,
                       COALESCE(u.username, '—'), h.acted_at
                FROM liquidation_history h
                LEFT JOIN users u ON h.acted_by=u.user_id
                WHERE h.liquidation_id=%s
                ORDER BY h.acted_at, h.history_id
                """,
                (liquidation_id,),
                True,
            )
        except Error as error:
            self.db_error(error)
            return

        if not rows:
            self.show_info(
                "Review History",
                "No review has been recorded for this liquidation yet.",
            )
            return

        lines = []

        for action, old_status, new_status, remarks, who, when in rows:

            stamp = (
                when.strftime("%b %d, %Y %I:%M %p")
                if hasattr(when, "strftime")
                else str(when)
            )

            lines.append(f"{stamp}  |  {action}: {old_status or '—'} → {new_status or '—'}")
            lines.append(f"    By: {who}")

            if remarks:
                lines.append(f"    Remarks: {remarks}")

            lines.append("")

        self.show_info(f"Liquidation #{liquidation_id} History", "\n".join(lines))

    def _resubmit_liquidation(self, liquidation_id):
        """Send a corrected liquidation back in, keeping the rejected record."""

        row = self.query(
            """
            SELECT allocation_id, amount, method, recipient, reference_no,
                   or_number, receipt, description, expense_id, status,
                   submitted_by, due_date, budget_request_id, submission_count
            FROM liquidations WHERE liquidation_id=%s
            """,
            (liquidation_id,),
            True,
        )

        if not row:
            return

        (
            allocation_id,
            amount,
            method,
            recipient,
            reference_no,
            or_number,
            receipt,
            description,
            expense_id,
            status,
            submitted_by,
            due_date,
            request_id,
            submission_count,
        ) = row[0]

        if status != "Rejected":
            self.show_info(
                "Cannot resubmit", "Only a rejected liquidation can be resubmitted."
            )
            return

        if not self.is_admin() and submitted_by != self.user_id:
            self.show_info(
                "Not permitted",
                "Only the person who submitted this liquidation or an administrator "
                "can resubmit it.",
            )
            return

        if not self.ask_confirm(
            "Resubmit Liquidation",
            f"Resubmit this liquidation of {self.money(amount)}?\n\n"
            "A new Pending record is created. The rejected record and its "
            "reason stay in the history.",
            yes_text="Resubmit",
            no_text="Cancel",
            danger=False,
        ):
            return

        deadline = self._as_date(due_date)

        if not deadline or deadline < date.today():
            deadline = date.today() + timedelta(days=30)

        created = self.query(
            """
            INSERT INTO liquidations
                (allocation_id, submitted_by, amount, method, recipient,
                 reference_no, or_number, receipt, description, expense_id,
                 due_date, budget_request_id, resubmission_of, submission_count)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING liquidation_id
            """,
            (
                allocation_id,
                self.user_id,
                amount,
                method,
                recipient,
                reference_no,
                or_number,
                receipt,
                description,
                expense_id,
                deadline,
                request_id,
                liquidation_id,
                int(submission_count or 1) + 1,
            ),
            fetch=True,
            commit=True,
        )

        if not created:
            return

        new_id = created[0][0]

        self.audit(
            "Created",
            "Liquidations",
            new_id,
            f"Resubmitted liquidation #{liquidation_id}",
            {"Status": "Rejected"},
            {
                "Status": "Pending",
                "Amount": self.money(amount),
                "Submission": int(submission_count or 1) + 1,
                "Previous Record": liquidation_id,
            },
        )

        self._refresh_liquidation_list()

    def show_liquidations(self):
        self.clear_content()
        self.reset_nav_state()
        self.set_active("liquidations")

        role = self.current_role()
        can_submit = self.is_admin() or role == "Staff"

        def new_liquidation():
            self._open_new_liquidation(self.show_liquidations)

        self.page_header(
            "Liquidations",
            "Submit receipts for recorded expenses and review them.",
            ("＋  New Liquidation", new_liquidation) if can_submit else None,
        )

        if not can_submit:
            self.view_only_notice()

        filter_bar = ctk.CTkFrame(self.content, fg_color="transparent")
        filter_bar.pack(fill="x", padx=8, pady=(0, 10))

        for col in range(len(STATUS_CHOICES)):
            filter_bar.grid_columnconfigure(col, weight=1, uniform="liq_filters")

        self._status_choice = ctk.StringVar(value="All")
        for col, status in enumerate(STATUS_CHOICES):
            ctk.CTkRadioButton(
                filter_bar,
                fg_color=PRIMARY,
                hover_color=PRIMARY_HOVER,
                border_color=MUTED,
                border_width_checked=5,
                border_width_unchecked=2,
                radiobutton_width=18,
                radiobutton_height=18,
                text=status,
                variable=self._status_choice,
                value=status,
                command=self._refresh_liquidation_list,
                text_color=DARK,
                font=(FONT, 12),
                cursor="hand2",
            ).grid(row=0, column=col, sticky="w", padx=(0, 6))

        self._liquidation_list_card = self.make_card(self.content)
        self._liquidation_list_card.pack(fill="x", padx=5, pady=(0, 10))
        self._refresh_liquidation_list()

    def _refresh_liquidation_list(self):
        for child in self._liquidation_list_card.winfo_children():
            child.destroy()

        status_filter = self._status_choice.get()
        conditions = []
        params = []

        if status_filter == "Overdue":
            # Derived, never stored: an open liquidation past its deadline.
            conditions.append(
                "l.status IN ('Pending', 'Under Review') "
                "AND l.due_date IS NOT NULL AND l.due_date < CURRENT_DATE"
            )
        elif status_filter != "All":
            conditions.append("l.status=%s")
            params.append(status_filter)

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        try:
            rows = self.query(
                f"""
                SELECT l.liquidation_id,
                       b.budget_year,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       l.amount,
                       l.method,
                       l.recipient,
                       l.reference_no,
                       l.or_number,
                       l.receipt,
                       l.status,
                       su.username,
                       ap.username,
                       l.created_at,
                       l.due_date,
                       l.rejection_reason,
                       l.submission_count,
                       l.resubmission_of,
                       l.budget_request_id
                FROM liquidations l
                JOIN allocations a ON l.allocation_id=a.allocation_id
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                JOIN users su ON l.submitted_by=su.user_id
                LEFT JOIN users ap ON l.approved_by=ap.user_id
                {where}
                ORDER BY l.created_at DESC, l.liquidation_id DESC
                """,
                tuple(params),
                True,
            )
        except Error as error:
            self.db_error(error)
            return

        ids = [row[0] for row in rows]
        # One query for the whole page instead of one COUNT per row.
        document_counts = attachments.counts("liquidation", ids)

        table_rows = []
        for index, (
            liq_id,
            _year,
            event,
            amount,
            method,
            recipient,
            reference_no,
            or_number,
            receipt,
            row_status,
            submitted_by,
            approved_by,
            created_at,
            due_date,
            rejection_reason,
            submission_count,
            resubmission_of,
            budget_request_id,
        ) in enumerate(rows):
            shown_status = self._liquidation_display_status(row_status, due_date)

            table_rows.append(
                (
                    self.shorten(event, 22),
                    or_number or "—",
                    self.shorten(receipt, 18) if receipt else "—",
                    (
                        due_date.strftime("%b %d, %Y")
                        if hasattr(due_date, "strftime")
                        else "—"
                    ),
                    shown_status,
                )
            )

        def liquidation_actions(frame, index):
            liq_id = ids[index]
            row = rows[index]
            row_status = row[9]
            is_open = row_status in OPEN_STATUSES

            self.small_button(
                frame,
                "View",
                ROW_FILL,
                ROW_HOVER,
                ROW_TEXT,
                lambda i=liq_id: self._liquidation_detail(i),
                38,
            ).pack(side="left", padx=1)

            docs = document_counts.get(liq_id, 0)

            self.small_button(
                frame,
                f"Docs ({docs})" if docs else "Docs",
                ROW_FILL,
                ROW_HOVER,
                ROW_TEXT,
                lambda i=liq_id: self.manage_attachments(
                    "liquidation", i, self._refresh_liquidation_list, "Liquidation Documents"
                ),
                60,
            ).pack(side="left", padx=1)

            self.small_button(
                frame,
                "History",
                ROW_FILL,
                ROW_HOVER,
                ROW_TEXT,
                lambda i=liq_id: self._liquidation_history(i),
                52,
            ).pack(side="left", padx=1)

            if not self.is_admin():
                return

            actions = []

            if row_status == "Pending":
                actions.append(("Review", self._mark_under_review, 46))

            if is_open:
                actions.extend(
                    [
                        ("Release", self._release_liquidation, 50),
                        ("Reject", self._reject_liquidation, 44),
                    ]
                )

            if row_status == "Pending":
                actions.append(("Edit", self._open_edit_liquidation, 34))

            if row_status in ("Pending", "Rejected"):
                actions.append(("Delete", self._delete_liquidation, 44))

            for text, command, width in actions:
                self.small_button(
                    frame,
                    text,
                    ROW_FILL,
                    ROW_HOVER,
                    ROW_TEXT,
                    lambda i=liq_id, run=command: run(i),
                    width,
                ).pack(side="left", padx=1)

            # A rejected liquidation can be corrected and sent back in; the
            # rejected record and its review stay in the history.
            if row_status == "Rejected":
                self.small_button(
                    frame,
                    "Resubmit",
                    ROW_FILL,
                    ROW_HOVER,
                    ROW_TEXT,
                    lambda i=liq_id: self._resubmit_liquidation(i),
                    56,
                ).pack(side="left", padx=1)

        self.data_table(
            self._liquidation_list_card,
            [
                "Event / Organization",
                "OR Number",
                "Receipt",
                "Due",
                "Status",
                "Actions",
            ],
            [4, 2, 2, 2, 2, 9],
            table_rows,
            row_actions=liquidation_actions,
            empty_text="No liquidations match your filter.",
            left_cols=(0, 2),
            bold_cols=(),
        )

    def _open_new_liquidation(self, refresh):
        if not (self.is_admin() or self.current_role() == "Staff"):
            self.show_info("Not authorized", "Only authorized staff can submit liquidations.")
            return

        expense_options = self._liquidation_expense_options()
        request_options = self._approved_request_options()

        def save(values):
            try:
                # The expense already belongs to one allocation, so the
                # liquidation simply follows it.
                chosen = self._parse_liquidation_expense(values.get("expense"))
                owner = (
                    self.query(
                        "SELECT allocation_id FROM expenses WHERE expense_id=%s",
                        (chosen,), True,
                    )
                    if chosen is not None
                    else None
                )
                if not owner:
                    return (
                        "There is no recorded expense to liquidate yet. "
                        "Add one in Expense Records first."
                    )
                allocation_id = int(owner[0][0])
                amount = self.parse_amount(values["amount"])
                method = values["method"].strip()
                recipient = values["recipient"].strip()
                reference_no = values["reference_no"].strip()
                or_number = values["or_number"].strip()
                receipt = values["receipt"].strip()
                description = values["description"].strip()
                expense_id = self._parse_liquidation_expense(values.get("expense"))
                if values.get("expense") == "No expenses available" or expense_id is None:
                    return "Record an expense first, then select it as the liquidation's supporting expense."

                if amount <= 0:
                    return "Amount must be greater than zero."
                if not or_number or not receipt:
                    return "OR Number and receipt/proof reference are required."
                if len(or_number) > 100 or len(receipt) > 255:
                    return "OR Number and Receipt must be 100 and 255 characters or fewer."

                try:
                    due_date = date.fromisoformat(values["due_date"].strip())
                except ValueError:
                    return "Enter the submission deadline as YYYY-MM-DD."

                if due_date < date.today() - timedelta(days=3650):
                    return "Enter a realistic deadline for this liquidation."

                request_id = self._parse_optional_request(values.get("request"))

                if expense_id is not None:
                    linked = self.query(
                        "SELECT allocation_id, amount FROM expenses WHERE expense_id=%s",
                        (expense_id,), True,
                    )
                    if not linked:
                        return "The selected expense no longer exists."
                    if int(linked[0][0]) != allocation_id:
                        return "The liquidation and linked expense must belong to the same allocation."
                    if amount > float(linked[0][1]):
                        return "A linked liquidation cannot exceed the supporting expense amount."
                    already_linked = self.get_total(
                        "SELECT COALESCE(SUM(amount),0) FROM liquidations "
                        "WHERE expense_id=%s AND status<>'Rejected'",
                        (expense_id,),
                    )
                    if already_linked + amount > float(linked[0][1]):
                        return "Liquidation documents for this expense cannot exceed its expense amount."

                if expense_id is None:
                    available = self.allocation_available(allocation_id)
                    if available is None:
                        return "That allocation no longer exists."
                    if amount > available:
                        return (
                            "This unlinked disbursement would exceed the allocation. "
                            f"Only {self.money(available)} is available after "
                            "recorded expenses and other pending unlinked disbursements."
                        )

                created = self.query(
                    """
                    INSERT INTO liquidations
                        (allocation_id, submitted_by, amount, method, recipient,
                         reference_no, or_number, receipt, description, expense_id,
                         due_date, budget_request_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING liquidation_id
                    """,
                    (
                        allocation_id,
                        self.user_id,
                        amount,
                        method or None,
                        recipient or None,
                        reference_no or None,
                        or_number or None,
                        receipt or None,
                        description or None,
                        expense_id,
                        due_date,
                        request_id,
                    ),
                    fetch=True,
                    commit=True,
                )

                if not created:
                    return "Could not save the liquidation."

                self.audit(
                    "Created",
                    "Liquidations",
                    created[0][0],
                    f"Liquidation: {recipient or self._event_for(allocation_id)}",
                    None,
                    {
                        "Allocation": f"{self._allocation_year(allocation_id)} - "
                        f"{self._event_for(allocation_id)}",
                        "Amount": self.money(amount),
                        "Method": method or "",
                        "Recipient": recipient or "",
                        "Reference No": reference_no or "",
                        "OR Number": or_number or "",
                        "Receipt": receipt or "",
                        "Status": "Pending",
                        "Deadline": due_date,
                    },
                )
                return None

            except ValueError:
                return "Enter a valid allocation and amount."
            except Error as error:
                self.db_error(error)
                return "Could not save your changes right now. Please try again."

        self.open_editor(
            "New Liquidation",
            [
                (
                    "expense", "Supporting Expense", expense_options[0],
                    expense_options, False,
                    "", "The recorded expense these documents prove.",
                ),
                (
                    "amount", "Amount", "", None, False,
                    "e.g., 12500.00",
                    "Amount in pesos; cannot exceed what is left to liquidate "
                    "on the supporting expense.",
                ),
                (
                    "method", "Method (Cash / Check / Bank Transfer …)", "", None, False,
                    "e.g., Cash",
                ),
                (
                    "recipient", "Recipient / Vendor", "", None, False,
                    "e.g., ABC Office Supplies",
                ),
                (
                    "or_number", "OR Number", "", None, False,
                    "e.g., OR-2026-025",
                    "Official receipt number for this payment.",
                ),
                (
                    "receipt", "Receipt / Proof (file name or reference)", "", None, False,
                    "e.g., OR-2026-025.pdf",
                    "File name or reference of the supporting receipt.",
                ),
                (
                    "reference_no", "Reference No (optional)", "", None, False,
                    "e.g., REQ-2026-014",
                ),
                (
                    "description", "Description (optional)", "", None, False,
                    "e.g., Actual expenses for the scheduled training",
                ),
                (
                    "due_date",
                    "Submission Deadline (YYYY-MM-DD)",
                    (date.today() + timedelta(days=30)).isoformat(),
                    None,
                    False,
                    "e.g., 2026-12-31",
                    "Open liquidations past this date are shown as Overdue.",
                ),
                (
                    "request",
                    "Linked Approved Request (optional)",
                    request_options[0],
                    request_options,
                    False,
                    "",
                    "Link these documents to the approved budget request they "
                    "belong to.",
                ),
            ],
            save,
            refresh,
        )

    def _open_edit_liquidation(self, liquidation_id):
        if not self.is_admin():
            self.show_info("Admin only", "Only Admin can edit liquidations.")
            return

        row = self.query(
            """
            SELECT l.allocation_id, l.amount, l.method, l.recipient,
                   l.reference_no, l.or_number, l.receipt, l.description, l.status, l.expense_id
            FROM liquidations l
            WHERE l.liquidation_id=%s
            """,
            (liquidation_id,),
            True,
        )
        if not row:
            return
        (
            allocation_id,
            amount,
            method,
            recipient,
            reference_no,
            or_number,
            receipt,
            description,
            row_status,
            old_expense_id,
        ) = row[0]

        if row_status != "Pending":
            self.show_info(
                "Cannot edit",
                "Only Pending liquidations can be edited.",
            )
            return

        expense_options = self._liquidation_expense_options(old_expense_id)
        current_expense_option = next(
            (opt for opt in expense_options if old_expense_id and opt.startswith(f"{old_expense_id} - ")),
            expense_options[0],
        )

        def save(values):
            try:
                new_allocation_id = allocation_id  # replaced by the expense's own
                new_amount = self.parse_amount(values["amount"])
                new_method = values["method"].strip()
                new_recipient = values["recipient"].strip()
                new_reference_no = values["reference_no"].strip()
                new_or_number = values["or_number"].strip()
                new_receipt = values["receipt"].strip()
                new_description = values["description"].strip()
                new_expense_id = self._parse_liquidation_expense(values.get("expense"))
                if values.get("expense") == "No expenses available" or new_expense_id is None:
                    return "Record an expense first, then select it as the liquidation's supporting expense."

                if new_amount <= 0:
                    return "Amount must be greater than zero."
                if not new_or_number or not new_receipt:
                    return "OR Number and receipt/proof reference are required."
                if len(new_or_number) > 100 or len(new_receipt) > 255:
                    return "OR Number and Receipt must be 100 and 255 characters or fewer."

                if new_expense_id is not None:
                    linked = self.query(
                        "SELECT allocation_id, amount FROM expenses WHERE expense_id=%s",
                        (new_expense_id,), True,
                    )
                    if not linked:
                        return "The selected expense no longer exists."
                    # The expense decides the allocation, so the two can never clash.
                    new_allocation_id = int(linked[0][0])
                    if new_amount > float(linked[0][1]):
                        return "A linked liquidation cannot exceed the supporting expense amount."
                    already_linked = self.get_total(
                        "SELECT COALESCE(SUM(amount),0) FROM liquidations "
                        "WHERE expense_id=%s AND liquidation_id<>%s AND status<>'Rejected'",
                        (new_expense_id, liquidation_id),
                    )
                    if already_linked + new_amount > float(linked[0][1]):
                        return "Liquidation documents for this expense cannot exceed its expense amount."

                if new_expense_id is None:
                    available = self.allocation_available(new_allocation_id)
                    if available is None:
                        return "That allocation no longer exists."
                    # Add back the prior reservation only if it was unlinked.
                    if new_allocation_id == allocation_id and old_expense_id is None:
                        available += float(amount)
                    if new_amount > available:
                        return (
                            "This unlinked disbursement would exceed the allocation. "
                            f"Only {self.money(available)} is available after "
                            "recorded expenses and other pending unlinked disbursements."
                        )

                self.query(
                    """
                    UPDATE liquidations
                    SET allocation_id=%s, amount=%s, method=%s, recipient=%s,
                        reference_no=%s, or_number=%s, receipt=%s,
                        description=%s, expense_id=%s, updated_at=CURRENT_TIMESTAMP
                    WHERE liquidation_id=%s
                    """,
                    (
                        new_allocation_id,
                        new_amount,
                        new_method or None,
                        new_recipient or None,
                        new_reference_no or None,
                        new_or_number or None,
                        new_receipt or None,
                        new_description or None,
                        new_expense_id,
                        liquidation_id,
                    ),
                    commit=True,
                )

                self.audit(
                    "Updated",
                    "Liquidations",
                    liquidation_id,
                    f"Liquidation: {recipient or self._event_for(new_allocation_id)}",
                    {
                        "Allocation": f"{self._allocation_year(allocation_id)} - "
                        f"{self._event_for(allocation_id)}",
                        "Amount": self.money(amount),
                        "Method": method or "",
                        "Recipient": recipient or "",
                        "Reference No": reference_no or "",
                        "OR Number": or_number or "",
                        "Receipt": receipt or "",
                        "Description": description or "",
                    },
                    {
                        "Allocation": f"{self._allocation_year(new_allocation_id)} - "
                        f"{self._event_for(new_allocation_id)}",
                        "Amount": self.money(new_amount),
                        "Method": new_method or "",
                        "Recipient": new_recipient or "",
                        "Reference No": new_reference_no or "",
                        "OR Number": new_or_number or "",
                        "Receipt": new_receipt or "",
                        "Description": new_description or "",
                    },
                )
                return None
            except ValueError:
                return "Enter a valid allocation and amount."
            except Error as error:
                self.db_error(error)
                return "Could not save your changes right now. Please try again."

        self.open_editor(
            f"Edit Liquidation #{liquidation_id}",
            [
                ("expense", "Supporting Expense", current_expense_option, expense_options, False),
                ("amount", "Amount", f"{float(amount):.2f}", None, False),
                ("method", "Method (Cash / Check / Bank Transfer …)", method or "", None, False),
                ("recipient", "Recipient / Vendor", recipient or "", None, False),
                ("or_number", "OR Number", or_number or "", None, False),
                ("receipt", "Receipt / Proof (file name or reference)", receipt or "", None, False),
                ("reference_no", "Reference No (optional)", reference_no or "", None, False),
                ("description", "Description (optional)", description or "", None, False),
            ],
            save,
            self.show_liquidations,
        )

    def _delete_liquidation(self, liquidation_id):
        if not self.is_admin():
            self.show_info("Admin only", "Only Admin can delete liquidations.")
            return

        row = self.query(
            "SELECT status FROM liquidations WHERE liquidation_id=%s",
            (liquidation_id,),
            True,
        )
        if not row:
            return
        old_status = row[0][0]
        if old_status not in ("Pending", "Rejected"):
            self.show_info(
                "Cannot delete",
                "Released liquidations are part of the financial history.",
            )
            return

        if not self.ask_confirm(
            "Confirm Delete",
            "Delete this liquidation?\nThis permanently removes it.",
            yes_text="Delete",
            no_text="Cancel",
            danger=True,
        ):
            return

        details = self.query(
            """
            SELECT l.amount,
                   COALESCE(ev.event_name, c.category_name, 'Unassigned')
            FROM liquidations l
            JOIN allocations a ON l.allocation_id=a.allocation_id
            LEFT JOIN events ev ON a.event_id=ev.event_id
            LEFT JOIN categories c ON a.category_id=c.category_id
            WHERE l.liquidation_id=%s
            """,
            (liquidation_id,),
            True,
        )

        self.query(
            "DELETE FROM liquidations WHERE liquidation_id=%s",
            (liquidation_id,),
            commit=True,
        )

        if details:
            amount, event = details[0]
            self.audit(
                "Deleted",
                "Liquidations",
                liquidation_id,
                f"Liquidation: {event}",
                {
                    "Amount": self.money(amount),
                    "Status": old_status,
                },
            )

        self.show_liquidations()

    def _reject_liquidation(self, liquidation_id):
        if not self.is_admin():
            self.show_info("Admin only", "Only Admin can review liquidations.")
            return
        row = self.query(
            "SELECT amount, status, recipient FROM liquidations "
            "WHERE liquidation_id=%s",
            (liquidation_id,), True,
        )
        if not row or row[0][1] not in OPEN_STATUSES:
            self.show_info(
                "Cannot reject", "Only an open liquidation can be rejected."
            )
            return
        amount, status, recipient = row[0]
        confirmed, remarks = self.ask_confirm(
            "Reject Liquidation",
            f"Reject liquidation of {self.money(amount)} for {recipient or 'the selected allocation'}?",
            yes_text="Reject", no_text="Cancel", danger=True, note=True,
            note_placeholder="Required: explain what must be corrected",
        )
        if not confirmed:
            return
        if len(remarks or "") > 1000:
            self.show_info("Remarks too long", "Keep rejection remarks to 1,000 characters or fewer.")
            return

        # A rejection without a reason cannot be corrected by the submitter.
        if not (remarks or "").strip():
            self.show_info(
                "Reason required",
                "Enter the reason for rejecting this liquidation so it can be "
                "corrected and resubmitted.",
            )
            return

        updated = self.query(
            "UPDATE liquidations SET status='Rejected', approved_by=%s, remarks=%s, "
            "rejection_reason=%s, updated_at=CURRENT_TIMESTAMP "
            "WHERE liquidation_id=%s AND status IN ('Pending', 'Under Review') "
            "RETURNING liquidation_id",
            (self.user_id, remarks, remarks, liquidation_id), fetch=True, commit=True,
        )
        if not updated:
            self.show_info("Already reviewed", "This liquidation was already reviewed.")
            return
        self.audit(
            "Rejected", "Liquidations", liquidation_id,
            f"Rejected liquidation: {recipient or liquidation_id}",
            {"Status": "Pending", "Amount": self.money(amount)},
            {"Status": "Rejected", "Amount": self.money(amount), "Remarks": remarks or ""},
        )
        self.show_liquidations()

    def _release_liquidation(self, liquidation_id):
        if not self.is_admin():
            self.show_info("Admin only", "Only Admin can release liquidations.")
            return

        row = self.query(
            """
            SELECT l.allocation_id, l.amount, l.recipient, l.status,
                   COALESCE(ev.event_name, c.category_name, 'Unassigned')
            FROM liquidations l
            JOIN allocations a ON l.allocation_id=a.allocation_id
            LEFT JOIN events ev ON a.event_id=ev.event_id
            LEFT JOIN categories c ON a.category_id=c.category_id
            WHERE l.liquidation_id=%s
            """,
            (liquidation_id,),
            True,
        )
        if not row:
            return
        allocation_id, amount, recipient, row_status, event = row[0]

        if row_status not in OPEN_STATUSES:
            self.show_info(
                "Cannot release", "Only an open liquidation can be released."
            )
            return

        if not self.ask_confirm(
            "Release Liquidation",
            f"Release {self.money(amount)} for {recipient or event}?\n\n"
            "This confirms the submitted documents. The amount is already counted "
            "in the expense it supports.",
            yes_text="Release",
            no_text="Cancel",
            danger=False,
        ):
            return

        updated = self.query(
            """
            UPDATE liquidations
            SET status='Released', approved_by=%s, updated_at=CURRENT_TIMESTAMP
            WHERE liquidation_id=%s AND status IN ('Pending', 'Under Review')
            RETURNING liquidation_id
            """,
            (self.user_id, liquidation_id),
            fetch=True,
            commit=True,
        )
        if not updated:
            self.show_info("Already reviewed", "This liquidation was already reviewed.")
            return

        recipient_text = recipient or event
        self.audit(
            "Released",
            "Liquidations",
            liquidation_id,
            f"Liquidation: {recipient_text}",
            {
                "Status": "Pending",
                "Approved By": "",
            },
            {
                "Status": "Released",
                "Amount": self.money(amount),
                "Approved By": self.current_username(),
            },
        )

        self.show_liquidations()

    def _event_for(self, allocation_id):

        row = self.query(
            """
            SELECT COALESCE(ev.event_name, c.category_name, 'Unassigned')
            FROM allocations a
            LEFT JOIN events ev ON a.event_id=ev.event_id
            LEFT JOIN categories c ON a.category_id=c.category_id
            WHERE a.allocation_id=%s
            """,
            (allocation_id,),
            True,
        )
        return row[0][0] if row else ""

    def _allocation_year(self, allocation_id):

        row = self.query(
            """
            SELECT b.budget_year
            FROM allocations a
            JOIN budgets b ON a.budget_id=b.budget_id
            WHERE a.allocation_id=%s
            """,
            (allocation_id,),
            True,
        )
        return int(row[0][0]) if row else 0

    def _liquidation_detail(self, liquidation_id):
        row = self.query(
            """
            SELECT l.liquidation_id,
                   b.budget_year,
                   COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                   l.amount,
                   l.method,
                   l.recipient,
                   l.reference_no,
                   l.or_number,
                   l.receipt,
                   l.description,
                   l.status,
                   su.username,
                   ap.username,
                   l.created_at,
                   l.updated_at,
                   l.remarks,
                   l.due_date,
                   l.rejection_reason,
                   l.submission_count,
                   l.budget_request_id,
                   l.expense_id
            FROM liquidations l
            JOIN allocations a ON l.allocation_id=a.allocation_id
            JOIN budgets b ON a.budget_id=b.budget_id
            LEFT JOIN events ev ON a.event_id=ev.event_id
            LEFT JOIN categories c ON a.category_id=c.category_id
            JOIN users su ON l.submitted_by=su.user_id
            LEFT JOIN users ap ON l.approved_by=ap.user_id
            WHERE l.liquidation_id=%s
            """,
            (liquidation_id,),
            True,
        )
        if not row:
            return
        (
            liq_id,
            year,
            event,
            amount,
            method,
            recipient,
            reference_no,
            or_number,
            receipt,
            description,
            status,
            submitted_by,
            approved_by,
            created_at,
            updated_at,
            remarks,
            due_date,
            rejection_reason,
            submission_count,
            budget_request_id,
            expense_id,
        ) = row[0]

        allocation_id = self.query(
            "SELECT allocation_id FROM liquidations WHERE liquidation_id=%s",
            (liquidation_id,),
            True,
        )[0][0]

        spent = self.allocation_spent(allocation_id)

        shown_status = self._liquidation_display_status(status, due_date)

        lines = [
            f"Liquidation #:  {liq_id}",
            f"Event / Organization:  {event}",
            f"Budget Year:  {year}",
            f"Amount:  {self.money(amount)}",
            f"Method:  {method or '—'}",
            f"Recipient / Vendor:  {recipient or '—'}",
            f"OR Number:  {or_number or '—'}",
            f"Receipt / Proof:  {receipt or '—'}",
            f"Reference No:  {reference_no or '—'}",
            f"Remarks:  {remarks or '—'}",
            f"Status:  {shown_status}",
            f"Deadline:  {due_date.strftime('%b %d, %Y') if hasattr(due_date, 'strftime') else '—'}",
            f"Submission:  {submission_count or 1}",
            f"Documents Attached:  {attachments.count('liquidation', liq_id)}",
            f"Submitted By:  {submitted_by}",
            f"Created:  {created_at.strftime('%b %d, %Y') if hasattr(created_at, 'strftime') else str(created_at)}",
        ]

        if rejection_reason:
            lines.append(f"Rejection Reason:  {rejection_reason}")

        if budget_request_id:
            request_row = self.query(
                """
                SELECT br.amount,
                       COALESCE(e.event_name, br.category_name, 'Request')
                FROM budget_requests br
                LEFT JOIN events e ON br.event_id=e.event_id
                WHERE br.budget_request_id=%s
                """,
                (budget_request_id,),
                True,
            )

            if request_row:
                lines.append(
                    f"Linked Approved Request:  #{budget_request_id} "
                    f"({request_row[0][1]}, {self.money(request_row[0][0])})"
                )

        if description:
            lines.append(f"Description:  {description}")

        if approved_by:
            approved_at_text = (
                updated_at.strftime("%b %d, %Y %I:%M %p")
                if hasattr(updated_at, "strftime")
                else str(updated_at)
            )
            lines.append(f"Reviewed By:  {approved_by}")
            lines.append(f"Reviewed At:  {approved_at_text}")

        allocation_row = self.query(
            """
            SELECT a.allocated_amount
            FROM allocations a
            WHERE a.allocation_id=%s
            """,
            (allocation_id,),
            True,
        )
        if allocation_row:
            allocated = float(allocation_row[0][0])
            lines.append("")
            lines.append(f"Allocation total:  {self.money(allocated)}")
            lines.append(f"Spent so far:  {self.money(spent)}")
            lines.append(f"Left in allocation:  {self.money(allocated - spent)}")

        # How much of the supporting expense these documents already prove.
        if expense_id:
            expense_row = self.query(
                "SELECT amount FROM expenses WHERE expense_id=%s",
                (expense_id,),
                True,
            )

            if expense_row:
                expense_amount = float(expense_row[0][0])
                documented = self.get_total(
                    "SELECT COALESCE(SUM(amount), 0) FROM liquidations "
                    "WHERE expense_id=%s AND status<>'Rejected'",
                    (expense_id,),
                )
                lines.append("")
                lines.append(f"Supporting expense #{expense_id}:  {self.money(expense_amount)}")
                lines.append(f"Documented by liquidations:  {self.money(documented)}")
                lines.append(
                    f"Still unliquidated:  {self.money(max(expense_amount - documented, 0))}"
                )

        self.show_info(f"Liquidation #{liq_id}", "\n".join(lines))

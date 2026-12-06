"""Budget request screen: request funds for an event or organization.

A request is a proposed allocation. Any logged-in user can create one; only
Admin may review it. A new request starts as Pending and waits in the Approval
Workflow. Approval creates the Event / Organization record (if new), uses a
matching active budget plan or creates a plan equal to the approved amount if no
plan exists, then updates or creates the allocation. Pending requests do not
change budget totals.
"""

import customtkinter as ctk
from datetime import date, datetime
from core import notifications
from database.connection import Error, run_transaction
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

STATUS_CHOICES = ["All", "Pending", "Approved", "Rejected"]


class BudgetRequestView:
    def show_budget_requests(self):
        self.clear_content()
        self.reset_nav_state()
        self.set_active("budget_requests")
        self.refresh_request_badge()

        can_submit = self.user_id is not None

        def new_request():
            self._open_new_request(self.show_budget_requests)

        self.page_header(
            "Budget Requests",
            "Request funds for an event or organization.",
            ("＋  New Request", new_request) if can_submit else None,
        )

        if not can_submit:
            self.view_only_notice()
            return

        filter_bar = ctk.CTkFrame(self.content, fg_color="transparent")
        filter_bar.pack(fill="x", padx=8, pady=(0, 10))

        for col in range(len(STATUS_CHOICES)):
            filter_bar.grid_columnconfigure(col, weight=1, uniform="req_filters")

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
                command=self._refresh_request_list,
                text_color=DARK,
                font=(FONT, 12),
                cursor="hand2",
            ).grid(row=0, column=col, sticky="w", padx=(0, 6))

        self._request_list_card = self.make_card(self.content)
        self._request_list_card.pack(fill="x", padx=5, pady=(0, 10))
        self._refresh_request_list()

    def _refresh_request_list(self):
        for child in self._request_list_card.winfo_children():
            child.destroy()

        status_filter = self._status_choice.get()
        conditions = []
        params = []
        if status_filter != "All":
            conditions.append("br.status=%s")
            params.append(status_filter)

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        try:
            rows = self.query(
                f"""
                SELECT br.budget_request_id,
                       u.username,
                       COALESCE(e.event_name, br.category_name, 'Unassigned'),
                       br.budget_year,
                       COALESCE(br.purpose, br.reason, ''),
                       br.amount,
                       br.status,
                       br.created_at
                FROM budget_requests br
                JOIN users u ON br.requested_by=u.user_id
                LEFT JOIN events e ON br.event_id=e.event_id
                {where}
                ORDER BY br.created_at DESC, br.budget_request_id DESC
                """,
                tuple(params),
                True,
            )
        except Error as error:
            self.db_error(error)
            return

        ids = [row[0] for row in rows]

        table_rows = []
        for index, (
            req_id,
            username,
            event,
            year,
            purpose,
            amount,
            row_status,
            created_at,
        ) in enumerate(rows):
            table_rows.append(
                (
                    self.shorten(event, 24),
                    self.money(amount),
                    self.shorten(purpose or "—", 30),
                    row_status,
                )
            )

        def request_actions(frame, index):
            req_id = ids[index]

            # Reviewing happens in the Approval Workflow, so this screen keeps
            # a single read-only action per request.
            self.small_button(
                frame,
                "View",
                ROW_FILL,
                ROW_HOVER,
                ROW_TEXT,
                lambda i=req_id: self._request_detail(i),
                50,
            ).pack(side="left", padx=2)

        self.data_table(
            self._request_list_card,
            [
                "Event / Organization",
                "Amount",
                "Purpose",
                "Status",
                "Actions",
            ],
            [5, 2, 5, 2, 3],
            table_rows,
            row_actions=request_actions,
            empty_text="No requests match your filter.",
            left_cols=(0, 2),
            bold_cols=(1,),
        )

    def _open_new_request(self, refresh):
        # Years that already have plans, plus this year and the next, so a
        # request can also be made for a year that has no plan yet.
        this_year = date.today().year
        known_years = {
            int(row[0])
            for row in self.query(
                "SELECT DISTINCT budget_year FROM budgets", fetch=True
            )
        }
        budget_years = [
            str(year)
            for year in sorted(known_years | {this_year, this_year + 1}, reverse=True)
        ]
        default_year = str(this_year)

        event_rows = self.query(
            "SELECT event_id, event_name FROM events ORDER BY event_name",
            fetch=True,
        )
        event_options = [f"{row[0]} - {row[1]}" for row in event_rows] or [
            "No events available"
        ]

        def save(values):
            try:
                year = int(values["year"])
                purpose = values["purpose"].strip()
                amount = self.parse_amount(values["amount"])
                new_event = values["new_event"].strip()

                if year < 2000:
                    return "Enter a valid budget year."
                if amount <= 0:
                    return "Amount must be greater than zero."
                if not purpose:
                    return "Enter the purpose of this request."
                if len(purpose) > 500:
                    return "Keep the purpose to 500 characters or fewer."

                if new_event:
                    event_id = self.get_or_create_event(new_event)
                    event_label = new_event
                    if not event_id:
                        return "Could not save the Event / Organization name."
                elif values["event"] and values["event"] != "No events available":
                    event_id = int(values["event"].split(" - ")[0])
                    event_label = values["event"].split(" - ", 1)[-1]
                else:
                    return "Select or enter an Event / Organization."

                created = self.query(
                    """
                    INSERT INTO budget_requests
                        (requested_by, budget_year, event_id, amount,
                         purpose, status)
                    VALUES (%s, %s, %s, %s, %s, 'Pending')
                    RETURNING budget_request_id
                    """,
                    (self.user_id, year, event_id, amount, purpose),
                    fetch=True,
                    commit=True,
                )

                if not created:
                    return "Could not save the request."

                request_id = created[0][0]

                self.audit(
                    "Created",
                    "Budget Requests",
                    created[0][0],
                    f"Budget request: {event_label}",
                    None,
                    {
                        "Requested By": self.current_username(),
                        "Event / Organization": event_label,
                        "Budget Year": year,
                        "Purpose": purpose,
                        "Amount": self.money(amount),
                        "Status": "Pending",
                    },
                )

                # Notify the administrators only once the request is saved.
                if not self.is_admin():
                    notifications.budget_request_submitted(request_id)

                # Every request waits in the Approval Workflow queue. A
                # requester can never decide their own request, so an
                # administrator's own request is reviewed by another
                # administrator (also enforced by a database trigger).
                self.refresh_request_badge()
                return None

            except ValueError:
                return "Enter a valid year and amount."
            except Error as error:
                self.db_error(error)
                return "Could not save your changes right now. Please try again."

        self.open_editor(
            "New Budget Request",
            [
                (
                    "event",
                    "Event / Organization",
                    event_options[0],
                    event_options,
                    False,
                    "",
                    "Choose the event this request is for, or type a new name below.",
                ),
                (
                    "new_event",
                    "New Event / Organization (optional)",
                    "",
                    None,
                    False,
                    "e.g., Request for Computer Units",
                    "Only fill this in when the event does not exist yet.",
                ),
                ("year", "Budget Year", default_year, budget_years, False),
                (
                    "purpose",
                    "Purpose",
                    "",
                    None,
                    False,
                    "e.g., Replace outdated laboratory computers",
                    "Explain what the funds will be used for (up to 500 characters).",
                ),
                (
                    "amount",
                    "Requested Amount",
                    "",
                    None,
                    False,
                    "e.g., 75000.00",
                    "Amount in pesos, greater than zero.",
                ),
            ],
            save,
            refresh,
            intro="Requests are approved or rejected by an administrator other "
            "than the person who submitted them.",
        )

    def _review_request(self, request_id, new_status, refresh=None):
        if not self.is_admin():
            self.show_info("Admin only", "Only Admin can review budget requests.")
            return

        row = self.query(
            """
            SELECT br.status,
                   COALESCE(e.event_name, br.category_name, ''),
                   br.budget_year,
                   br.amount,
                   br.event_id,
                   br.requested_by
            FROM budget_requests br
            LEFT JOIN events e ON br.event_id=e.event_id
            WHERE br.budget_request_id=%s
            """,
            (request_id,),
            True,
        )
        if not row:
            return
        status, event, year, amount, event_id, requested_by = row[0]

        if status != "Pending":
            self.show_info(
                "Cannot review",
                "Only Pending requests can be approved or rejected.",
            )
            return

        # Separation of duties: nobody decides their own request, and the
        # database refuses it even if this screen were bypassed.
        if requested_by is not None and int(requested_by) == int(self.user_id or 0):
            self.show_info(
                "Cannot review your own request",
                "A budget request must be approved or rejected by another "
                "administrator. Ask a fellow administrator to review it.",
            )
            return

        approving = new_status == "Approved"
        action = "Approve" if approving else "Reject"
        question = (
            f"{action} the request of {self.money(amount)} for "
            f"{event or 'this event'}?"
        )

        # Additional funds can be more than the plan has left. The approver is
        # told before deciding that approving also raises the plan.
        shortfall = 0.0
        if approving:
            shortfall = self._plan_shortfall(year, event_id, float(amount))
            if shortfall:
                question += (
                    f"\n\nThis is {self.money(shortfall)} more than the budget "
                    "plan has left. Approving raises the plan's total budget by "
                    "that amount."
                )

        confirmed, remarks = self.ask_confirm(
            f"{action} Budget Request",
            question,
            yes_text=action,
            no_text="Cancel",
            danger=not approving,
            note=True,
            note_placeholder=(
                "e.g., Reviewed and approved for procurement"
                if approving
                else "Required: explain why this request is rejected"
            ),
        )
        if not confirmed:
            return
        if len(remarks) > 1000:
            self.show_info(
                "Remarks too long", "Keep remarks to 1,000 characters or fewer."
            )
            return

        # A rejection must say why: the reason is stored, audited and emailed.
        if not approving and not (remarks or "").strip():
            self.show_info(
                "Reason required",
                "Enter the reason for rejecting this request so the requester "
                "knows what to change.",
            )
            return

        # Older requests only carried a category name; turn it into the real
        # Event / Organization record at the moment it is approved.
        if not event_id:
            event_id = self.get_or_create_event(event)
            if not event_id:
                self.show_info(
                    "Cannot approve",
                    "This request has no Event / Organization. Recreate it.",
                )
                return
            self.query(
                "UPDATE budget_requests SET event_id=%s WHERE budget_request_id=%s",
                (event_id, request_id),
                commit=True,
            )

        label = f"Budget request: {event}"

        try:
            def decide(cursor):
                cursor.execute(
                    "SELECT status, event_id, budget_year, amount FROM budget_requests "
                    "WHERE budget_request_id=%s FOR UPDATE",
                    (request_id,),
                )
                locked = cursor.fetchone()
                if not locked or locked[0] != "Pending":
                    raise ValueError("This request has already been reviewed.")
                locked_event_id, locked_year, locked_amount = locked[1], locked[2], float(locked[3])
                allocation_id = None
                budget_id = None
                budget_created = False
                raised = None
                if new_status == "Approved":
                    cursor.execute(
                        "SELECT budget_id, total_budget FROM budgets "
                        "WHERE budget_year=%s "
                        "AND (event_id=%s OR event_id IS NULL) "
                        "ORDER BY (event_id IS NULL) LIMIT 1 FOR UPDATE",
                        (locked_year, locked_event_id),
                    )
                    budget_row = cursor.fetchone()
                    if not budget_row:
                        cursor.execute(
                            "INSERT INTO budgets (event_id, budget_year, total_budget, category) "
                            "VALUES (%s, %s, %s, NULL) RETURNING budget_id, total_budget",
                            (locked_event_id, locked_year, locked_amount),
                        )
                        budget_row = cursor.fetchone()
                        budget_created = True
                    budget_id, plan_total = budget_row[0], float(budget_row[1])
                    cursor.execute(
                        "SELECT COALESCE(SUM(allocated_amount),0) FROM allocations "
                        "WHERE budget_id=%s",
                        (budget_id,),
                    )
                    allocated_total = float(cursor.fetchone()[0] or 0)
                    needed = round(allocated_total + locked_amount, 2)
                    if needed > plan_total:
                        if round(needed - plan_total, 2) > shortfall:
                            raise ValueError(
                                "The budget plan changed while you were reviewing. "
                                "Open the request and review it again."
                            )
                        cursor.execute(
                            "UPDATE budgets SET total_budget=%s WHERE budget_id=%s",
                            (needed, budget_id),
                        )
                        raised = (plan_total, needed)
                    cursor.execute(
                        "SELECT allocation_id, allocated_amount "
                        "FROM allocations WHERE budget_id=%s AND event_id=%s FOR UPDATE",
                        (budget_id, locked_event_id),
                    )
                    existing_allocation = cursor.fetchone()
                    if existing_allocation:
                        allocation_id = existing_allocation[0]
                        previous = float(existing_allocation[1])
                        cursor.execute(
                            "UPDATE allocations SET allocated_amount=%s "
                            "WHERE allocation_id=%s",
                            (round(previous + locked_amount, 2), allocation_id),
                        )
                    else:
                        cursor.execute(
                            "INSERT INTO allocations (budget_id,event_id,allocated_amount) "
                            "VALUES (%s,%s,%s) RETURNING allocation_id",
                            (budget_id, locked_event_id, locked_amount),
                        )
                        allocation_id = cursor.fetchone()[0]

                cursor.execute(
                    "UPDATE budget_requests SET status=%s, reviewed_by=%s, "
                    "reviewed_at=CURRENT_TIMESTAMP, remarks=%s, updated_at=CURRENT_TIMESTAMP "
                    "WHERE budget_request_id=%s AND status='Pending' RETURNING budget_request_id",
                    (new_status, self.user_id, remarks or None, request_id),
                )
                if not cursor.fetchone():
                    raise ValueError("This request has already been reviewed.")
                return allocation_id, budget_id, budget_created, raised

            allocation_id, budget_id, budget_created, raised = run_transaction(decide)
        except ValueError as error:
            self.show_info("Cannot review request", str(error))
            return
        except Error as error:
            self.db_error(error)
            return

        if new_status == "Approved":
            if budget_created:
                self.audit(
                    "Created", "Budgets", budget_id, f"Approved request budget: {event}",
                    None, {"Budget Year": year, "Event / Organization": event,
                          "Total Budget": self.money(amount), "Source": "Approved Budget Request"},
                )
            if raised:
                self.audit(
                    "Updated", "Budgets", budget_id,
                    f"Budget raised by approved request: {event}",
                    {"Total Budget": self.money(raised[0])},
                    {"Total Budget": self.money(raised[1])},
                )
            self.audit(
                "Approved",
                "Allocations",
                allocation_id,
                f"Approved allocation: {event}",
                None,
                {
                    "Budget Year": year,
                    "Event / Organization": event,
                    "Approved Request": self.money(amount),
                },
            )
            old_values = {"Status": "Pending"}
            new_values = {
                "Status": "Approved",
                "Reviewed By": self.current_username(),
                "Reviewed At": datetime.now().strftime("%b %d, %Y %I:%M %p"),
                "Remarks": remarks,
                "Amount": self.money(amount),
                "Allocation Updated": self.money(amount),
            }
        else:
            old_values = {"Status": "Pending"}
            new_values = {
                "Status": "Rejected",
                "Reviewed By": self.current_username(),
                "Reviewed At": datetime.now().strftime("%b %d, %Y %I:%M %p"),
                "Remarks": remarks,
                "Amount": self.money(amount),
            }

        self.audit(
            new_status,
            "Budget Requests",
            request_id,
            label,
            old_values,
            new_values,
        )

        # Only after the transaction committed: an approval that failed must
        # never produce an approval email.
        notifications.budget_request_decided(request_id, new_status, remarks)

        self.refresh_request_badge()

        # The screen that called this decides where to land afterwards: the
        # request list, or the Approval Workflow queue.
        (refresh or self.show_budget_requests)()

    def _plan_shortfall(self, year, event_id, amount):
        """How far a request exceeds what its budget plan has left (0 if not)."""

        rows = self.query(
            """
            SELECT b.total_budget,
                   COALESCE((SELECT SUM(a.allocated_amount) FROM allocations a
                             WHERE a.budget_id=b.budget_id), 0)
            FROM budgets b
            WHERE b.budget_year=%s
              AND (b.event_id=%s OR b.event_id IS NULL)
            ORDER BY (b.event_id IS NULL)
            LIMIT 1
            """,
            (year, event_id),
            True,
        )

        # With no active plan, approval creates one for exactly this amount.
        if not rows:
            return 0.0

        total, allocated = float(rows[0][0]), float(rows[0][1])

        return max(round(allocated + amount - total, 2), 0.0)

    def _request_detail(self, request_id):
        row = self.query(
            """
            SELECT br.budget_request_id,
                   u.username,
                   br.budget_year,
                   COALESCE(e.event_name, br.category_name, 'Unassigned'),
                   COALESCE(br.purpose, br.reason, ''),
                   br.amount,
                   br.status,
                   br.created_at,
                   br.reviewed_by,
                   br.reviewed_at,
                   br.remarks
            FROM budget_requests br
            JOIN users u ON br.requested_by=u.user_id
            LEFT JOIN events e ON br.event_id=e.event_id
            WHERE br.budget_request_id=%s
            """,
            (request_id,),
            True,
        )
        if not row:
            return
        (
            req_id,
            requester,
            year,
            event,
            purpose,
            amount,
            status,
            created_at,
            reviewed_by,
            reviewed_at,
            remarks,
        ) = row[0]

        lines = [
            f"Request #:  {req_id}",
            f"Requested By:  {requester}",
            f"Event / Organization:  {event}",
            f"Budget Year:  {year}",
            f"Purpose:  {purpose or '—'}",
            f"Amount:  {self.money(amount)}",
            f"Status:  {status}",
            f"Date:  {created_at.strftime('%b %d, %Y') if hasattr(created_at, 'strftime') else str(created_at)}",
        ]

        if remarks:
            lines.append(f"Remarks:  {remarks}")

        if reviewed_by:
            reviewed_by_name = self.query(
                "SELECT username FROM users WHERE user_id=%s",
                (reviewed_by,),
                True,
            )
            reviewed_by_name = reviewed_by_name[0][0] if reviewed_by_name else ""
            reviewed_at_text = (
                reviewed_at.strftime("%b %d, %Y %I:%M %p")
                if hasattr(reviewed_at, "strftime")
                else str(reviewed_at)
            )
            lines.append(f"Reviewed By:  {reviewed_by_name}")
            lines.append(f"Reviewed At:  {reviewed_at_text}")

        if status == "Pending" and self.is_admin():
            lines.append("")
            lines.append(
                "You can Approve or Reject this request from the Approval Workflow."
            )

        self.show_info(f"Budget Request #{req_id}", "\n".join(lines))

"""Approval Workflow: the Admin review queue for Pending budget requests.

Every new request starts as Pending, so this is the queue that holds all work
waiting for a decision. Approving or rejecting reuses the same logic as the
request screen, so a request can never be decided twice or from two places with
different rules.
"""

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


class ApprovalWorkflowView:
    def show_approval_workflow(self):

        self.clear_content()
        self.reset_nav_state()
        self.set_active("approvals")
        self.refresh_request_badge()

        self.page_header(
            "Approval Workflow",
            "Review pending budget requests and approve or reject them.",
        )

        if not self.require_admin():
            return

        filter_bar = ctk.CTkFrame(self.content, fg_color="transparent")
        filter_bar.pack(fill="x", padx=8, pady=(0, 10))

        self._approval_choice = ctk.StringVar(value="Pending Review")

        for col, choice in enumerate(("Pending Review", "Decided")):
            filter_bar.grid_columnconfigure(col, weight=1, uniform="approval_filters")
            ctk.CTkRadioButton(
                filter_bar,
                fg_color=PRIMARY,
                hover_color=PRIMARY_HOVER,
                border_color=MUTED,
                border_width_checked=5,
                border_width_unchecked=2,
                radiobutton_width=18,
                radiobutton_height=18,
                text=choice,
                variable=self._approval_choice,
                value=choice,
                command=self._refresh_approval_list,
                text_color=DARK,
                font=(FONT, 12),
                cursor="hand2",
            ).grid(row=0, column=col, sticky="w", padx=(0, 6))

        self._approval_card = self.make_card(self.content)
        self._approval_card.pack(fill="x", padx=5, pady=(0, 10))
        self._refresh_approval_list()

    def _refresh_approval_list(self):

        for child in self._approval_card.winfo_children():
            child.destroy()

        choice = self._approval_choice.get()

        conditions = []
        params = []

        if choice == "Pending Review":
            conditions.append("br.status='Pending'")
        else:
            conditions.append("br.status IN ('Approved', 'Rejected')")

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        try:
            rows = self.query(
                f"""
                SELECT br.budget_request_id,
                       COALESCE(e.event_name, br.category_name, 'Unassigned'),
                       br.budget_year,
                       br.amount,
                       COALESCE(br.purpose, br.reason, ''),
                       br.status,
                       u.username,
                       br.created_at
                FROM budget_requests br
                JOIN users u ON br.requested_by=u.user_id
                LEFT JOIN events e ON br.event_id=e.event_id
                {where}
                ORDER BY br.created_at, br.budget_request_id
                """,
                tuple(params),
                True,
            )
        except Error as error:
            self.db_error(error)
            return

        table_rows = []
        for (
            request_id,
            event,
            year,
            amount,
            purpose,
            status,
            requester,
            created_at,
        ) in rows:
            table_rows.append(
                (
                    self.shorten(event, 24),
                    self.money(amount),
                    self.shorten(purpose or "—", 30),
                    requester,
                    status,
                )
            )

        def actions(frame, index):

            request_id = rows[index][0]
            row_status = rows[index][5]

            if row_status == "Pending":
                self.small_button(
                    frame,
                    "Approve",
                    ROW_FILL,
                    ROW_HOVER,
                    ROW_TEXT,
                    lambda i=request_id: self._review_request(
                        i,
                        "Approved",
                        refresh=self.show_approval_workflow,
                    ),
                    54,
                ).pack(side="left", padx=1)

                self.small_button(
                    frame,
                    "Reject",
                    ROW_FILL,
                    ROW_HOVER,
                    ROW_TEXT,
                    lambda i=request_id: self._review_request(
                        i,
                        "Rejected",
                        refresh=self.show_approval_workflow,
                    ),
                    50,
                ).pack(side="left", padx=1)

        self.data_table(
            self._approval_card,
            [
                "Event / Organization",
                "Amount",
                "Purpose",
                "Requested By",
                "Status",
                "Actions",
            ],
            [4, 2, 5, 3, 2, 4],
            table_rows,
            row_actions=actions,
            empty_text="Nothing waiting for review.",
            left_cols=(0, 2),
            bold_cols=(1,),
        )

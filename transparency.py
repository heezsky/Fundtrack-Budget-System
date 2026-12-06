"""Public transparency view: allocation and spending breakdown."""

from datetime import datetime
import re
import customtkinter as ctk
from database.connection import Error
from database.queries import TOTAL_ALLOCATED, TOTAL_BUDGET, TOTAL_EXPENSES
from config.theme import (
    ACCENT_TEXT,
    PRIMARY_HOVER,
    FONT,
    BORDER,
    BROWN,
    DARK,
    GOLD_TEXT,
    LIGHT,
    MUTED,
    PRIMARY,
    RED,
    STATUS_GREEN,
)


class TransparencyView:
    def show_transparency(self):

        self.clear_content()
        self.reset_nav_state()
        self.set_active("transparency")

        self.page_header(
            "Budget Transparency View",
            "View the current status of the budget, from allocation to spending.",
        )

        try:

            budget = self.get_total(TOTAL_BUDGET)

            allocated = self.get_total(TOTAL_ALLOCATED)

            spent = self.get_total(TOTAL_EXPENSES)

            recent = self.query(
                """
                SELECT expense_date, description, amount
                FROM expenses
                ORDER BY expense_date DESC, expense_id DESC
                LIMIT 5
            """,
                fetch=True,
            )

            distribution = self.query(
                """
                SELECT COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       SUM(a.allocated_amount)
                FROM allocations a
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                GROUP BY 1
            """,
                fetch=True,
            )

            rows = self.query(
                """
                SELECT b.budget_year,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       a.allocated_amount,
                       COALESCE((SELECT SUM(e.amount) FROM expenses e
                                 WHERE e.allocation_id=a.allocation_id), 0),
                       COALESCE(fs.name, '—')
                FROM allocations a
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                LEFT JOIN funding_sources fs
                    ON b.funding_source_id=fs.funding_source_id
                ORDER BY b.budget_year DESC
            """,
                fetch=True,
            )

        except Error as error:
            self.db_error(error)
            return

        remaining = allocated - spent

        used_percent = (spent / allocated * 100) if allocated > 0 else 0
        left_percent = max(100 - used_percent, 0) if allocated > 0 else 0

        # -------------------------------------------------
        # SUMMARY CARDS
        # -------------------------------------------------

        cards = self.card_row(3, "transparency_cards")

        self.info_card(cards, 0, "▥", "Total Budget", "#E8EEF6", BROWN, amount=budget,
                       subtitle=f"{self.money(allocated)} allocated")

        self.info_card(
            cards, 1, "✓", "Total Spent", "#E8F5EC", STATUS_GREEN, amount=spent
        )

        self.info_card(
            cards,
            2,
            "％",
            "Remaining",
            "#FFF5D6",
            GOLD_TEXT,
            text=f"{left_percent:.0f}%",
            subtitle=f"{self.money(remaining)} left",
        )

        # -------------------------------------------------
        # STATUS + TRANSACTIONS (left) / DISTRIBUTION (right)
        # -------------------------------------------------

        lower = ctk.CTkFrame(self.content, fg_color="transparent")
        lower.pack(fill="x")

        lower.grid_columnconfigure(0, weight=3, uniform="transparency_lower")
        lower.grid_columnconfigure(1, weight=2, uniform="transparency_lower")

        left = ctk.CTkFrame(lower, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew")

        # Budget Status

        status_card = self.make_card(left)
        status_card.pack(fill="x", padx=5, pady=5)

        self.card_heading(
            status_card, "Budget Status", "Share of the allocated budget already spent"
        )

        bar_row = ctk.CTkFrame(status_card, fg_color="transparent")
        bar_row.pack(fill="x", padx=18, pady=(0, 20))

        if used_percent >= 90:
            bar_color = RED
        else:
            bar_color = PRIMARY

        progress = ctk.CTkProgressBar(
            bar_row,
            height=16,
            corner_radius=8,
            fg_color=BORDER,
            progress_color=bar_color,
        )

        progress.pack(side="left", fill="x", expand=True)
        progress.set(min(used_percent / 100, 1.0))

        ctk.CTkLabel(
            bar_row,
            text=f"{used_percent:.0f}%",
            font=(FONT, 16, "bold"),
            text_color=ACCENT_TEXT,
        ).pack(side="left", padx=(12, 0))

        # Recent Transactions

        recent_card = self.make_card(left)
        recent_card.pack(fill="x", padx=5, pady=5)

        self.card_heading(recent_card, "Recent Transactions")

        recent_rows = []

        for when, details, value in recent:

            recent_rows.append(
                (
                    (
                        when.strftime("%b %d, %Y")
                        if hasattr(when, "strftime")
                        else str(when)
                    ),
                    self.shorten(details, 28),
                    self.money(value),
                    "Expense",
                )
            )

        self.data_table(
            recent_card,
            ["Date", "Description", "Amount", "Type"],
            [3, 5, 3, 2],
            recent_rows,
            empty_text="No transactions available.",
            left_cols=(1,),
            bold_cols=(2,),
            color_cols={3: RED},
        )

        # Event Distribution

        dist_card = self.make_card(lower)

        dist_card.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)

        self.card_heading(
            dist_card,
            "Event Distribution",
            "Share of the allocated funds per event or organization",
        )

        slices = self.make_slices([(name, value) for name, value in distribution])

        allocated_percent = min(allocated / budget * 100, 100) if budget > 0 else 0

        self.donut_chart(
            dist_card, slices, center_text=f"{allocated_percent:.0f}%\nallocated"
        ).pack(pady=(4, 10))

        self.chart_legend(dist_card, slices).pack(fill="x", padx=24, pady=(0, 18))

        # -------------------------------------------------
        # BUDGET BREAKDOWN
        # -------------------------------------------------

        breakdown_card = self.make_card(self.content)
        breakdown_card.pack(fill="x", padx=5, pady=(5, 10))

        self.card_heading(
            breakdown_card,
            "Budget Breakdown",
            "How the funds are allocated and spent",
        )

        breakdown_rows = []

        for year, event, allocated_amount, spent_amount, funding_name in rows:

            allocated_amount = float(allocated_amount)
            spent_amount = float(spent_amount)

            breakdown_rows.append(
                (
                    year,
                    self.shorten(event, 28),
                    self.shorten(funding_name or "—", 22),
                    self.money(allocated_amount),
                    self.money(spent_amount),
                    self.money(allocated_amount - spent_amount),
                )
            )

        self.data_table(
            breakdown_card,
            [
                "Year",
                "Event / Organization",
                "Funding Source",
                "Allocated",
                "Expenses",
                "Balance",
            ],
            [2, 4, 3, 3, 3, 3],
            breakdown_rows,
            empty_text="No allocations to show yet.",
            left_cols=(1, 2),
            bold_cols=(1,),
        )

        # -------------------------------------------------
        # ACTIVITY (filtered)
        # -------------------------------------------------

        activity_card = self.make_card(self.content)
        activity_card.pack(fill="x", padx=5, pady=(5, 10))

        self.card_heading(
            activity_card,
            "Activity",
            "What happened to the budget, filtered by record type",
        )

        filters = ctk.CTkFrame(activity_card, fg_color="transparent")
        filters.pack(fill="x", padx=18, pady=(0, 6))

        self._transparency_filter = ctk.StringVar(value="All Records")

        for col, choice in enumerate(
            (
                "All Records",
                "Budgets",
                "Expenses",
                "Requests",
                "Liquidations",
            )
        ):
            filters.grid_columnconfigure(col, weight=1, uniform="transparency_tabs")
            ctk.CTkRadioButton(
                filters,
                fg_color=PRIMARY,
                hover_color=PRIMARY_HOVER,
                border_color=MUTED,
                border_width_checked=5,
                border_width_unchecked=2,
                radiobutton_width=18,
                radiobutton_height=18,
                text=choice,
                variable=self._transparency_filter,
                value=choice,
                command=lambda: self._refresh_activity(holder),
                text_color=DARK,
                font=(FONT, 12),
                cursor="hand2",
            ).grid(row=0, column=col, sticky="w", padx=(0, 6))

        holder = ctk.CTkFrame(activity_card, fg_color="transparent")
        holder.pack(fill="x")
        self._refresh_activity(holder)

        # -------------------------------------------------
        # FOOTER
        # -------------------------------------------------

        footer = ctk.CTkFrame(self.content, fg_color="transparent")
        footer.pack(fill="x", padx=8, pady=(0, 8))

        ctk.CTkLabel(
            footer,
            text="This view shows budget summaries intended for transparency. "
            "Receipts and supporting documents are never shown here.",
            font=(FONT, 13),
            text_color=MUTED,
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="⟳  Refresh",
            command=self.show_transparency,
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=DARK,
            font=(FONT, 13, "bold"),
            width=90,
            height=30,
            cursor="hand2",
        ).pack(side="right")

        ctk.CTkLabel(
            footer,
            text="Last Updated: " + datetime.now().strftime("%b %d, %Y %I:%M %p"),
            font=(FONT, 13),
            text_color=MUTED,
        ).pack(side="right", padx=(0, 8))

    # ------------------------------------------------------------------
    # Activity tabs: All Records / Budgets / Expenses / Requests /
    # Liquidations. Reads the audit trail, which is the one place that
    # records what happened, when, and by which account.
    # ------------------------------------------------------------------

    # Only budget records are public. Accounts, sign-ins and the calendar stay
    # in the administrator's Audit Trail.
    ACTIVITY_TABLES = {
        "All Records": (
            "Budgets",
            "Allocations",
            "Categories",
            "Expenses",
            "Budget Requests",
            "Liquidations",
        ),
        "Budgets": ("Budgets", "Allocations", "Categories"),
        "Expenses": ("Expenses",),
        "Requests": ("Budget Requests",),
        "Liquidations": ("Liquidations",),
    }

    @staticmethod
    def activity_amount(old_values, new_values, action):

        # The audit row stores a readable "Key: value | Key: value" line, so
        # the amount is read back out of it instead of guessing a total.

        text = old_values if action in ("Deleted", "Disabled") else new_values
        match = re.search(
            r"(?:Amount|Approved Request|Allocated Budget|Total Budget|Allocated): ([^|]+)",
            text or "",
        )
        return match.group(1).strip() if match else "—"

    def _refresh_activity(self, holder):

        for child in holder.winfo_children():
            child.destroy()

        choice = self._transparency_filter.get()
        tables = self.ACTIVITY_TABLES.get(choice)

        placeholders = ", ".join(["%s"] * len(tables))

        # The event or organization comes from the record the entry is about,
        # even after that record is deleted.
        allocation_event = (
            "SELECT COALESCE(ev.event_name, c.category_name) FROM allocations a "
            "LEFT JOIN events ev ON a.event_id=ev.event_id "
            "LEFT JOIN categories c ON a.category_id=c.category_id "
        )

        try:
            rows = self.query(
                f"""
                SELECT l.changed_at,
                       COALESCE(CASE l.table_name
                           WHEN 'Budgets' THEN (
                               SELECT COALESCE(ev.event_name, 'General Fund')
                               FROM budgets b
                               LEFT JOIN events ev ON b.event_id=ev.event_id
                               WHERE b.budget_id=l.record_id)
                           WHEN 'Allocations' THEN (
                               {allocation_event}
                               WHERE a.allocation_id=l.record_id)
                           WHEN 'Expenses' THEN (
                               {allocation_event}
                               JOIN expenses x ON x.allocation_id=a.allocation_id
                               WHERE x.expense_id=l.record_id)
                           WHEN 'Liquidations' THEN (
                               {allocation_event}
                               JOIN liquidations q ON q.allocation_id=a.allocation_id
                               WHERE q.liquidation_id=l.record_id)
                           WHEN 'Budget Requests' THEN (
                               SELECT COALESCE(ev.event_name, r.category_name)
                               FROM budget_requests r
                               LEFT JOIN events ev ON r.event_id=ev.event_id
                               WHERE r.budget_request_id=l.record_id)
                       END, l.label),
                       l.table_name, l.action, l.username,
                       l.old_values, l.new_values
                FROM audit_logs l
                WHERE l.table_name IN ({placeholders})
                ORDER BY l.changed_at DESC, l.log_id DESC
                LIMIT 40
                """,
                tuple(tables),
                True,
            )
        except Error as error:
            self.db_error(error)
            return

        table_rows = []

        for when, label, record, action, username, old_values, new_values in rows:
            table_rows.append(
                (
                    (
                        when.strftime("%b %d, %Y")
                        if hasattr(when, "strftime")
                        else str(when)
                    ),
                    self.shorten(label or "—", 28),
                    record,
                    action,
                    self.activity_amount(old_values, new_values, action),
                    self.shorten(username or "—", 20),
                )
            )

        self.data_table(
            holder,
            ["Date", "Event / Organization", "Record", "Action", "Amount", "By"],
            [3, 5, 3, 2, 3, 2],
            table_rows,
            empty_text="No activity recorded for this filter.",
            left_cols=(1,),
            bold_cols=(4,),
        )

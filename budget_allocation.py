"""Budget allocation screen: splitting the budget across events/organizations."""

import customtkinter as ctk
from database.connection import Error
from database.queries import TOTAL_ALLOCATED, TOTAL_BUDGET
from config.theme import (
    ROW_FILL,
    ROW_HOVER,
    BROWN,
    GOLD_TEXT,
    STATUS_GREEN,
    ROW_TEXT,
)


class BudgetAllocationView:
    def show_allocations(self):

        self.clear_content()
        self.reset_nav_state()
        self.set_active("allocations")

        can_edit = self.can_manage("allocations")

        def new_allocation():

            # A plan has one allocation (its event is fixed by the plan), so
            # only plans not yet allocated are offered, each with its balance.
            # To add more money to an allocated plan, use Edit on its row.
            open_plans = self.query(
                """
                SELECT b.budget_id, b.budget_year,
                       COALESCE(e.event_name, 'General Fund'),
                       b.total_budget - COALESCE((
                           SELECT SUM(a.allocated_amount) FROM allocations a
                           WHERE a.budget_id=b.budget_id
                       ), 0)
                FROM budgets b
                LEFT JOIN events e ON b.event_id=e.event_id
                WHERE NOT EXISTS (
                    SELECT 1 FROM allocations x WHERE x.budget_id=b.budget_id
                )
                ORDER BY b.budget_year DESC, 3
                """,
                fetch=True,
            )
            open_plans = [row for row in open_plans if float(row[3]) > 0]

            budget_options = [
                f"{row[0]} - {row[1]} - {row[2]} ({self.money(row[3])} left)"
                for row in open_plans
            ] or ["No budgets available"]

            def save_allocation(values):
                try:
                    if values["budget"] == "No budgets available":
                        return (
                            "Every budget plan already has an allocation. Create a new "
                            "plan, or use Edit on an allocation to change its amount."
                        )

                    budget_id = int(values["budget"].split(" - ")[0])
                    amount_value = self.parse_amount(values["amount"])
                    if amount_value <= 0:
                        return "Amount must be greater than zero."

                    budget_rows = self.query(
                        """
                        SELECT b.total_budget, b.event_id, e.event_name
                        FROM budgets b
                        LEFT JOIN events e ON b.event_id=e.event_id
                        WHERE b.budget_id=%s
                        """,
                        (budget_id,),
                        True,
                    )
                    if not budget_rows:
                        return (
                            "That budget plan was removed while this form was "
                            "open. Reopen Budget Allocation and choose another plan."
                        )

                    total = float(budget_rows[0][0])
                    plan_event_id = budget_rows[0][1]
                    plan_event_name = budget_rows[0][2]

                    # The plan already knows its Event / Organization, so the
                    # allocation simply follows the plan.
                    if plan_event_id is None:
                        return (
                            "This plan has no Event / Organization. Edit the plan "
                            "and set one first."
                        )
                    event_id = int(plan_event_id)
                    event_label = plan_event_name

                    existing = self.query(
                        """
                        SELECT allocation_id FROM allocations
                        WHERE budget_id=%s AND event_id=%s
                        """,
                        (budget_id, event_id),
                        True,
                    )
                    if existing:
                        return (
                            "That event is already allocated in this budget. "
                            "Edit the existing allocation instead."
                        )

                    if plan_event_id is not None and int(plan_event_id) != event_id:
                        return (
                            "This budget plan belongs to "
                            f"{plan_event_name}, so the allocation must be for "
                            "that same event."
                        )
                    allocated = self.get_total(
                        """
                        SELECT SUM(allocated_amount) FROM allocations
                        WHERE budget_id=%s
                        """,
                        (budget_id,),
                    )

                    if round(allocated + amount_value, 2) > total:
                        return (
                            "Allocation exceeds the plan. Only "
                            f"{self.money(max(total - allocated, 0))} is left "
                            "to allocate in this plan."
                        )

                    saved = self.query(
                        """
                        INSERT INTO allocations
                            (budget_id, event_id, allocated_amount)
                        VALUES (%s, %s, %s)
                        RETURNING allocation_id
                        """,
                        (budget_id, event_id, amount_value),
                        fetch=True,
                        commit=True,
                    )

                    if saved:

                        self.audit(
                            "Created",
                            "Allocations",
                            saved[0][0],
                            f"Allocation: {event_label}",
                            None,
                            {
                                "Budget Year": values["budget"].split(" - ")[1],
                                "Event / Organization": event_label,
                                "Allocated": self.money(amount_value),
                            },
                        )

                    return None

                except ValueError:
                    return "Enter a valid allocation amount."
                except Error as error:
                    if getattr(error, "pgcode", None) == "23505":
                        return (
                            "That event is already allocated in this budget. "
                            "Edit the existing allocation instead."
                        )
                    self.db_error(error)
                    return "Could not save your changes right now. Please try again."

            self.open_editor(
                "New Allocation",
                [
                    (
                        "budget",
                        "Budget Plan",
                        budget_options[0],
                        budget_options,
                        False,
                        "",
                        "The event is taken from the plan automatically.",
                    ),
                    (
                        "amount",
                        "Amount",
                        "",
                        None,
                        False,
                        "e.g., 50000.00",
                        "Amount in pesos; it cannot exceed what the plan has left.",
                    ),
                ],
                save_allocation,
                self.show_allocations,
            )

        self.page_header(
            "Budget Allocation",
            "Allocate the budget to specific events and organizations.",
            ("＋  New Allocation", new_allocation) if can_edit else None,
        )

        if not can_edit:
            self.view_only_notice()

        try:

            budgets = self.query(
                """
                SELECT b.budget_id, b.budget_year,
                       COALESCE(e.event_name, 'General Fund')
                FROM budgets b
                LEFT JOIN events e ON b.event_id=e.event_id
                ORDER BY b.budget_year DESC, 3
                """,
                fetch=True,
            )

            events = self.query(
                """
                SELECT event_id, event_name
                FROM events
                ORDER BY event_name
                """,
                fetch=True,
            )

            total_budget = self.get_total(TOTAL_BUDGET)

            total_allocated = self.get_total(TOTAL_ALLOCATED)

            distribution = self.query(
                """
                SELECT COALESCE(e.event_name, c.category_name, 'Unassigned'),
                       SUM(a.allocated_amount)
                FROM allocations a
                LEFT JOIN events e ON a.event_id=e.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                GROUP BY 1
                """,
                fetch=True,
            )

            allocation_rows = self.query(
                """
                SELECT a.allocation_id, b.budget_year,
                       COALESCE(e.event_name, c.category_name, 'Unassigned'),
                       a.allocated_amount, b.total_budget,
                       COALESCE((
                           SELECT SUM(x.amount) FROM expenses x
                           WHERE x.allocation_id=a.allocation_id
                       ), 0)

                FROM allocations a
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events e ON a.event_id=e.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                ORDER BY a.allocation_id DESC
                """,
                fetch=True,
            )

        except Error as error:
            self.db_error(error)
            return

        remaining = total_budget - total_allocated

        cards = self.card_row(3, "alloc_cards")

        self.info_card(
            cards, 0, "▣", "Total Budget", "#E8EEF6", BROWN, amount=total_budget
        )

        self.info_card(
            cards, 1, "✓", "Allocated", "#E8F5EC", STATUS_GREEN, amount=total_allocated
        )

        self.info_card(
            cards, 2, "◷", "Unallocated", "#FFF5D6", GOLD_TEXT, amount=remaining
        )

        lower = ctk.CTkFrame(self.content, fg_color="transparent")

        lower.pack(fill="x")

        lower.grid_columnconfigure(0, weight=2, uniform="alloc_lower")
        lower.grid_columnconfigure(1, weight=5, uniform="alloc_lower")

        dist_card = self.make_card(lower)

        dist_card.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

        self.card_heading(
            dist_card,
            "Allocation Distribution",
            "Share of the allocated funds",
        )

        slices = self.make_slices([(name, value) for name, value in distribution])

        used = min(total_allocated / total_budget * 100, 100) if total_budget > 0 else 0

        self.donut_chart(dist_card, slices, center_text=f"{used:.0f}%\nallocated").pack(
            pady=(4, 10)
        )

        self.chart_legend(dist_card, slices).pack(fill="x", padx=24, pady=(0, 18))

        list_card = self.make_card(lower)

        list_card.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)

        self.card_heading(
            list_card, "Allocation List", f"{len(allocation_rows)} allocation(s) saved"
        )

        ids = [row[0] for row in allocation_rows]

        table_rows = []

        for allocation_id, year, event, value, budget_total, spent in allocation_rows:

            value = float(value)
            spent = float(spent)
            left = value - spent

            if spent <= 0 and left > 0:
                status_text = "Available"
            elif left <= 0:
                status_text = "Fully Spent"
            elif left <= value * 0.1:
                status_text = "Low Balance"
            else:
                status_text = "Active"

            table_rows.append(
                (
                    self.shorten(event, 24),
                    self.money(value),
                    self.money(spent),
                    self.money(left),
                    status_text,
                )
            )

        def allocation_actions(frame, index):

            allocation_id = ids[index]

            self.small_button(
                frame,
                "View",
                ROW_FILL,
                ROW_HOVER,
                ROW_TEXT,
                lambda i=allocation_id: self.view_allocation(i),
                44,
            ).pack(side="left", padx=1)

            if can_edit:

                self.small_button(
                    frame,
                    "Edit",
                    ROW_FILL,
                    ROW_HOVER,
                    ROW_TEXT,
                    lambda i=allocation_id: self.edit_allocation(
                        i, self.show_allocations
                    ),
                    44,
                ).pack(side="left", padx=1)

                def remove(i=allocation_id):

                    if self.delete_allocation(i):
                        self.show_allocations()

                self.small_button(
                    frame, "Delete", ROW_FILL, ROW_HOVER, ROW_TEXT, remove, 48
                ).pack(side="left", padx=1)

        self.data_table(
            list_card,
            [
                "Event / Organization",
                "Allocated",
                "Spent",
                "Remaining",
                "Status",
                "Actions",
            ],
            [5, 2, 2, 2, 2, 5],
            table_rows,
            row_actions=allocation_actions,
            empty_text="No allocations yet.",
            left_cols=(0,),
            bold_cols=(0, 2),
        )

"""Expense records screen with filters, totals and export actions."""

from datetime import date
from datetime import timedelta
import customtkinter as ctk
from database.connection import Error
from database.queries import TOTAL_EXPENSES
from core import attachments
from config.theme import (
    ROW_FILL,
    ROW_HOVER,
    BROWN,
    GOLD_TEXT,
    OUTLINE,
    STATUS_GREEN,
    ROW_TEXT,
)


def _month_bounds(reference):
    """First day of the month containing ``reference``, and of the next month."""
    start = reference.replace(day=1)
    return start, (start + timedelta(days=32)).replace(day=1)


def _year_bounds(reference):
    """First day of the year containing ``reference``, and of the next year."""
    return date(reference.year, 1, 1), date(reference.year + 1, 1, 1)


class ExpensesView:
    def period_range(self, period):
        """First and last day of a reporting period, or None for all records.

        Besides the named periods, a custom range is written as
        "YYYY-MM-DD to YYYY-MM-DD".
        """

        today = date.today()

        if period == "This Month":
            start, end = _month_bounds(today)
            return start, end - timedelta(days=1)

        if period == "Last 30 Days":
            return today - timedelta(days=30), today

        if period == "This Year":
            start, end = _year_bounds(today)
            return start, end - timedelta(days=1)

        if " to " in period:
            first, last = period.split(" to ", 1)
            return date.fromisoformat(first), date.fromisoformat(last)

        return None

    def period_condition(self, period, column="e.expense_date"):

        bounds = self.period_range(period)

        if bounds is None:
            return None, []

        return f"{column} >= %s AND {column} <= %s", list(bounds)

    def show_expenses(
        self, date_filter="All Dates", event_filter="All Events", keyword=""
    ):

        self.clear_content()
        self.reset_nav_state()
        self.set_active("expenses")

        can_edit = self.can_manage("expenses")

        def add_expense():

            # Each allocation shows its year and what is still free to spend
            # (allocated - expenses - pending unlinked liquidations, the same
            # rule the save check uses). Allocations with nothing left go last.
            balance_rows = self.query(
                """
                SELECT a.allocation_id,
                       COALESCE(e.event_name, c.category_name, 'Unassigned'),
                       b.budget_year,
                       a.allocated_amount
                         - COALESCE((SELECT SUM(x.amount) FROM expenses x
                                     WHERE x.allocation_id=a.allocation_id), 0)
                         - COALESCE((SELECT SUM(l.amount) FROM liquidations l
                                     WHERE l.allocation_id=a.allocation_id
                                       AND l.status='Pending'
                                       AND l.expense_id IS NULL), 0)
                FROM allocations a
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events e ON a.event_id=e.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                """,
                fetch=True,
            )
            balance_rows = sorted(
                balance_rows,
                key=lambda r: (float(r[3]) <= 0, -int(r[2]), str(r[1]).lower()),
            )
            allocation_options = [
                f"{r[0]} - {r[1]} ({r[2]}, {self.money(r[3])} left)"
                for r in balance_rows
            ] or ["No allocations available"]

            def save_expense(values):
                try:
                    if (
                        not allocations
                        or values["allocation"] == "No allocations available"
                    ):
                        return "Create an allocation first."
                    if not values["allocation"]:
                        return "Select an allocation."

                    allocation_id = int(values["allocation"].split(" - ")[0])
                    details = values["description"].strip()
                    category = values["category"].strip()
                    amount_value = self.parse_amount(values["amount"])

                    if not details or amount_value <= 0:
                        return "Enter a description and a valid amount."

                    if len(details) > 255:
                        return "Keep the description to 255 characters or fewer."

                    if not category or len(category) > 100:
                        return "Enter a category of 100 characters or fewer."

                    try:
                        expense_date = date.fromisoformat(values["expense_date"])
                    except ValueError:
                        return "Enter the date as YYYY-MM-DD."

                    rows = self.query(
                        """
                        SELECT allocated_amount FROM allocations
                        WHERE allocation_id=%s
                    """,
                        (allocation_id,),
                        True,
                    )
                    if not rows:
                        return (
                            "That allocation was removed while this form was "
                            "open. Close it and choose another allocation."
                        )
                    allocated = float(rows[0][0])
                    spent = self.allocation_spent(allocation_id)
                    pending_liquidations = self.allocation_pending_liquidation_total(
                        allocation_id
                    )
                    if round(spent + pending_liquidations + amount_value, 2) > allocated:
                        return "Expense exceeds the available allocated balance."

                    saved = self.query(
                        """
                        INSERT INTO expenses
                        (allocation_id, description, expense_date, amount,
                         category)
                        VALUES (%s, %s, %s, %s, %s)
                        RETURNING expense_id
                    """,
                        (
                            allocation_id,
                            details,
                            expense_date,
                            amount_value,
                            category,
                        ),
                        fetch=True,
                        commit=True,
                    )

                    if saved:

                        self.audit(
                            "Created",
                            "Expenses",
                            saved[0][0],
                            f"Expense: {details}",
                            None,
                            {
                                "Date": expense_date,
                                "Event / Organization": values["allocation"]
                                .split(" - ", 1)[-1]
                                .rsplit(" (", 1)[0],
                                "Category": category,
                                "Description": details,
                                "Amount": self.money(amount_value),
                            },
                        )

                    return None

                except ValueError:
                    return "Enter a valid expense amount."
                except Error as error:
                    self.db_error(error)
                    return "Could not save your changes right now. Please try again."

            self.open_editor(
                "New Expense",
                [
                    (
                        "allocation",
                        "Allocation",
                        allocation_options[0],
                        allocation_options,
                        False,
                        "",
                        "The budget allocation this expense is charged to.",
                    ),
                    (
                        "expense_date",
                        "Date (YYYY-MM-DD)",
                        date.today().isoformat(),
                        None,
                        False,
                        "e.g., 2026-11-30",
                        "Date the expense was incurred.",
                    ),
                    (
                        "category",
                        "Category",
                        "",
                        None,
                        False,
                        "e.g., Office Supplies",
                        "Short category for this expense.",
                    ),
                    (
                        "description",
                        "Description",
                        "",
                        None,
                        False,
                        "e.g., Printer Ink and Paper",
                        "What the money was spent on (up to 255 characters).",
                    ),
                    (
                        "amount",
                        "Amount",
                        "",
                        None,
                        False,
                        "e.g., 3500.00",
                        "Amount in pesos, greater than zero.",
                    ),
                ],
                save_expense,
                self.show_expenses,
            )

        self.page_header(
            "Expense Records",
            "Track and manage all expenses. Use Docs on a record to attach a "
            "receipt, invoice or supporting file.",
            ("＋  Add Expense", add_expense) if can_edit else None,
        )

        if not can_edit:
            self.view_only_notice()

        today = date.today()

        try:

            allocations = self.query(
                """
                SELECT a.allocation_id,
                       COALESCE(e.event_name, c.category_name, 'Unassigned')
                FROM allocations a
                LEFT JOIN events e ON a.event_id=e.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                ORDER BY 2
            """,
                fetch=True,
            )

            event_names = [
                row[0]
                for row in self.query(
                    """
                    SELECT event_name
                    FROM events
                    ORDER BY event_name
                """,
                    fetch=True,
                )
            ]

            total_expenses = self.get_total(TOTAL_EXPENSES)

            month_start, month_end = _month_bounds(today)

            month_total = self.get_total(
                """
                SELECT SUM(amount)
                FROM expenses
                WHERE expense_date >= %s AND expense_date < %s
            """,
                (month_start, month_end),
            )

            last_rows = self.query(
                """
                SELECT expense_date, amount
                FROM expenses
                ORDER BY expense_date DESC, expense_id DESC
                LIMIT 1
            """,
                fetch=True,
            )

        except Error as error:
            self.db_error(error)
            return

        if last_rows:

            last_date = last_rows[0][0]

            last_text = (
                last_date.strftime("%b %d, %Y")
                if hasattr(last_date, "strftime")
                else str(last_date)
            )

            last_sub = self.money(last_rows[0][1])

        else:

            last_text = "No expenses yet"
            last_sub = None

        cards = self.card_row(3, "expense_cards")

        self.info_card(
            cards, 0, "▣", "Total Expenses", "#FFF5D6", GOLD_TEXT, amount=total_expenses
        )

        self.info_card(
            cards, 1, "▥", "This Month", "#E8F5EC", STATUS_GREEN, amount=month_total
        )

        self.info_card(
            cards,
            2,
            "▤",
            "Last Expense",
            "#E8EEF6",
            BROWN,
            text=last_text,
            subtitle=last_sub,
        )

        filter_card = self.make_card(self.content)
        filter_card.pack(fill="x", padx=5, pady=(0, 10))

        bar = ctk.CTkFrame(filter_card, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=14)

        date_box = self.make_combo(
            bar, ["All Dates", "This Month", "Last 30 Days", "This Year"], 160
        )

        date_box.set(date_filter)
        date_box.pack(side="left", padx=(0, 10))

        event_box = self.make_combo(bar, ["All Events"] + event_names, 220)

        event_box.set(event_filter)
        event_box.pack(side="left", padx=(0, 10))

        search_entry = self.make_entry(bar, 230)
        search_entry.configure(placeholder_text="Search description...")

        if keyword:
            search_entry.insert(0, keyword)

        search_entry.pack(side="left", padx=(0, 10))

        def apply_filters():

            self.show_expenses(
                date_box.get(), event_box.get(), search_entry.get().strip()
            )

        def reset_filters():

            self.show_expenses()

        search_entry.bind("<Return>", lambda event: apply_filters())

        self.make_button(bar, "Reset", reset_filters, OUTLINE, 90).pack(side="right")

        self.make_button(bar, "Search", apply_filters, OUTLINE, 110).pack(
            side="right", padx=(0, 8)
        )

        conditions = []
        params = []

        date_sql, date_params = self.period_condition(date_filter)

        if date_sql:
            conditions.append(date_sql)
            params.extend(date_params)

        if event_filter != "All Events":
            conditions.append("ev.event_name=%s")
            params.append(event_filter)

        if keyword:
            conditions.append("e.description LIKE %s")
            params.append(self.like_contains(keyword))

        where = "WHERE " + " AND ".join(conditions) if conditions else ""

        limit = 50

        try:

            rows = self.query(
                f"""
                SELECT e.expense_id, e.expense_date,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       e.description, e.amount, e.category
                FROM expenses e
                JOIN allocations a ON e.allocation_id=a.allocation_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE ({where[6:] if where else 'TRUE'} )
                ORDER BY e.expense_date DESC, e.expense_id DESC
                LIMIT {limit}
            """,
                tuple(params),
                True,
            )

            count_rows = self.query(
                f"""
                SELECT COUNT(*), COALESCE(SUM(e.amount), 0)
                FROM expenses e
                JOIN allocations a ON e.allocation_id=a.allocation_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE ({where[6:] if where else 'TRUE'} )
            """,
                tuple(params),
                True,
            )

        except Error as error:
            self.db_error(error)
            return

        match_count = int(count_rows[0][0])
        match_total = float(count_rows[0][1])

        table_card = self.make_card(self.content)
        table_card.pack(fill="x", padx=5, pady=(0, 10))

        subtitle = f"{match_count} record(s)  |  Total {self.money(match_total)}"

        if match_count > limit:
            subtitle += (
                f"  |  Showing the latest {limit}. Use the filters to narrow down."
            )

        self.card_heading(table_card, "Expense History", subtitle)

        ids = [row[0] for row in rows]
        # One query for the whole page instead of one COUNT per row.
        document_counts = attachments.counts("expense", ids)

        table_rows = []

        for expense_id, when, event, details, value, category in rows:

            display_date = (
                when.strftime("%b %d, %Y") if hasattr(when, "strftime") else str(when)
            )

            table_rows.append(
                (
                    display_date,
                    self.shorten(event, 22),
                    self.shorten(category or "—", 18),
                    self.shorten(details, 30),
                    self.money(value),
                )
            )

        def refresh():

            self.show_expenses(date_filter, event_filter, keyword)

        def expense_actions(frame, index):

            expense_id = ids[index]

            # Receipts stay attached to the record; the count shows at a glance
            # whether a document has been filed.
            docs = document_counts.get(expense_id, 0)

            self.small_button(
                frame,
                f"Docs ({docs})" if docs else "Docs",
                ROW_FILL,
                ROW_HOVER,
                ROW_TEXT,
                lambda i=expense_id: self.manage_attachments(
                    "expense", i, refresh, "Expense Receipts & Documents"
                ),
                62,
            ).pack(side="left", padx=2)

            if can_edit:

                self.small_button(
                    frame,
                    "Edit",
                    ROW_FILL,
                    ROW_HOVER,
                    ROW_TEXT,
                    lambda i=expense_id: self.edit_expense(i, refresh),
                    50,
                ).pack(side="left", padx=2)

                def remove(i=expense_id):

                    if self.delete_expense(i):
                        refresh()

                self.small_button(
                    frame, "Delete", ROW_FILL, ROW_HOVER, ROW_TEXT, remove, 54
                ).pack(side="left", padx=2)

        self.data_table(
            table_card,
            [
                "Date",
                "Event / Organization",
                "Category",
                "Description",
                "Amount",
                "Actions",
            ],
            [2, 4, 3, 4, 2, 4],
            table_rows,
            row_actions=expense_actions,
            empty_text="No expenses match your filters.",
            left_cols=(1, 3),
            bold_cols=(4,),
        )

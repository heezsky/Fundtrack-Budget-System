"""Record tables plus the read-only detail views for each record type."""

from tkinter import messagebox
from tkinter import ttk
import customtkinter as ctk
import time
import tkinter as tk
from database.connection import Error
from config.theme import (
    FONT,
    ACCENT_TEXT,
    BORDER,
    CARD,
    DANGER,
    DARK,
    LIGHT,
    MUTED,
    OUTLINE,
    ROW_ALT,
    YELLOW,
)


def _spent_for_allocation(allocation_id):
    """Scalar ledger totals avoid cross-joining expenses and liquidation rows."""
    return (
        "COALESCE((SELECT SUM(e.amount) FROM expenses e "
        "WHERE e.allocation_id=" + allocation_id + "), 0)"
    )


class RecordsMixin:
    def current_role(self):

        # The role this account has right now, not the one cached at login.
        # An admin can change or remove another account while that account is
        # still signed in, and the login snapshot would keep granting the old
        # rights. A lost connection keeps the cached role, because the write
        # that follows would fail with the same connection anyway.

        if self.user_id is None:
            return None

        try:

            rows = self.query(
                "SELECT role FROM users WHERE user_id=%s AND is_active",
                (self.user_id,),
                True,
            )

        except Error:
            return self.role

        if not rows:
            return None

        self.role = rows[0][0]

        return self.role

    def current_username(self):

        # The name to write on an audit row, read at action time so a renamed
        # account is recorded under its current name.

        if self.user_id is None:
            return ""

        rows = self.query(
            "SELECT username FROM users WHERE user_id=%s", (self.user_id,), True
        )

        return rows[0][0] if rows else ""

    def is_admin(self):

        # Two administrator levels exist: "Admin" (Full Admin) and
        # "Restricted Admin". Both may manage the system's records; only a
        # Full Admin may disable or delete user accounts.

        return self.current_role() in ("Admin", "Restricted Admin")

    def can_disable_accounts(self):

        # Full Admin only. Checked before every disable/delete action, not
        # only when deciding whether to draw the button.

        return self.current_role() == "Admin"

    def can_manage(self, area):

        # Admin and Restricted Admin: everything.
        # Staff: expenses.
        # Student: view only.

        role = self.current_role()

        if role in ("Admin", "Restricted Admin"):
            return True

        if role == "Staff":
            return area == "expenses"

        return False

    def can_create_budget_plan(self):

        # Admin and Restricted Admin (everything) and Staff (new plans only).
        # Staff still cannot edit, delete, approve or reject a plan: those
        # actions keep using can_manage("budget"), which stays false for Staff.

        return self.can_manage("budget") or self.current_role() == "Staff"

    def view_only_notice(self):

        card = self.make_card(self.content)
        card.pack(fill="x", padx=5, pady=(0, 10))

        ctk.CTkLabel(
            card,
            text=f"View only  |  Your {self.role} account can see "
            "this page but cannot add, edit, or delete records.",
            font=(FONT, 14),
            text_color=MUTED,
            wraplength=700,
            justify="left",
        ).pack(anchor="w", padx=20, pady=16)

    def view_allocation(self, allocation_id):

        try:

            rows = self.query(
                """
                SELECT b.budget_year,
                       b.total_budget,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       a.allocated_amount,
                       """ + _spent_for_allocation("a.allocation_id") + """
                FROM allocations a
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE a.allocation_id=%s
                GROUP BY a.allocation_id,
                         b.budget_year,
                         b.total_budget,
                         ev.event_name,
                         c.category_name,
                         a.allocated_amount
            """,
                (allocation_id,),
                True,
            )

        except Error as error:
            self.db_error(error)
            return

        if not rows:
            return

        year, budget_total, event, allocated, spent = rows[0]

        allocated = float(allocated)
        spent = float(spent)
        budget_total = float(budget_total)

        share = allocated / budget_total * 100 if budget_total > 0 else 0

        messagebox.showinfo(
            f"Allocation: {event}",
            "\n".join(
                [
                    f"Budget Year:  {year}",
                    f"Event / Organization:  {event}",
                    "",
                    f"Allocated:  {self.money(allocated)}",
                    f"Share of the {year} budget:  {share:.1f}%",
                    f"Spent:  {self.money(spent)}",
                    f"Remaining:  {self.money(allocated - spent)}",
                ]
            ),
        )

    def view_expense(self, expense_id):

        try:

            rows = self.query(
                """
                SELECT e.expense_date,
                       e.description,
                       e.amount,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       b.budget_year,
                       a.allocation_id,
                       a.allocated_amount
                FROM expenses e
                JOIN allocations a ON e.allocation_id=a.allocation_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                JOIN budgets b ON a.budget_id=b.budget_id
                WHERE e.expense_id=%s
            """,
                (expense_id,),
                True,
            )

            if not rows:
                return

            when, details, value, event, year, allocation_id, allocated = rows[0]

            spent = self.get_total(
                """
                SELECT SUM(amount)
                FROM expenses
                WHERE allocation_id=%s
            """,
                (allocation_id,),
            )

        except Error as error:
            self.db_error(error)
            return

        display_date = (
            when.strftime("%B %d, %Y") if hasattr(when, "strftime") else str(when)
        )

        messagebox.showinfo(
            "Expense Details",
            "\n".join(
                [
                    f"Date:  {display_date}",
                    f"Description:  {details}",
                    f"Amount:  {self.money(value)}",
                    "",
                    f"Event / Organization:  {event}",
                    f"Budget Year:  {year}",
                    f"Event allocation:  {self.money(allocated)}",
                    f"Spent so far:  {self.money(spent)}",
                    f"Left in allocation:  {self.money(float(allocated) - spent)}",
                ]
            ),
        )

    def add_row_actions(self, tree, edit, delete, refresh, noun):

        # Edit / Delete buttons under a table.
        # The first column of every table is the record ID.

        bar = ctk.CTkFrame(self.content, fg_color="transparent")

        bar.pack(fill="x", padx=5, pady=(0, 10))

        def selected_id():

            selection = tree.selection()

            if not selection:

                messagebox.showinfo(
                    "Select a Record", f"Click a {noun} in the table first."
                )

                return None

            values = tree.item(selection[0], "values")

            if not values or not str(values[0]).isdigit():

                messagebox.showinfo("No Record", "There is no record to select.")

                return None

            return int(values[0])

        def do_edit():

            item_id = selected_id()

            if item_id is not None:
                edit(item_id, refresh)

        def do_delete():

            item_id = selected_id()

            if item_id is not None and delete(item_id):
                refresh()

        self.make_button(bar, "Delete Selected", do_delete, DANGER, 150).pack(
            side="right", padx=(8, 0)
        )

        self.make_button(bar, "Edit Selected", do_edit, OUTLINE, 150).pack(side="right")

    def make_table(self, parent, columns, rows):

        style = ttk.Style()

        style.theme_use("clam")
        self.theme_scrollbars()

        # Remove the default border around the table area

        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        style.configure(
            "Treeview",
            background=CARD,
            foreground=DARK,
            rowheight=36,
            fieldbackground=CARD,
            font=(FONT, 12),
            borderwidth=0,
            relief="flat",
        )

        style.configure(
            "Treeview.Heading",
            background=LIGHT,
            foreground=MUTED,
            font=(FONT, 11, "bold"),
            padding=10,
            borderwidth=0,
            relief="flat",
        )

        style.map(
            "Treeview",
            background=[("selected", YELLOW)],
            foreground=[("selected", ACCENT_TEXT)],
        )

        style.map(
            "Treeview.Heading",
            background=[("active", BORDER), ("pressed", BORDER)],
            foreground=[("active", DARK), ("pressed", DARK)],
        )

        table_frame = ctk.CTkFrame(
            parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=BORDER
        )

        table_frame.pack(fill="both", expand=True, padx=5, pady=(6, 10))

        inner = tk.Frame(table_frame, bg=CARD)

        inner.pack(fill="both", expand=True, padx=10, pady=10)

        tree = ttk.Treeview(
            inner, columns=columns, show="headings", height=min(max(len(rows), 4), 10)
        )

        # Zebra rows

        tree.tag_configure("odd", background=CARD)
        tree.tag_configure("even", background=ROW_ALT)

        # Hover highlight for rows

        tree.tag_configure("hover", background=YELLOW)

        for column in columns:

            tree.heading(column, text=str(column).upper(), anchor="w")

            tree.column(column, width=150, minwidth=90, stretch=True, anchor="w")

        scrollbar_y = ttk.Scrollbar(inner, orient="vertical", command=tree.yview)

        scrollbar_x = ttk.Scrollbar(inner, orient="horizontal", command=tree.xview)

        tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        # Pack scrollbars first so they are not squeezed out

        scrollbar_x.pack(side="bottom", fill="x")

        scrollbar_y.pack(side="right", fill="y")

        tree.pack(side="left", fill="both", expand=True)

        # Animation: row highlight fades in under the mouse

        hover_state = {"row": None, "tags": (), "job": None}

        def fade_hover(start, end, duration=0.16):

            if hover_state["job"] is not None:
                try:
                    self.root.after_cancel(hover_state["job"])
                except (tk.TclError, ValueError):
                    pass

            started = time.perf_counter()

            def tick():

                try:

                    if not tree.winfo_exists():
                        return

                    progress = min((time.perf_counter() - started) / duration, 1.0)

                    tree.tag_configure(
                        "hover",
                        background=self.blend(start, end, self.ease_out(progress)),
                    )

                    if progress < 1.0:
                        hover_state["job"] = self.root.after(12, tick)
                    else:
                        hover_state["job"] = None

                except tk.TclError:
                    return

            tick()

        def clear_hover():

            row = hover_state["row"]

            if row is not None:

                try:
                    tree.item(row, tags=hover_state["tags"])
                except tk.TclError:
                    pass

            hover_state["row"] = None
            hover_state["tags"] = ()

        def on_motion(event):

            try:

                row = tree.identify_row(event.y)

                if row == hover_state["row"]:
                    return

                clear_hover()

                if row:

                    tags = tree.item(row, "tags")

                    hover_state["row"] = row
                    hover_state["tags"] = tags

                    base = ROW_ALT if "even" in tags else CARD

                    tree.item(row, tags=("hover",))

                    fade_hover(base, YELLOW)

            except tk.TclError:
                return

        tree.bind("<Motion>", on_motion)
        tree.bind("<Leave>", lambda event: clear_hover())

        # Rows are inserted all at once (the page reveal handles the
        # animation, so the table never jumps around)

        data_rows = list(rows)

        if not data_rows:

            tree.insert("", "end", values=("No records found",))

        else:

            for index, values in enumerate(data_rows):

                tree.insert(
                    "", "end", values=values, tags=("even" if index % 2 else "odd",)
                )

        return tree

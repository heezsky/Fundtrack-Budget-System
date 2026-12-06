"""Reports screen with period selection plus PDF and Excel export."""

from datetime import date
from datetime import datetime
from tkinter import filedialog
from tkinter import messagebox
import customtkinter as ctk
from database.connection import Error
from core.exporting import write_pdf, write_xlsx
from config.theme import (
    ACCENT_TEXT,
    CHART_COLORS,
    FONT,
    ACCENT_SOFT,
    BORDER,
    BROWN,
    CARD,
    DARK,
    MUTED,
    OUTLINE,
    PRIMARY,
    RED,
)


class ReportsView:
    def budget_scope(self, period):
        """SQL limiting budget plans ``b`` to the ones a period touches.

        That is every plan whose fiscal year falls in the period, plus any
        other plan that has an expense dated inside it.
        """

        bounds = self.period_range(period)

        if bounds is None:
            return "TRUE", []

        start, end = bounds

        return (
            "(b.budget_year BETWEEN %s AND %s OR EXISTS ("
            "SELECT 1 FROM allocations sa "
            "JOIN expenses se ON se.allocation_id=sa.allocation_id "
            "WHERE sa.budget_id=b.budget_id "
            "AND se.expense_date BETWEEN %s AND %s))",
            [start.year, end.year, start, end],
        )

    def spent_filters(self, period):
        """Expense filters: dated in the period, and dated up to its end."""

        bounds = self.period_range(period)

        if bounds is None:
            return ("TRUE", []), ("TRUE", [])

        start, end = bounds

        return (
            ("e.expense_date BETWEEN %s AND %s", [start, end]),
            ("e.expense_date <= %s", [end]),
        )

    def report_event_rows(self, period):
        """(event, allocated, spent in the period, balance at the period's end)."""

        scope, scope_params = self.budget_scope(period)
        (within, within_params), (upto, upto_params) = self.spent_filters(period)

        rows = self.query(
            f"""
            SELECT COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                   a.allocated_amount,
                   COALESCE((SELECT SUM(e.amount) FROM expenses e
                             WHERE e.allocation_id=a.allocation_id AND {within}), 0),
                   COALESCE((SELECT SUM(e.amount) FROM expenses e
                             WHERE e.allocation_id=a.allocation_id AND {upto}), 0)
            FROM allocations a
            LEFT JOIN events ev ON a.event_id=ev.event_id
            LEFT JOIN categories c ON a.category_id=c.category_id
            JOIN budgets b ON a.budget_id=b.budget_id
            WHERE {scope}
            """,
            tuple(within_params + upto_params + scope_params),
            True,
        )

        totals = {}
        for name, allocated, spent, to_date in rows:
            entry = totals.setdefault(name, [0.0, 0.0, 0.0])
            entry[0] += float(allocated)
            entry[1] += float(spent)
            entry[2] += float(allocated) - float(to_date)

        result = [(name, *values) for name, values in totals.items()]
        result.sort(key=lambda item: -item[1])
        return result

    def report_totals(self, period):
        """(Total Budget, Total Expenses, Remaining) for a period.

        Remaining is the allocated budget less every expense dated up to the
        end of the period, so it is the real balance on that date.
        """

        scope, scope_params = self.budget_scope(period)
        budget = self.get_total(
            f"SELECT SUM(b.total_budget) FROM budgets b WHERE {scope}",
            tuple(scope_params),
        )
        events = self.report_event_rows(period)

        return (
            round(budget, 2),
            round(sum(row[2] for row in events), 2),
            round(sum(row[3] for row in events), 2),
        )

    def build_report(self, report_type, period):

        scope, scope_params = self.budget_scope(period)
        (within, within_params), (upto, upto_params) = self.spent_filters(period)

        if report_type == "Budget Report":

            spent_sql = """
                COALESCE((
                    SELECT SUM(e.amount)
                    FROM expenses e
                    JOIN allocations a2 ON e.allocation_id=a2.allocation_id
                    WHERE a2.budget_id=b.budget_id AND {}
                ), 0)
            """

            rows = self.query(
                f"""
                SELECT b.budget_year,
                       COALESCE(ev.event_name, 'General Fund'),
                       b.total_budget,
                       COALESCE((
                           SELECT SUM(a1.allocated_amount)
                           FROM allocations a1
                           WHERE a1.budget_id=b.budget_id
                       ), 0),
                       {spent_sql.format(within)},
                       {spent_sql.format(upto)},
                       COALESCE(fs.name, '—')
                FROM budgets b
                LEFT JOIN events ev ON b.event_id=ev.event_id
                LEFT JOIN funding_sources fs
                    ON b.funding_source_id=fs.funding_source_id
                WHERE {scope}
                ORDER BY b.budget_year DESC, 2
            """,
                tuple(within_params + upto_params + scope_params),
                True,
            )

            data = [
                (
                    str(year),
                    event,
                    float(total),
                    float(allocated),
                    float(total) - float(allocated),
                    float(spent),
                    float(allocated) - float(to_date),
                    funding_name,
                )
                for year, event, total, allocated, spent, to_date, funding_name in rows
            ]

            return (
                [
                    "Fiscal Year",
                    "Event / Organization",
                    "Total Budget",
                    "Allocated",
                    "Unallocated",
                    "Expenses",
                    "Remaining",
                    "Funding Source",
                ],
                data,
                {2, 3, 4, 5, 6},
            )

        if report_type == "Expense Report":

            rows = self.query(
                f"""
                SELECT e.expense_date,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       e.category, e.description, e.amount
                FROM expenses e
                JOIN allocations a ON e.allocation_id=a.allocation_id
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE {within}
                ORDER BY e.expense_date DESC, e.expense_id DESC
            """,
                tuple(within_params),
                True,
            )

            data = [
                (
                    (
                        when.strftime("%b %d, %Y")
                        if hasattr(when, "strftime")
                        else str(when)
                    ),
                    event,
                    category or "—",
                    details,
                    float(value),
                )
                for when, event, category, details, value in rows
            ]

            return (
                ["Date", "Event / Organization", "Category", "Description", "Amount"],
                data,
                {4},
            )

        if report_type == "Event Report":

            return (
                ["Event / Organization", "Allocated", "Expenses", "Remaining"],
                self.report_event_rows(period),
                {1, 2, 3},
            )

        budget, spent, remaining = self.report_totals(period)
        allocated = sum(row[1] for row in self.report_event_rows(period))
        utilization = ((allocated - remaining) / budget * 100) if budget > 0 else 0

        data = [
            ("Total Budget", budget),
            ("Allocated Funds", allocated),
            ("Unallocated Funds", budget - allocated),
            ("Total Expenses", spent),
            ("Remaining Balance", remaining),
            ("Budget Utilization", f"{utilization:.1f}%"),
        ]

        return (["Item", "Amount"], data, {1})

    def show_reports(self):

        self.clear_content()
        self.set_active("reports")

        self.page_header(
            "Reports", "View and generate reports for budget and expenses."
        )

        report_types = [
            ("Financial Summary", "", "Budget, expenses and remaining."),
            ("Expense Report", "", "Detailed expense list."),
            ("Budget Report", "", "Per budget year overview."),
            ("Event Report", "", "Allocated vs spent per event / organization."),
        ]

        state = {"report": None}

        can_export = self.is_admin() or self.current_role() == "Staff"

        type_cards = {}

        cards_row = self.card_row(4, "report_types")

        def select_type(name):

            type_box.set(name)
            refresh_report()

        for col, (name, icon, caption) in enumerate(report_types):

            card = ctk.CTkFrame(
                cards_row,
                fg_color=CARD,
                corner_radius=12,
                border_width=1,
                border_color=BORDER,
                height=104,
            )

            card.grid(row=0, column=col, sticky="nsew", padx=5)
            card.pack_propagate(False)

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.place(relx=0.5, rely=0.5, anchor="center")

            icon_label = None
            if icon:
                icon_label = ctk.CTkLabel(
                    inner, text=icon, font=(FONT, 28, "bold"), text_color=DARK
                )
                icon_label.pack()

            title_label = ctk.CTkLabel(
                inner, text=name, font=(FONT, 15, "bold"), text_color=BROWN
            )

            title_label.pack(pady=(2, 0))

            caption_label = ctk.CTkLabel(
                inner, text=caption, font=(FONT, 12), text_color=MUTED
            )

            caption_label.pack()

            for widget in (card, inner, title_label, caption_label):

                try:
                    widget.configure(cursor="hand2")
                except Exception:
                    pass

                widget.bind("<Button-1>", lambda event, n=name: select_type(n), add="+")

            type_cards[name] = card

        totals_row = ctk.CTkFrame(self.content, fg_color="transparent")
        totals_row.pack(fill="x", pady=(0, 2))

        for column in range(3):
            totals_row.grid_columnconfigure(column, weight=1, uniform="report_totals")

        lower = ctk.CTkFrame(self.content, fg_color="transparent")
        lower.pack(fill="x")

        lower.grid_columnconfigure(0, weight=2, uniform="report_lower")
        lower.grid_columnconfigure(1, weight=3, uniform="report_lower")

        generate_card = self.make_card(lower)

        generate_card.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

        self.card_heading(generate_card, "Generate Report")

        ctk.CTkFrame(generate_card, height=1, fg_color=BORDER).pack(
            fill="x", padx=18, pady=(0, 8)
        )

        self.make_field_label(generate_card, "Select Report Type").pack(
            anchor="w", padx=18, pady=(6, 3)
        )

        type_box = self.make_combo(
            generate_card, [name for name, _, _ in report_types], 260
        )

        type_box.set("Financial Summary")
        type_box.pack(fill="x", padx=18)

        self.make_field_label(generate_card, "Select Period").pack(
            anchor="w", padx=18, pady=(12, 3)
        )

        period_box = self.make_combo(
            generate_card,
            ["All Time", "This Year", "This Month", "Last 30 Days", "Custom Range"],
            260,
        )

        period_box.set("All Time")
        period_box.pack(fill="x", padx=18)

        range_box = ctk.CTkFrame(generate_card, fg_color="transparent")
        range_box.grid_columnconfigure((0, 1), weight=1, uniform="report_range")

        self.make_field_label(range_box, "From (YYYY-MM-DD)").grid(
            row=0, column=0, sticky="w"
        )
        self.make_field_label(range_box, "To (YYYY-MM-DD)").grid(
            row=0, column=1, sticky="w", padx=(8, 0)
        )

        from_entry = self.make_entry(range_box, 120)
        from_entry.insert(0, date(date.today().year, 1, 1).isoformat())
        from_entry.grid(row=1, column=0, sticky="ew", pady=(3, 0))

        to_entry = self.make_entry(range_box, 120)
        to_entry.insert(0, date.today().isoformat())
        to_entry.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(3, 0))

        self.make_button(
            range_box, "Apply", lambda: refresh_report(), OUTLINE, 100
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        range_error = ctk.CTkLabel(
            generate_card,
            text="",
            font=(FONT, 12),
            text_color=RED,
            wraplength=250,
            justify="left",
            height=0,
        )
        range_error.pack(anchor="w", padx=18)

        period_note = ctk.CTkLabel(
            generate_card,
            text="Expenses are those dated in the period. Remaining is the "
            "allocated budget less all expenses up to the period's end.",
            font=(FONT, 12),
            text_color=MUTED,
            wraplength=250,
            justify="left",
        )
        period_note.pack(anchor="w", padx=18, pady=(10, 0))

        def selected_period():
            """The chosen period, or None when a custom range is not valid."""

            if period_box.get() != "Custom Range":
                return period_box.get()

            try:
                first = date.fromisoformat(from_entry.get().strip())
                last = date.fromisoformat(to_entry.get().strip())
            except ValueError:
                range_error.configure(text="Enter both dates as YYYY-MM-DD.")
                return None

            if first > last:
                range_error.configure(text="The From date must not be after the To date.")
                return None

            return f"{first.isoformat()} to {last.isoformat()}"

        def save_report(extension):

            if not (self.is_admin() or self.current_role() == "Staff"):
                messagebox.showerror(
                    "Not Allowed", "Only Admin and Staff accounts can export reports."
                )
                return

            # Rebuilt now, so the file holds the current saved records.
            refresh_report()
            report = state.get("report")

            if not report:
                messagebox.showerror("Check the Dates", "Fix the date range first.")
                return

            report_type, period, columns, rows, money_cols = report

            is_pdf = extension == ".pdf"

            path = filedialog.asksaveasfilename(
                parent=self.root,
                title="Generate PDF" if is_pdf else "Export to Excel",
                defaultextension=extension,
                initialfile=(
                    f"FundTrack_{report_type.replace(' ', '_')}_"
                    f"{date.today().isoformat()}{extension}"
                ),
                filetypes=(
                    [("PDF file", "*.pdf")]
                    if is_pdf
                    else [("Excel workbook", "*.xlsx")]
                ),
            )

            if not path:
                return

            # Money columns are formatted here, so the PDF and the workbook
            # show exactly what the preview shows.
            formatted = []
            for row in rows:
                formatted.append(
                    [
                        (
                            self.money(value)
                            if col in money_cols
                            and isinstance(value, (int, float))
                            else value
                        )
                        for col, value in enumerate(row)
                    ]
                )

            budget, spent, remaining = self.report_totals(period)
            summary = [
                ("Total Budget", self.money(budget)),
                ("Total Expenses", self.money(spent)),
                ("Remaining", self.money(remaining)),
            ]

            subtitle = (
                f"{period}  |  Generated "
                f"{datetime.now().strftime('%b %d, %Y %I:%M %p')}"
            )

            try:

                if is_pdf:
                    write_pdf(
                        path,
                        f"FundTrack | {report_type}",
                        subtitle,
                        list(columns),
                        formatted,
                        summary=summary,
                    )
                else:
                    write_xlsx(
                        path,
                        f"FundTrack | {report_type}",
                        subtitle,
                        list(columns),
                        formatted,
                        summary=summary,
                    )

            except OSError as error:

                messagebox.showerror("Save Failed", str(error))

                return

            messagebox.showinfo("Report Saved", f"{report_type} was saved to:\n{path}")

        export_row = ctk.CTkFrame(generate_card, fg_color="transparent")
        export_row.pack(pady=(16, 20))

        if can_export:
            self.make_button(
                export_row,
                "Generate PDF",
                lambda: save_report(".pdf"),
                OUTLINE,
                140,
            ).pack(side="left", padx=(0, 8))

            self.make_button(
                export_row,
                "Export Excel",
                lambda: save_report(".xlsx"),
                OUTLINE,
                140,
            ).pack(side="left")
        else:
            ctk.CTkLabel(
                export_row,
                text="Exporting is available to Admin and Staff accounts.",
                font=(FONT, 12),
                text_color=MUTED,
                wraplength=250,
            ).pack()

        preview_card = self.make_card(lower)

        preview_card.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)

        self.card_heading(preview_card, "Report Preview")

        ctk.CTkLabel(
            preview_card,
            text="Allocated vs Expenses",
            font=(FONT, 15, "bold"),
            text_color=BROWN,
        ).pack()

        key = ctk.CTkFrame(preview_card, fg_color="transparent")
        key.pack(pady=(2, 0))

        for color, text in ((CHART_COLORS[2], "Allocated"), (PRIMARY, "Expenses")):

            ctk.CTkLabel(key, text="●", font=(FONT, 16), text_color=color).pack(
                side="left", padx=(8, 2)
            )

            ctk.CTkLabel(key, text=text, font=(FONT, 12), text_color=DARK).pack(
                side="left"
            )

        chart_holder = ctk.CTkFrame(preview_card, fg_color="transparent", height=250)

        chart_holder.pack(fill="x", padx=14, pady=(4, 14))

        data_card = self.make_card(self.content)
        data_card.pack(fill="x", padx=5, pady=(5, 10))

        data_title = ctk.CTkLabel(
            data_card, text="Report Data", font=(FONT, 17, "bold"), text_color=ACCENT_TEXT
        )

        data_title.pack(anchor="w", padx=18, pady=(18, 2))

        data_note = ctk.CTkLabel(
            data_card, text="", font=(FONT, 12), text_color=MUTED
        )

        data_note.pack(anchor="w", padx=18, pady=(0, 8))

        data_holder = ctk.CTkFrame(data_card, fg_color="transparent")
        data_holder.pack(fill="x")

        display_limit = 100

        def refresh_report(choice=None):

            report_type = type_box.get()
            range_error.configure(text="")

            if period_box.get() == "Custom Range":
                range_box.pack(fill="x", padx=18, pady=(10, 0), before=range_error)
            else:
                range_box.pack_forget()

            period = selected_period()

            if period is None:
                state["report"] = None
                return

            for name, card in type_cards.items():

                selected = name == report_type

                card.configure(
                    border_color=PRIMARY if selected else BORDER,
                    border_width=2 if selected else 1,
                    fg_color=ACCENT_SOFT if selected else CARD,
                )

            try:

                columns, rows, money_cols = self.build_report(report_type, period)

                chart_rows = [row[:3] for row in self.report_event_rows(period)]

                budget, spent, remaining = self.report_totals(period)

            except Error as error:
                self.db_error(error)
                return

            state["report"] = (report_type, period, columns, rows, money_cols)

            for child in totals_row.winfo_children():
                child.destroy()

            for column, (title, amount, color) in enumerate(
                (
                    ("Total Budget", budget, DARK),
                    ("Total Expenses", spent, DARK),
                    ("Remaining", remaining, DARK),
                )
            ):
                self.info_card(
                    totals_row, column, "", title, CARD, color, amount=amount
                )

            for child in chart_holder.winfo_children():
                child.destroy()

            self.bar_chart(chart_holder, chart_rows[:6])

            for child in data_holder.winfo_children():
                child.destroy()

            data_title.configure(text=f"{report_type}  |  {period}")

            note = f"{len(rows)} row(s)"

            if len(rows) > display_limit:
                note += (
                    f"  |  Showing the first {display_limit}. "
                    "The saved file contains everything."
                )

            data_note.configure(text=note)

            display = []

            for row in rows[:display_limit]:

                display.append(
                    tuple(
                        (
                            self.money(value)
                            if col in money_cols and isinstance(value, float)
                            else value
                        )
                        for col, value in enumerate(row)
                    )
                )

            self.data_table(
                data_holder,
                columns,
                [1] * len(columns),
                display,
                empty_text="No data for this report and period.",
                bold_cols=(0,),
            )

        type_box.configure(command=refresh_report)
        period_box.configure(command=refresh_report)

        refresh_report()

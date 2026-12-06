"""Edit and delete dialogs for budgets, allocations, expenses and users."""

from datetime import date
import os
from tkinter import messagebox, filedialog
import customtkinter as ctk
import tkinter as tk
from PIL import Image
from database.connection import Error
from config.theme import FONT, BG, BORDER, BROWN, MUTED, OUTLINE, RED, SOLID
from core import attachments
from core.security import (
    clean_email,
    clean_school_id,
    clean_username,
    hash_password,
    password_problem,
    verify_password,
)

#: The "no source declared" choice, matching Budget Planning's option.
NO_FUNDING_SOURCE = "No funding source set"


class DialogsMixin:
    def open_editor(
        self,
        title,
        fields,
        save,
        refresh,
        save_text="Save",
        success_message="Information saved successfully.",
        intro=None,
        file_attachments=False,
        parent=None,
    ):

        # Shared, responsive editor used by forms throughout the dashboard.
        # fields: (key, label, initial value, dropdown options or None,
        #          hide text True/False, placeholder="", helper="",
        #          block_spaces=False)
        # save(values) returns an error message, or None when saved.

        window_parent = parent or self.root
        popup = ctk.CTkToplevel(window_parent)
        popup.title(title)
        popup.configure(fg_color=BG)
        popup.transient(window_parent)

        def close_editor():
            try:
                if popup.grab_current() is popup:
                    popup.grab_release()
            except tk.TclError:
                pass
            if popup.winfo_exists():
                popup.destroy()
            if parent is not None:
                try:
                    if parent.winfo_exists():
                        parent.lift()
                        parent.focus_force()
                except tk.TclError:
                    pass

        popup.protocol("WM_DELETE_WINDOW", close_editor)
        popup.bind("<Escape>", lambda event: close_editor())

        # Size the editor against the actual display instead of using a fixed,
        # narrow 420px window. Multi-field forms use two columns on desktop;
        # smaller displays fall back to one column and scrolling when needed.
        try:
            scaling = ctk.ScalingTracker.get_window_scaling(popup)
        except Exception:
            scaling = 1.0
        scaling = max(float(scaling or 1.0), 0.5)

        screen_width = int(popup.winfo_screenwidth() / scaling)
        screen_height = int(popup.winfo_screenheight() / scaling)
        width = min(900, max(420, screen_width - 60))
        columns = 2 if len(fields) >= 5 and width >= 700 else 1
        rows = (len(fields) + columns - 1) // columns

        header_height = 100 + (54 if intro else 0)
        row_height = 94 if columns == 2 else 88
        footer_height = 78
        attachment_height = 92 if file_attachments else 0
        estimated_height = header_height + rows * row_height + footer_height + attachment_height + 36
        max_height = max(360, screen_height - 80)
        height = min(estimated_height, max_height)
        scrolls = estimated_height > max_height

        if parent is not None:
            try:
                parent.update_idletasks()
                parent_x = parent.winfo_rootx()
                parent_y = parent.winfo_rooty()
                parent_width = parent.winfo_width()
                parent_height = parent.winfo_height()
                x = parent_x + max(0, (parent_width - width) // 2)
                y = parent_y + max(0, (parent_height - height) // 2)
            except tk.TclError:
                x = max(0, (screen_width - width) // 2)
                y = max(0, (screen_height - height) // 2)
        else:
            x = max(0, (screen_width - width) // 2)
            y = max(0, (screen_height - height) // 2)
        x = min(max(0, x), max(0, int(popup.winfo_screenwidth()) - width))
        y = min(max(0, y), max(0, int(popup.winfo_screenheight()) - height))
        popup.geometry(f"{width}x{height}+{x}+{y}")
        popup.minsize(min(width, 520), min(height, 360))
        popup.resizable(True, True)

        def take_focus():
            try:
                popup.lift()
                popup.focus_force()
                if parent is not None:
                    popup.grab_set()
            except tk.TclError:
                pass

        popup.after(80, take_focus)

        card = self.make_card(popup)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(
            card, text=title, font=(FONT, 18, "bold"), text_color=BROWN
        ).pack(anchor="w", padx=22, pady=(16, 6))

        ctk.CTkFrame(card, height=1, fg_color=BORDER).pack(
            fill="x", padx=22, pady=(0, 8)
        )

        if intro:
            ctk.CTkLabel(
                card,
                text=intro,
                font=(FONT, 13),
                text_color=BROWN,
                wraplength=max(300, width - 100),
                justify="left",
            ).pack(anchor="w", padx=22, pady=(0, 6))

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack(side="bottom", pady=(8, 12))

        if scrolls:
            body = ctk.CTkScrollableFrame(card, fg_color="transparent")
            body.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        else:
            body = ctk.CTkFrame(card, fg_color="transparent")
            body.pack(fill="both", expand=True, padx=6, pady=(0, 4))

        field_grid = ctk.CTkFrame(body, fg_color="transparent")
        field_grid.pack(fill="both", expand=True, padx=4, pady=2)

        for col in range(columns):
            field_grid.grid_columnconfigure(col, weight=1, uniform="editor_fields")

        widgets = {}
        secrets = set()
        field_width = max(220, (width - 110) // columns)

        for index, field in enumerate(fields):
            key, label, initial, options, secret = field[:5]
            placeholder = field[5] if len(field) > 5 else ""
            helper = field[6] if len(field) > 6 else ""
            block_spaces = bool(field[7]) if len(field) > 7 else False

            row, col = divmod(index, columns)
            field_box = ctk.CTkFrame(
                field_grid,
                fg_color="transparent",
                corner_radius=8,
            )
            field_box.grid(
                row=row,
                column=col,
                sticky="nsew",
                padx=10,
                pady=(5, 8),
            )

            self.make_field_label(field_box, label).pack(
                anchor="w", padx=2, pady=(3, 3)
            )

            if options:
                widget = self.make_combo(field_box, options, field_width)
                widget.pack(fill="x", padx=2)
                widget.set(initial)
            elif secret:
                frame, widget = self.password_field(
                    field_box,
                    placeholder or "Enter password",
                    block_spaces=block_spaces,
                )
                frame.pack(fill="x", padx=2)
                if initial not in (None, ""):
                    widget.insert(0, str(initial))
            else:
                widget = self.make_entry(
                    field_box, field_width, placeholder=placeholder
                )
                widget.pack(fill="x", padx=2)
                if initial not in (None, ""):
                    widget.insert(0, str(initial))

            if helper:
                ctk.CTkLabel(
                    field_box,
                    text=helper,
                    font=(FONT, 11),
                    text_color=MUTED,
                    wraplength=max(180, field_width - 12),
                    justify="left",
                ).pack(anchor="w", padx=2, pady=(3, 0))

            if secret:
                secrets.add(key)

            widgets[key] = widget

        selected_files = []
        attachment_images = []

        if file_attachments:
            upload_box = ctk.CTkFrame(
                field_grid,
                fg_color=BG,
                corner_radius=10,
                border_width=1,
                border_color=BORDER,
            )
            upload_box.grid(
                row=rows,
                column=0,
                columnspan=columns,
                sticky="ew",
                padx=10,
                pady=(8, 6),
            )
            ctk.CTkLabel(
                upload_box,
                text="Supporting Documents / Budget Plan Attachments",
                font=(FONT, 13, "bold"),
                text_color=BROWN,
            ).pack(anchor="w", padx=12, pady=(10, 2))
            ctk.CTkLabel(
                upload_box,
                text="Attach images, PDF, or Word documents as proof of this budget plan. "
                     "Select multiple files at once; each file must be 5 MB or less.",
                font=(FONT, 11),
                text_color=MUTED,
                wraplength=max(320, width - 130),
                justify="left",
            ).pack(anchor="w", padx=12, pady=(0, 8))

            # Document cards mirror the shared Expense Receipts & Documents UI.
            file_rows = ctk.CTkFrame(upload_box, fg_color="transparent")
            file_rows.pack(fill="x", padx=10, pady=(0, 8))

            def format_file_size(size):
                if size >= 1024 * 1024:
                    return f"{size / (1024 * 1024):.2f} MB"
                return f"{size / 1024:.1f} KB"

            def redraw_selected_files():
                for child in file_rows.winfo_children():
                    child.destroy()
                attachment_images.clear()

                if not selected_files:
                    ctk.CTkLabel(
                        file_rows, text="No documents selected yet.",
                        font=(FONT, 11), text_color=MUTED, height=30,
                    ).pack(anchor="w", padx=6, pady=2)
                    return

                for file_path in list(selected_files):
                    file_name = os.path.basename(file_path)
                    extension = os.path.splitext(file_name)[1].lstrip(".").upper()
                    try:
                        file_size = os.path.getsize(file_path)
                    except OSError:
                        file_size = 0

                    doc_card = ctk.CTkFrame(
                        file_rows, fg_color=BG, corner_radius=9,
                        border_width=1, border_color=BORDER,
                    )
                    doc_card.pack(fill="x", padx=2, pady=4)

                    details = ctk.CTkFrame(doc_card, fg_color="transparent")
                    details.pack(side="left", fill="x", expand=True, padx=12, pady=9)

                    ctk.CTkLabel(
                        details, text=file_name, font=(FONT, 12, "bold"),
                        text_color=BROWN, anchor="w", justify="left",
                        wraplength=max(180, width - 360),
                    ).pack(fill="x", anchor="w")
                    ctk.CTkLabel(
                        details,
                        text=f"{extension or 'FILE'}  •  {format_file_size(file_size)}",
                        font=(FONT, 10), text_color=MUTED, anchor="w",
                    ).pack(anchor="w", pady=(2, 0))

                    actions = ctk.CTkFrame(doc_card, fg_color="transparent")
                    actions.pack(side="right", padx=8, pady=8)
                    self.make_button(
                        actions, "Preview",
                        lambda path=file_path: self._preview_local_attachment(path),
                        OUTLINE, 76,
                    ).pack(side="left", padx=3)
                    self.make_button(
                        actions, "Remove",
                        lambda path=file_path: (
                            selected_files.remove(path),
                            redraw_selected_files(),
                        ),
                        OUTLINE, 76,
                    ).pack(side="left", padx=3)

            def choose_files():
                paths = filedialog.askopenfilenames(
                    parent=popup,
                    title="Select supporting documents",
                    filetypes=[
                        ("Supported documents", "*.pdf *.jpg *.jpeg *.png *.webp *.doc *.docx"),
                        ("PDF documents", "*.pdf"),
                        ("Images", "*.jpg *.jpeg *.png *.webp"),
                        ("Word documents", "*.doc *.docx"),
                        ("All files", "*.*"),
                    ],
                )
                accepted = []
                rejected = []
                existing = {os.path.normcase(os.path.abspath(p)) for p in selected_files}

                for path in paths:
                    normalized = os.path.normcase(os.path.abspath(path))
                    if normalized in existing:
                        continue
                    try:
                        attachments.check_file(path)
                    except attachments.AttachmentProblem as error:
                        rejected.append(f"{os.path.basename(path)}: {error}")
                        continue
                    selected_files.append(path)
                    existing.add(normalized)
                    accepted.append(path)

                redraw_selected_files()
                if rejected:
                    self.show_info(
                        "Some files were not added",
                        "Each file must be a valid supported document no larger than 5 MB.\\n\\n"
                        + "\\n".join(rejected[:10])
                        + (f"\\n…and {len(rejected) - 10} more." if len(rejected) > 10 else ""),
                    )

            self.make_button(
                upload_box, "＋  Choose Files", choose_files, OUTLINE, 145,
            ).pack(anchor="w", padx=12, pady=(0, 10))
            redraw_selected_files()

        error_row = rows + (1 if file_attachments else 0)
        error_label = ctk.CTkLabel(
            field_grid,
            text="",
            font=(FONT, 13),
            text_color=RED,
            wraplength=max(300, width - 100),
            justify="left",
        )
        error_label.grid(
            row=error_row,
            column=0,
            columnspan=columns,
            sticky="w",
            padx=12,
            pady=(6, 0),
        )

        def submit():
            values = {}
            for key, widget in widgets.items():
                text = widget.get()
                values[key] = text if key in secrets else text.strip()
            if file_attachments:
                values["_attachments"] = list(selected_files)

            try:
                message = save(values)
            except Error as error:
                self.db_error(error)
                message = (
                    "Could not save your changes right now. "
                    "Please try again."
                )

            if message:
                self.show_error(error_label, message)
                if scrolls:
                    try:
                        body._parent_canvas.yview_moveto(1.0)
                    except Exception:
                        pass
                return

            close_editor()
            if success_message:
                messagebox.showinfo("Success", success_message)
            refresh()

        self.make_button(buttons, save_text, submit, SOLID, 140).pack(
            side="left", padx=6
        )
        self.make_button(buttons, "Cancel", close_editor, OUTLINE, 110).pack(
            side="left", padx=6
        )

        self.schedule_animations(popup, 40)

    def confirm_delete(self, noun):

        # Same custom confirm window as Logout (its X button works)

        return self.ask_confirm(
            "Confirm Delete",
            f"Are you sure you want to delete this {noun}?\n" "This cannot be undone.",
            yes_text="Delete",
            no_text="Cancel",
            danger=True,
        )

    def edit_budget(self, budget_id, refresh):

        try:

            rows = self.query(
                """
                SELECT b.budget_year, b.total_budget,
                       COALESCE(e.event_name, 'General Fund'),
                       b.category, b.event_id,
                       b.funding_source_id, COALESCE(b.funding_reference, '')
                FROM budgets b
                LEFT JOIN events e ON b.event_id=e.event_id
                WHERE b.budget_id=%s
                """,
                (budget_id,),
                True,
            )

            event_rows = self.query(
                "SELECT event_id, event_name FROM events ORDER BY event_name",
                fetch=True,
            )

            funding_rows = self.query(
                "SELECT funding_source_id, name FROM funding_sources "
                "WHERE is_active ORDER BY name",
                fetch=True,
            )

        except Error as error:
            self.db_error(error)
            return

        if not rows:
            return

        (
            old_year,
            old_total,
            old_event,
            old_category,
            old_event_id,
            old_funding_id,
            old_funding_reference,
        ) = rows[0]

        funding_names = {row[0]: row[1] for row in funding_rows}
        funding_options = [f"{row[0]} - {row[1]}" for row in funding_rows]
        funding_options.append(NO_FUNDING_SOURCE)

        current_funding = (
            f"{old_funding_id} - {funding_names.get(old_funding_id, '')}"
            if old_funding_id
            else NO_FUNDING_SOURCE
        )

        general = "General Fund (whole year)"
        event_options = [f"{row[0]} - {row[1]}" for row in event_rows]

        # Only a plan that already is a General Fund may stay one.
        if old_event_id is None:
            event_options.insert(0, general)

        current_event = (
            general if old_event_id is None else f"{old_event_id} - {old_event}"
        )

        def save(values):

            try:

                year = int(values["year"])
                total = self.parse_amount(values["total"])

            except ValueError:
                return "Enter a valid year and amount."

            if not 2000 <= year <= 2100 or total <= 0:
                return "Enter a valid year and amount."

            new_name = values["new_event"].strip()
            category = values["category"].strip()

            if not category:
                return "Enter a category."

            if len(category) > 100:
                return "Keep the category to 100 characters or fewer."

            funding_choice = values.get("funding", NO_FUNDING_SOURCE)
            funding_id = self.chosen_funding_source(funding_choice)
            funding_reference = values.get("funding_reference", "").strip()

            if len(funding_reference) > 120:
                return "Keep the funding reference to 120 characters or fewer."

            allocated = self.get_total(
                """
                SELECT SUM(allocated_amount)
                FROM allocations
                WHERE budget_id=%s
            """,
                (budget_id,),
            )

            if total < allocated:

                return (
                    "The total budget cannot be lower than the amount "
                    f"already allocated ({self.money(allocated)})."
                )

            if new_name:
                event_id = self.get_or_create_event(new_name)
                event_label = new_name
            elif values["event"] == general:
                event_id, event_label = None, "General Fund"
            else:
                event_id, event_label = values["event"].split(" - ", 1)
                event_id = int(event_id)

            allocation_count = self.get_total(
                "SELECT COUNT(*) FROM allocations "
                "WHERE budget_id=%s",
                (budget_id,),
            )

            if event_id != old_event_id and allocation_count:
                return (
                    "This budget plan already has allocations. Its Event / "
                    "Organization cannot be changed."
                )

            try:
                try:
                    prepared_budget_files = [
                        attachments.check_file(path)
                        for path in values.get("_attachments", [])
                    ]
                except attachments.AttachmentProblem as error:
                    return str(error)

                self.query(
                    """
                    UPDATE budgets
                    SET event_id=%s, budget_year=%s, total_budget=%s,
                        category=%s, funding_source_id=%s, funding_reference=%s
                    WHERE budget_id=%s
                """,
                    (
                        event_id,
                        year,
                        total,
                        category or None,
                        funding_id,
                        funding_reference or None,
                        budget_id,
                    ),
                )

            except Error as error:

                if getattr(error, "pgcode", None) == "23505":
                    return "That event already has a budget plan for this year."

                raise

            try:
                for file_path in values.get("_attachments", []):
                    attachments.store("budget", budget_id, file_path, self.user_id)
            except attachments.AttachmentProblem as error:
                return str(error)
            except Error as error:
                self.db_error(error)
                return "The budget was updated, but one or more documents could not be saved."

            self.audit(
                "Updated",
                "Budgets",
                budget_id,
                f"Budget {year} - {event_label}",
                {
                    "Event / Organization": old_event,
                    "Category": old_category or "—",
                    "Budget Year": old_year,
                    "Funding Source": funding_names.get(old_funding_id, "—"),
                    "Total Budget": self.money(old_total),
                },
                {
                    "Event / Organization": event_label,
                    "Category": category or "—",
                    "Budget Year": year,
                    "Funding Source": funding_choice,
                    "Funding Reference": funding_reference or "—",
                    "Total Budget": self.money(total),
                },
            )

            return None

        self.open_editor(
            "Edit Budget",
            [
                ("event", "Event / Organization", current_event, event_options, False),
                (
                    "new_event",
                    "New Event / Organization (optional)",
                    "",
                    None,
                    False,
                ),
                (
                    "category",
                    "Category",
                    old_category or "",
                    None,
                    False,
                ),
                ("year", "Budget Year", old_year, None, False),
                ("total", "Total Budget", f"{float(old_total):.2f}", None, False),
                (
                    "funding",
                    "Funding Source",
                    current_funding,
                    funding_options,
                    False,
                    "",
                    "The declared source of this budget plan.",
                ),
                (
                    "funding_reference",
                    "Funding Reference (optional)",
                    old_funding_reference,
                    None,
                    False,
                    "e.g., GAA-2026-001",
                ),
            ],
            save,
            refresh,
            file_attachments=True,
        )

    def delete_budget(self, budget_id):

        if not self.confirm_delete("budget"):
            return False

        try:

            rows = self.query(
                """
                SELECT budget_year, total_budget, event_id FROM budgets
                WHERE budget_id=%s
            """,
                (budget_id,),
                True,
            )

            dependent = self.get_total(
                "SELECT COUNT(*) FROM allocations WHERE budget_id=%s",
                (budget_id,),
            )
            if dependent:
                messagebox.showerror(
                    "Cannot Delete Budget",
                    "This budget still has allocations. Delete its allocations first.",
                )
                return False
            self.query("DELETE FROM budgets WHERE budget_id=%s", (budget_id,))
            if rows:
                self.purge_unused_event(rows[0][2])

            if rows:

                self.audit(
                    "Deleted",
                    "Budgets",
                    budget_id,
                    f"Budget {rows[0][0]}",
                    {
                        "Budget Year": rows[0][0],
                        "Total Budget": self.money(rows[0][1]),
                    },
                )

            return True

        except Error as error:

            if getattr(error, "pgcode", None) == "23503":

                messagebox.showerror(
                    "Cannot Delete",
                    "This budget still has allocations.\n"
                    "Delete its allocations first.",
                )

            else:
                self.db_error(error)

            return False

    def edit_allocation(self, allocation_id, refresh):

        try:

            rows = self.query(
                """
                SELECT a.budget_id, a.event_id,
                       a.allocated_amount,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned')
                FROM allocations a
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE a.allocation_id=%s
                """,
                (allocation_id,),
                True,
            )

            events = self.query(
                """
                SELECT event_id, event_name
                FROM events
                ORDER BY event_name
                """,
                fetch=True,
            )

        except Error as error:
            self.db_error(error)
            return

        if not rows:
            return

        budget_id, event_id, old_amount, event_name = rows[0]

        options = [f"{row[0]} - {row[1]}" for row in events] or [
            "No events available"
        ]

        event_names = {row[0]: row[1] for row in events}

        def save(values):

            try:

                # The event comes from the budget plan and is not editable.
                new_event = event_id
                value = self.parse_amount(values["amount"])

            except ValueError:
                return "Enter a valid amount."

            if value <= 0:
                return "Amount must be greater than zero."

            if new_event != event_id:

                plan_event = self.query(
                    "SELECT event_id FROM budgets WHERE budget_id=%s",
                    (budget_id,),
                    True,
                )[0][0]

                if plan_event is not None and plan_event != new_event:
                    return (
                        "This budget plan is assigned to a different Event / "
                        "Organization."
                    )

                records = self.get_total(
                    "SELECT (SELECT COUNT(*) FROM expenses "
                    "WHERE allocation_id=%s) "
                    "+ (SELECT COUNT(*) FROM liquidations "
                    "WHERE allocation_id=%s)",
                    (allocation_id, allocation_id),
                )

                if records:
                    return (
                        "This allocation has expense or liquidation records, so "
                        "its Event / Organization cannot be changed."
                    )

            duplicate = self.query(
                """
                SELECT allocation_id FROM allocations
                WHERE budget_id=%s AND event_id=%s AND allocation_id<>%s
            """,
                (budget_id, new_event, allocation_id),
                True,
            )

            if duplicate:
                return (
                    "That event is already allocated in this budget. "
                    "Edit that allocation instead."
                )

            total = self.get_total(
                """
                SELECT total_budget
                FROM budgets
                WHERE budget_id=%s
                """,
                (budget_id,),
            )

            others = self.get_total(
                """
                SELECT SUM(allocated_amount)
                FROM allocations
                WHERE budget_id=%s AND allocation_id<>%s
                """,
                (budget_id, allocation_id),
            )

            if round(others + value, 2) > total:
                return "Allocation exceeds the total budget."

            spent = self.allocation_spent(allocation_id)
            pending_liquidations = self.allocation_pending_liquidation_total(allocation_id)
            reserved = spent + pending_liquidations

            if value < round(reserved, 2):
                return (
                    "The allocation cannot be lower than recorded and pending "
                    f"financial activity ({self.money(reserved)})."
                )

            try:

                self.query(
                    """
                    UPDATE allocations
                    SET event_id=%s, allocated_amount=%s
                    WHERE allocation_id=%s
                """,
                    (new_event, value, allocation_id),
                )

            except Error as error:

                if getattr(error, "pgcode", None) == "23505":
                    return (
                        "That event is already allocated in this budget. "
                        "Edit that allocation instead."
                    )

                raise

            new_name = event_name

            self.audit(
                "Updated",
                "Allocations",
                allocation_id,
                f"Allocation: {new_name}",
                {
                    "Event / Organization": event_name,
                    "Allocated": self.money(old_amount),
                },
                {
                    "Event / Organization": new_name,
                    "Allocated": self.money(value),
                },
            )

            return None

        current = (
            f"{event_id} - {event_name}"
            if event_id
            else options[0]
        )

        self.open_editor(
            "Edit Allocation",
            [
                (
                    "amount",
                    "Amount",
                    f"{float(old_amount):.2f}",
                    None,
                    False,
                    "",
                    f"Allocation for {event_name}.",
                ),
            ],
            save,
            refresh,
        )

    def delete_allocation(self, allocation_id):

        if not self.confirm_delete("allocation"):
            return False

        try:

            rows = self.query(
                """
                SELECT COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       a.allocated_amount, a.event_id
                FROM allocations a
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE a.allocation_id=%s
            """,
                (allocation_id,),
                True,
            )

            dependencies = self.get_total(
                "SELECT (SELECT COUNT(*) FROM expenses WHERE allocation_id=%s) "
                "+ (SELECT COUNT(*) FROM liquidations WHERE allocation_id=%s)",
                (allocation_id, allocation_id),
            )
            if dependencies:
                messagebox.showerror(
                    "Cannot Delete Allocation",
                    "This allocation still has expense or liquidation records. Delete those first.",
                )
                return False
            self.query("DELETE FROM allocations WHERE allocation_id=%s", (allocation_id,))
            if rows:
                self.purge_unused_event(rows[0][2])

            if rows:

                self.audit(
                    "Deleted",
                    "Allocations",
                    allocation_id,
                    f"Allocation: {rows[0][0]}",
                    {
                        "Event / Organization": rows[0][0],
                        "Allocated": self.money(rows[0][1]),
                    },
                )

            return True

        except Error as error:

            if getattr(error, "pgcode", None) == "23503":

                messagebox.showerror(
                    "Cannot Delete",
                    "This allocation already has expenses.\n"
                    "Delete its expenses first.",
                )

            else:
                self.db_error(error)

            return False

    def edit_expense(self, expense_id, refresh):

        try:

            rows = self.query(
                """
                SELECT allocation_id, description, amount, expense_date, category
                FROM expenses
                WHERE expense_id=%s
            """,
                (expense_id,),
                True,
            )

            allocation_rows = self.query(
                """
                SELECT a.allocation_id,
                       COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       b.budget_year
                FROM allocations a
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                ORDER BY 2, 3 DESC
            """,
                fetch=True,
            )

        except Error as error:
            self.db_error(error)
            return

        if not rows:
            return

        allocation_id, old_description, old_amount, old_date, old_category = rows[0]

        # "id - event (year)", the same record the expense is checked against.
        choices = {row[0]: f"{row[0]} - {row[1]} ({row[2]})" for row in allocation_rows}
        names = {row[0]: row[1] for row in allocation_rows}

        def save(values):

            details = values["description"]
            category = values["category"].strip()

            try:
                target = int(values["allocation"].split(" - ")[0])
                value = self.parse_amount(values["amount"])
            except ValueError:
                return "Select an Event / Organization and enter a valid amount."

            if not details or value <= 0:
                return "Enter a description and valid amount."

            if len(details) > 255:
                return "Keep the description to 255 characters or fewer."

            if not category or len(category) > 100:
                return "Enter a category of 100 characters or fewer."

            try:
                new_date = date.fromisoformat(values["expense_date"])
            except ValueError:
                return "Enter the date as YYYY-MM-DD."

            linked_count = self.get_total(
                "SELECT COUNT(*) FROM liquidations "
                "WHERE expense_id=%s",
                (expense_id,),
            )
            if target != allocation_id and linked_count:
                return (
                    "This expense has liquidation records, so it cannot be moved "
                    "to another Event / Organization."
                )

            available = self.allocation_available(target)
            if available is None:
                return "That allocation no longer exists."
            # The expense's own old amount is free to be reused.
            if target == allocation_id:
                available += float(old_amount)

            linked_liquidations = self.get_total(
                "SELECT COALESCE(SUM(amount), 0) FROM liquidations "
                "WHERE expense_id=%s AND status<>'Rejected'",
                (expense_id,),
            )
            if value < linked_liquidations:
                return "Expense amount cannot be reduced below its linked liquidation amount."
            if value > round(available, 2):
                return "Expense exceeds the available allocated balance."

            self.query(
                """
                UPDATE expenses
                SET allocation_id=%s, description=%s, amount=%s,
                    expense_date=%s, category=%s
                WHERE expense_id=%s
            """,
                (target, details, value, new_date, category, expense_id),
            )

            self.audit(
                "Updated",
                "Expenses",
                expense_id,
                f"Expense: {details}",
                {
                    "Event / Organization": names.get(allocation_id, ""),
                    "Date": old_date,
                    "Description": old_description,
                    "Amount": self.money(old_amount),
                },
                {
                    "Event / Organization": names.get(target, ""),
                    "Date": new_date,
                    "Category": category,
                    "Description": details,
                    "Amount": self.money(value),
                },
            )

            return None

        self.open_editor(
            "Edit Expense",
            [
                (
                    "allocation",
                    "Event / Organization",
                    choices.get(allocation_id, ""),
                    list(choices.values()) or [""],
                    False,
                ),
                (
                    "category",
                    "Category",
                    old_category or "",
                    None,
                    False,
                ),
                ("description", "Description", old_description, None, False),
                ("amount", "Amount", f"{float(old_amount):.2f}", None, False),
                (
                    "expense_date",
                    "Date (YYYY-MM-DD)",
                    old_date.isoformat(),
                    None,
                    False,
                ),
            ],
            save,
            refresh,
        )

    def delete_expense(self, expense_id):

        if not self.confirm_delete("expense"):
            return False

        try:

            rows = self.query(
                """
                SELECT description, amount FROM expenses
                WHERE expense_id=%s
            """,
                (expense_id,),
                True,
            )

            linked = self.get_total(
                "SELECT COUNT(*) FROM liquidations WHERE expense_id=%s",
                (expense_id,),
            )
            if linked:
                messagebox.showerror(
                    "Cannot Delete Expense",
                    "This expense has linked liquidation documents. Delete those first.",
                )
                return False
            self.query("DELETE FROM expenses WHERE expense_id=%s", (expense_id,))

            if rows:

                self.audit(
                    "Deleted",
                    "Expenses",
                    expense_id,
                    f"Expense: {rows[0][0]}",
                    {
                        "Description": rows[0][0],
                        "Amount": self.money(rows[0][1]),
                    },
                )

            return True

        except Error as error:
            self.db_error(error)
            return False

    def edit_user(self, user_id, refresh):

        try:

            rows = self.query(
                """
                SELECT username, role, email, school_id, department, course_year,
                       is_active, full_name
                FROM users
                WHERE user_id=%s
            """,
                (user_id,),
                True,
            )

        except Error as error:
            self.db_error(error)
            return

        if not rows:
            return

        (
            username,
            old_role,
            old_email,
            old_school_id,
            old_department,
            old_course_year,
            old_active,
            old_full_name,
        ) = rows[0]

        def save(values):

            new_full_name = values["full_name"]
            new_username = clean_username(values["username"])
            new_role = values["role"]
            mail = clean_email(values["email"])
            sid = clean_school_id(values["school_id"])
            new_department = values["department"]
            new_course_year = values["course_year"]
            new_password = values["password"]
            # The status field is absent for a Restricted Admin; an edit there
            # must never change the account's active state.
            new_active = (
                values.get("status") == "Active"
                if "status" in values
                else (old_active is not False)
            )

            if new_role not in ("Admin", "Restricted Admin", "Staff", "Student"):
                return "Select a valid role."

            # Account status is a Full Admin permission, so a Restricted Admin
            # cannot flip it through the edit form either.
            if new_active != (old_active is not False) and not self.can_disable_accounts():
                return (
                    "Only a Full Admin can enable or disable an account."
                )

            if not new_full_name or len(new_full_name) > 150:
                return "Enter a Full Name of 150 characters or fewer."

            if (
                not new_username
                or len(new_username) > 50
                or not all(ch.isalnum() or ch in "_.-" for ch in new_username)
            ):
                return (
                    "Username can contain letters, numbers, dot, dash, and "
                    "underscore only. Maximum of 50 characters."
                )

            if not mail or not sid:
                return "Enter the email and School ID for this account."

            if len(new_department) > 120 or len(new_course_year) > 120:
                return "Department and Course & Year Level must be 120 characters or fewer."

            if len(sid) > 50:
                return "School ID must be 50 characters or fewer."

            if "@" not in mail or "." not in mail.split("@")[-1] or len(mail) > 255:
                return "Please enter a valid email address."

            if new_password:
                problem = password_problem(new_password, new_username, mail)
                if problem:
                    return problem

            if not new_active:

                if user_id == self.user_id:
                    return "You cannot deactivate the account you are signed in with."

                admins = self.get_total(
                    "SELECT COUNT(*) FROM users WHERE role='Admin' AND is_active"
                )

                if old_role == "Admin" and admins <= 1:
                    return "There must be at least one active Admin account."

            conflict_message = (
                "That username, School ID or email is already registered to "
                "another account."
            )

            if self.account_conflict(new_username, sid, mail, exclude_user_id=user_id):
                return conflict_message

            if old_role == "Admin" and new_role != "Admin":

                if user_id == self.user_id:
                    return "You cannot remove your own Admin role."

                admins = self.get_total("SELECT COUNT(*) FROM users WHERE role='Admin' AND is_active=TRUE")

                if admins <= 1:
                    return "There must be at least one Admin account."

            try:

                self.query(
                    """
                    UPDATE users
                    SET username=%s, full_name=%s, role=%s, email=%s, school_id=%s,
                        department=%s, course_year=%s, is_active=%s
                    WHERE user_id=%s
                """,
                    (
                        new_username,
                        new_full_name,
                        new_role,
                        mail,
                        sid,
                        new_department or None,
                        new_course_year or None,
                        new_active,
                        user_id,
                    ),
                )

            except Error as error:

                if getattr(error, "pgcode", None) == "23505":
                    return conflict_message

                raise

            if new_password:

                self.query(
                    """
                    UPDATE users SET password=%s WHERE user_id=%s
                """,
                    (hash_password(new_password), user_id),
                )

            if user_id == self.user_id:
                self.username = new_username

            new_values = {
                "Full Name": new_full_name,
                "Username": new_username,
                "Role": new_role,
                "Email": mail,
                "School ID": sid,
                "Department": new_department,
                "Course & Year Level": new_course_year,
                "Status": "Active" if new_active else "Inactive",
            }

            if new_password:
                new_values["Password"] = "changed"

            self.audit(
                "Updated",
                "Users",
                user_id,
                f"User {username}",
                {
                    "Full Name": old_full_name or "",
                    "Username": username,
                    "Role": old_role,
                    "Email": old_email,
                    "School ID": old_school_id,
                    "Department": old_department or "",
                    "Course & Year Level": old_course_year or "",
                    "Status": "Active" if old_active is not False else "Inactive",
                },
                new_values,
            )

            return None

        fields = [
            ("full_name", "Full Name", old_full_name or "", None, False,
             "e.g., Juan Dela Cruz"),
            (
                "username",
                "Username",
                username,
                None,
                False,
                "e.g., juan.delacruz",
                "Letters, numbers, dot, dash and underscore only; must be unique.",
            ),
            (
                "role",
                "Role",
                old_role,
                ["Admin", "Restricted Admin", "Staff", "Student"],
                False,
                "",
                "Admin can also disable and delete accounts; Restricted Admin cannot.",
            ),
            ("email", "Email", old_email or "", None, False,
             "e.g., juan.delacruz@example.com"),
            (
                "school_id",
                "School ID",
                old_school_id or "",
                None,
                False,
                "e.g., 2026-ABC-001",
                "2-30 characters: uppercase letters, numbers and hyphens only.",
            ),
            ("department", "Department", old_department or "", None, False,
             "e.g., Information and Communications Technology"),
            (
                "course_year",
                "Course & Year Level",
                old_course_year or "",
                None,
                False,
                "e.g., BSIT 2nd Year",
            ),
        ]

        # Only a Full Admin may change an account's active state, so the field
        # is not offered to a Restricted Admin at all.
        if self.can_disable_accounts():
            fields.append(
                (
                    "status",
                    "Account Status",
                    "Active" if old_active is not False else "Inactive",
                    ["Active", "Inactive"],
                    False,
                    "",
                    "Inactive accounts cannot log in until reactivated.",
                )
            )

        fields.append(
            (
                "password",
                "New Password (leave blank to keep)",
                "",
                None,
                True,
                "Leave blank to keep the current password",
                "8-256 characters with uppercase, lowercase, a number and a special "
                "character other than %.",
                True,
            )
        )

        self.open_editor(
            f"Edit User: {username}",
            fields,
            save,
            refresh,
        )

    def _user_snapshot(self, row):

        name, role, mail, sid, dept, course_level = row[:6]

        return {
            "Username": name,
            "Role": role,
            "Email": mail,
            "School ID": sid,
            "Department": dept or "",
            "Course & Year Level": course_level or "",
        }

    def set_user_active(self, user_id, active):

        """Deactivate or reactivate an account (reversible).

        Enforced here as well as in the screen: a Restricted Admin cannot
        disable or enable an account through any button or handler.
        """

        if not self.can_disable_accounts():

            messagebox.showerror(
                "Not Permitted",
                "Only a Full Admin can change whether an account is active. "
                "Your administrator account is restricted.",
            )

            return False

        if user_id == self.user_id and not active:

            messagebox.showerror(
                "Cannot Deactivate",
                "You cannot deactivate the account you are logged in with.",
            )

            return False

        try:

            rows = self.query(
                """
                SELECT username, role, email, school_id, department, course_year
                FROM users
                WHERE user_id=%s
            """,
                (user_id,),
                True,
            )

            if not rows:
                return False

            if not active and rows[0][1] == "Admin":

                admins = self.get_total(
                    "SELECT COUNT(*) FROM users WHERE role='Admin' AND is_active=TRUE"
                )

                if admins <= 1:

                    messagebox.showerror(
                        "Cannot Deactivate",
                        "There must be at least one active Admin account.",
                    )

                    return False

            verb = "activate" if active else "deactivate"

            if not self.ask_confirm(
                f"Confirm {verb.title()}",
                f"Are you sure you want to {verb} the account "
                f"'{rows[0][0]}'?"
                + ("" if active else "\nThe user will no longer be able to log in."),
                yes_text=verb.title(),
                no_text="Cancel",
                danger=not active,
            ):
                return False

            self.query(
                "UPDATE users SET is_active=%s WHERE user_id=%s", (active, user_id)
            )

            self.audit(
                "Activated" if active else "Deactivated",
                "Users",
                user_id,
                f"User {rows[0][0]}",
                self._user_snapshot(rows[0]),
            )

            return True

        except Error as error:
            self.db_error(error)
            return False

    def delete_user(self, user_id, refresh=None):

        """Permanently delete an inactive account after admin password check."""

        if not self.can_disable_accounts():

            messagebox.showerror(
                "Not Permitted",
                "Only a Full Admin can delete an account. Your administrator "
                "account is restricted.",
            )

            return

        if user_id == self.user_id:

            messagebox.showerror(
                "Cannot Delete", "You cannot delete the account you are logged in with."
            )

            return

        try:

            rows = self.query(
                """
                SELECT username, role, email, school_id, department, course_year,
                       is_active
                FROM users
                WHERE user_id=%s
            """,
                (user_id,),
                True,
            )

        except Error as error:
            self.db_error(error)
            return

        if not rows:
            return

        if rows[0][6] is not False:

            messagebox.showerror(
                "Cannot Delete", "Deactivate the account before deleting it."
            )

            return

        target = rows[0][0]

        def save(values):

            typed = values["password"]

            if not typed:
                return "Enter your admin password to confirm."

            admin = self.query(
                "SELECT password FROM users WHERE user_id=%s AND "
                "role IN ('Admin', 'Restricted Admin') AND is_active=TRUE",
                (self.user_id,),
                True,
            )

            if not admin or not verify_password(admin[0][0], typed):
                return "Incorrect admin password."

            try:

                self.query(
                    "DELETE FROM users WHERE user_id=%s AND is_active=FALSE",
                    (user_id,),
                )

            except Error as error:

                if error.pgcode == "23503":
                    return (
                        "This account is linked to budget requests, liquidations "
                        "or audit entries and cannot be permanently deleted. "
                        "Leave it deactivated instead."
                    )

                raise

            self.audit(
                "Deleted",
                "Users",
                user_id,
                f"User {target}",
                self._user_snapshot(rows[0]),
            )

            return None

        self.open_editor(
            "Delete Account Permanently",
            [("password", "Admin Password", "", None, True)],
            save,
            refresh or self.show_users,
            save_text="Delete",
            success_message="User account permanently deleted.",
            intro=f"Permanently delete '{target}'? This cannot be undone. "
            "Enter your admin password to confirm.",
        )

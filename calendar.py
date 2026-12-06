"""Calendar screen with monthly events and the day's agenda."""

from datetime import date
from datetime import datetime
from tkinter import messagebox
import calendar
import customtkinter as ctk
import tkinter as tk
from database.connection import Error
from config.theme import (
    FONT,
    ACCENT_TEXT,
    BG,
    BROWN,
    DANGER,
    DARK,
    LIGHT,
    MUTED,
    OUTLINE,
    PRIMARY,
    SOLID,
    YELLOW,
)
from core import notifications
from core.errors import log_db_error


class CalendarView:
    def upcoming_events(self, limit=4):
        today = date.today()
        events = []
        try:
            rows = self.query(
                "SELECT event_date, title FROM calendar_events "
                "WHERE event_date >= %s ORDER BY event_date",
                (today,),
                True,
            )
            for when, title in rows:
                events.append((when, title, "•"))
        except Error as error:
            log_db_error("calendar upcoming events", error)
        events.sort(key=lambda event: event[0])
        return events[:limit]

    def event_days(self, year, month):
        # A half-open date range uses idx_calendar_events_event_date; wrapping
        # the column in EXTRACT(YEAR ...)/EXTRACT(MONTH ...) would force a full
        # scan of the table.
        first_of_month = date(year, month, 1)
        first_of_next = date(year + (month == 12), month % 12 + 1, 1)
        marked = set()
        try:
            rows = self.query(
                "SELECT EXTRACT(DAY FROM event_date) FROM calendar_events "
                "WHERE event_date >= %s AND event_date < %s",
                (first_of_month, first_of_next),
                True,
            )
            marked.update(int(row[0]) for row in rows)
        except Error as error:
            log_db_error("calendar event days", error)
        return marked

    def show_calendar(self):
        today = date.today()
        year, month = today.year, today.month
        can_edit = self.current_role() in ("Admin", "Staff")
        popup = ctk.CTkToplevel(self.root)
        popup.title("FundTrack Calendar")
        popup_width = min(820, max(360, self.root.winfo_width() - 30))
        popup_height = min(640, max(520, self.root.winfo_height() - 40))
        popup.geometry(f"{popup_width}x{popup_height}")
        popup.minsize(360, 520)
        popup.configure(fg_color=BG)
        popup.transient(self.root)
        popup.grab_set()

        title_row = ctk.CTkFrame(popup, fg_color="transparent")
        title_row.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(
            title_row, text="Calendar", font=(FONT, 24, "bold"), text_color=ACCENT_TEXT
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_row,
            text="Select a date to view or manage events.",
            font=(FONT, 13),
            text_color=MUTED,
        ).pack(anchor="w")

        body = ctk.CTkFrame(popup, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)
        if popup_width < 650:
            body.grid_columnconfigure(0, weight=1)
            body.grid_rowconfigure(0, weight=0)
            body.grid_rowconfigure(1, weight=1)
            left = self.make_card(body)
            left.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
            right = self.make_card(body)
            right.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        else:
            body.grid_columnconfigure(0, weight=3, uniform="calendar")
            body.grid_columnconfigure(1, weight=2, uniform="calendar")
            body.grid_rowconfigure(0, weight=1)
            left = self.make_card(body)
            left.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
            right = self.make_card(body)
            right.grid(row=0, column=1, sticky="nsew", padx=4, pady=4)

        heading = ctk.CTkFrame(left, fg_color="transparent")
        heading.pack(fill="x", padx=8, pady=(10, 3))
        month_label = ctk.CTkLabel(
            heading, text="", font=(FONT, 17, "bold"), text_color=ACCENT_TEXT
        )
        grid = ctk.CTkFrame(left, fg_color="transparent")
        grid.pack(fill="x", padx=8, pady=4)
        selected_date = [today]
        event_list = ctk.CTkFrame(right, fg_color="transparent")
        event_list.pack(fill="both", expand=True, padx=8, pady=8)

        def load_events(day):
            for child in event_list.winfo_children():
                child.destroy()
            ctk.CTkLabel(
                event_list,
                text=day.strftime("%B %d, %Y"),
                font=(FONT, 17, "bold"),
                text_color=ACCENT_TEXT,
            ).pack(anchor="w", padx=8, pady=(8, 4))
            try:
                rows = self.query(
                    "SELECT event_id, event_date, title, details "
                    "FROM calendar_events "
                    "WHERE event_date=%s ORDER BY event_id",
                    (day,),
                    True,
                )
            except Error as err:
                rows = []
                self.db_error(err)
            if not rows:
                ctk.CTkLabel(
                    event_list, text="No saved events for this date.", text_color=MUTED
                ).pack(anchor="w", padx=8, pady=8)
            for event_id, event_date, title, details in rows:
                card = ctk.CTkFrame(event_list, fg_color=LIGHT, corner_radius=8)
                card.pack(fill="x", padx=6, pady=5)
                ctk.CTkLabel(
                    card,
                    text=title,
                    font=(FONT, 14, "bold"),
                    text_color=DARK,
                    wraplength=230,
                ).pack(anchor="w", padx=10, pady=(8, 2))
                if details:
                    ctk.CTkLabel(
                        card,
                        text=details,
                        font=(FONT, 12),
                        text_color=MUTED,
                        wraplength=230,
                        justify="left",
                    ).pack(anchor="w", padx=10, pady=(0, 8))
                if can_edit:
                    buttons = ctk.CTkFrame(card, fg_color="transparent")
                    buttons.pack(anchor="e", padx=8, pady=(0, 6))
                    self.make_button(
                        buttons,
                        "Edit",
                        lambda eid=event_id, t=title, d=details, day=event_date: edit_event(
                            eid, t, d, day
                        ),
                        OUTLINE,
                        62,
                    ).pack(side="left", padx=2)
                    self.make_button(
                        buttons,
                        "Delete",
                        lambda eid=event_id: delete_event(eid),
                        DANGER,
                        62,
                    ).pack(side="left", padx=2)
            if can_edit:
                self.make_button(
                    event_list,
                    "+ Add Event",
                    lambda: edit_event(None, "", "", None),
                    SOLID,
                    140,
                ).pack(anchor="w", padx=8, pady=10)

        def edit_event(event_id, old_title, old_details, old_date):
            dialog = ctk.CTkToplevel(popup)
            dialog.title("Calendar Event")
            # Size and center the event editor to the available display area.
            try:
                scaling = ctk.ScalingTracker.get_window_scaling(dialog)
            except Exception:
                scaling = 1.0
            scaling = max(float(scaling or 1.0), 0.5)
            screen_width = int(dialog.winfo_screenwidth() / scaling)
            screen_height = int(dialog.winfo_screenheight() / scaling)
            dialog_width = min(620, max(420, screen_width - 80))
            dialog_height = min(560, max(430, screen_height - 100))
            dialog_x = max(0, (screen_width - dialog_width) // 2)
            dialog_y = max(0, (screen_height - dialog_height) // 2)
            dialog.geometry(
                f"{dialog_width}x{dialog_height}+{dialog_x}+{dialog_y}"
            )
            dialog.minsize(min(420, dialog_width), min(430, dialog_height))
            dialog.resizable(True, True)
            dialog.transient(popup)
            dialog.grab_set()
            dialog.configure(fg_color=BG)
            form = self.make_card(dialog)
            form.pack(fill="both", expand=True, padx=12, pady=12)
            ctk.CTkLabel(form, text="Event Title", text_color=DARK).pack(
                anchor="w", padx=14, pady=(14, 4)
            )
            title_entry = ctk.CTkEntry(
                form,
                height=40,
                placeholder_text="e.g., Budget Liquidation Orientation",
            )
            title_entry.pack(fill="x", padx=14)
            title_entry.insert(0, old_title)
            ctk.CTkLabel(form, text="Event Date (YYYY-MM-DD)", text_color=DARK).pack(
                anchor="w", padx=14, pady=(10, 4)
            )
            date_entry = ctk.CTkEntry(form, height=36, placeholder_text="e.g., 2026-11-30")
            date_entry.pack(fill="x", padx=14)
            # A new event lands on the selected day; an existing one shows the
            # date stored with it, not whatever day is selected now.
            date_entry.insert(0, (old_date or selected_date[0]).isoformat())
            ctk.CTkLabel(form, text="Details (optional)", text_color=DARK).pack(
                anchor="w", padx=14, pady=(10, 4)
            )
            details_entry = ctk.CTkTextbox(form, height=80)
            details_entry.pack(fill="x", padx=14)
            details_entry.insert("1.0", old_details or "")
            ctk.CTkLabel(
                form,
                text="e.g., 9:00 AM at the ICT Laboratory - all staff are required to attend.",
                font=(FONT, 11),
                text_color=MUTED,
                wraplength=max(300, dialog_width - 80),
                justify="left",
            ).pack(anchor="w", padx=14, pady=(3, 0))

            def save_event():
                title = title_entry.get().strip()
                details = details_entry.get("1.0", "end").strip()
                try:
                    event_date_value = datetime.strptime(
                        date_entry.get().strip(), "%Y-%m-%d"
                    ).date()
                except ValueError:
                    messagebox.showwarning(
                        "Invalid Date",
                        "Enter the event date as YYYY-MM-DD.",
                        parent=dialog,
                    )
                    return
                if not title:
                    messagebox.showwarning(
                        "Required", "Please enter an event title.", parent=dialog
                    )
                    return
                try:
                    if event_id is None:
                        saved = self.query(
                            "INSERT INTO calendar_events "
                            "(event_date,title,details,created_by,created_role) "
                            "VALUES (%s,%s,%s,%s,%s) RETURNING event_id",
                            (
                                event_date_value,
                                title,
                                details,
                                self.username,
                                self.role,
                            ),
                            True,
                            True,
                        )
                        if saved:
                            self.audit(
                                "Created",
                                "Calendar",
                                saved[0][0],
                                f"Event: {title}",
                                None,
                                {
                                    "Date": event_date_value,
                                    "Title": title,
                                    "Details": details,
                                },
                            )
                            notifications.calendar_changed(
                                "created",
                                title,
                                event_date_value.isoformat(),
                                details,
                                self.username,
                            )
                    else:
                        before = self.query(
                            "SELECT event_date, title, details FROM calendar_events "
                            "WHERE event_id=%s",
                            (event_id,),
                            True,
                        )
                        self.query(
                            "UPDATE calendar_events SET event_date=%s, title=%s, "
                            "details=%s WHERE event_id=%s",
                            (event_date_value, title, details, event_id),
                        )
                        if before:
                            self.audit(
                                "Updated",
                                "Calendar",
                                event_id,
                                f"Event: {title}",
                                {
                                    "Date": before[0][0],
                                    "Title": before[0][1],
                                    "Details": before[0][2],
                                },
                                {
                                    "Date": event_date_value,
                                    "Title": title,
                                    "Details": details,
                                },
                            )
                            notifications.calendar_changed(
                                "updated",
                                title,
                                event_date_value.isoformat(),
                                details,
                                self.username,
                            )
                    dialog.destroy()
                    year, month = event_date_value.year, event_date_value.month
                    selected_date[0] = event_date_value
                    render_calendar(year, month)
                    load_events(selected_date[0])
                except Error as err:
                    self.db_error(err)

            self.make_button(form, "Save Event", save_event, SOLID, 140).pack(pady=14)

        def delete_event(event_id):
            if not self.ask_confirm(
                "Delete Event",
                "Delete this calendar event?\nThis cannot be undone.",
                yes_text="Delete",
                no_text="Cancel",
                danger=True,
            ):
                return
            try:
                rows = self.query(
                    "SELECT event_date, title, details FROM calendar_events "
                    "WHERE event_id=%s",
                    (event_id,),
                    True,
                )
                self.query("DELETE FROM calendar_events WHERE event_id=%s", (event_id,))
                if rows:
                    self.audit(
                        "Deleted",
                        "Calendar",
                        event_id,
                        f"Event: {rows[0][1]}",
                        {
                            "Date": rows[0][0],
                            "Title": rows[0][1],
                            "Details": rows[0][2],
                        },
                    )
                    notifications.calendar_changed(
                        "cancelled",
                        rows[0][1],
                        str(rows[0][0]),
                        rows[0][2] or "",
                        self.username,
                    )
                render_calendar(year, month)
                load_events(selected_date[0])
            except Error as err:
                self.db_error(err)

        def render_calendar(target_year, target_month):
            for child in grid.winfo_children():
                child.destroy()
            month_label.configure(
                text=f"{calendar.month_name[target_month]} {target_year}"
            )
            compact = popup.winfo_width() < 650
            cell_width = (
                max(30, min(46, int((popup.winfo_width() - 90) / 7))) if compact else 42
            )
            day_font = 10 if compact else 12
            for col, wd in enumerate(("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")):
                grid.grid_columnconfigure(col, weight=1, uniform="days")
                ctk.CTkLabel(
                    grid,
                    text=wd,
                    text_color=DARK,
                    font=(FONT, day_font, "bold"),
                    width=cell_width,
                ).grid(row=0, column=col, padx=1, pady=3, sticky="ew")
            marked = self.event_days(target_year, target_month)
            weeks = calendar.Calendar(firstweekday=6).monthdayscalendar(
                target_year, target_month
            )
            for row, week in enumerate(weeks, start=1):
                for col, day_num in enumerate(week):
                    if day_num == 0:
                        continue
                    day = date(target_year, target_month, day_num)
                    is_selected = day == selected_date[0]
                    cell_color = YELLOW if day_num in marked else LIGHT
                    cell = ctk.CTkButton(
                        grid,
                        text=str(day_num),
                        width=cell_width,
                        height=32 if compact else 36,
                        corner_radius=8,
                        fg_color=cell_color,
                        hover_color=YELLOW,
                        text_color=ACCENT_TEXT if day_num in marked else BROWN,
                        border_width=2 if is_selected else 0,
                        border_color=PRIMARY,
                        font=(FONT, day_font, "bold"),
                        command=lambda d=day: select_date(d),
                    )
                    cell.grid(row=row, column=col, padx=1, pady=1, sticky="ew")

        def select_date(day):
            selected_date[0] = day
            render_calendar(year, month)
            load_events(day)

        def move_month(offset):
            nonlocal year, month
            month += offset
            if month < 1:
                month = 12
                year -= 1
            elif month > 12:
                month = 1
                year += 1
            render_calendar(year, month)

        self.make_button(heading, "‹", lambda: move_month(-1), OUTLINE, 38).pack(
            side="left"
        )
        month_label.pack(side="left", expand=True)
        self.make_button(heading, "›", lambda: move_month(1), OUTLINE, 38).pack(
            side="right"
        )
        render_calendar(year, month)
        load_events(today)
        self.make_button(popup, "Close", popup.destroy, OUTLINE, 100).pack(pady=(4, 12))

    def safe_configure(self, widget, **options):

        try:
            widget.configure(**options)
        except tk.TclError:
            pass

    def require_admin(self):

        if not self.is_admin():

            card = self.make_card(self.content)
            card.pack(fill="x", padx=5, pady=20)

            ctk.CTkLabel(
                card,
                text="🔒  Access Restricted",
                font=(FONT, 22, "bold"),
                text_color=BROWN,
            ).pack(pady=(30, 5))

            ctk.CTkLabel(
                card,
                text="Only authorized administrators can use this page.",
                font=(FONT, 14),
                text_color=MUTED,
            ).pack(pady=(0, 30))

            return False

        return True

"""Reusable widgets, formatting helpers and the query() bridge."""

from tkinter import messagebox
from tkinter import ttk
import customtkinter as ctk
import math
import tkinter as tk
from config.theme import (
    ACCENT_TEXT,
    FONT,
    BG,
    BORDER,
    BROWN,
    CARD,
    CHART_COLORS,
    DANGER,
    DARK,
    DOT_BLUE,
    DOT_GOLD,
    DOT_GREEN,
    DOT_GREY,
    DOT_NAVY,
    DOT_RED,
    FIELD,
    HERO,
    HERO_BORDER,
    LIGHT,
    MUTED,
    ON_PRIMARY,
    OUTLINE,
    PILL_BLUE_BG,
    PILL_BLUE_FG,
    PILL_GOLD_BG,
    PILL_GOLD_FG,
    PILL_GREEN_BG,
    PILL_GREEN_FG,
    PILL_GREY_BG,
    PILL_GREY_FG,
    PILL_RED_BG,
    PILL_RED_FG,
    PRIMARY,
    PRIMARY_HOVER,
    RED,
    RED_HOVER,
    ROW_ALT,
    SOLID,
    STATUS_GREEN,
    YELLOW,
)

# Words that render as a coloured pill in tables (lower-case text -> kind).
PILL_KINDS = {
    "expense": "red", "rejected": "red", "denied": "red", "overdue": "red",
    "missing": "red", "not submitted": "red",
    "delete": "red", "deleted": "red", "disabled": "red", "inactive": "red",
    "failed": "red", "critical": "red", "cancelled": "red",
    "login": "green", "approved": "green", "active": "green", "paid": "green",
    "completed": "green", "liquidated": "green", "released": "green",
    "submitted": "blue", "verified": "green",
    "add": "green", "create": "green", "created": "green",
    "logout": "grey", "closed": "grey", "draft": "grey",
    "pending": "gold", "under review": "gold", "warning": "gold",
    "partial": "gold", "low balance": "gold",
    "for review": "gold", "in progress": "gold",
    "fully allocated": "green", "partially allocated": "gold",
    "available": "blue", "fully spent": "grey", "off": "grey",
    "archived": "grey",
    "edit": "blue", "update": "blue", "updated": "blue", "view": "blue",
}
PILL_NAMES = ("red", "green", "grey", "gold", "blue")


def pill_colors(kind):
    """(background, text) of a pill, read at call time so the theme applies."""
    return {
        "red": (PILL_RED_BG, PILL_RED_FG),
        "green": (PILL_GREEN_BG, PILL_GREEN_FG),
        "gold": (PILL_GOLD_BG, PILL_GOLD_FG),
        "blue": (PILL_BLUE_BG, PILL_BLUE_FG),
    }.get(kind, (PILL_GREY_BG, PILL_GREY_FG))


def summary_dot_colors():
    """Dot colours of the KPI cards, in order (navy, blue, red, green, gold, grey)."""
    return [DOT_NAVY, DOT_BLUE, DOT_RED, DOT_GREEN, DOT_GOLD, DOT_GREY]
from core.errors import log_db_error
from core.security import (
    PASSWORD_RULES,
    password_rule_checks,
    password_strength,
    verify_password,
    without_spaces,
)
from database.audit import log_change
from database.connection import query as db_query


class FieldComboBox(ctk.CTkComboBox):
    """A combo box drawn as one field, bordered all the way round.

    CustomTkinter paints the arrow side entirely in the button colour, which
    leaves the right edge without a border.
    """

    def _draw(self, no_color_updates=False):
        super()._draw(no_color_updates)
        self._outline_arrow_side()

    def _outline_arrow_side(self):
        color = self._apply_appearance_mode(self._border_color)
        self._canvas.itemconfig("border_parts_right", outline=color, fill=color)

    def _on_enter(self, event=0):
        self._outline_arrow_side()

    def _on_leave(self, event=0):
        self._outline_arrow_side()


class ComponentsMixin:
    def db_error(self, error):

        log_db_error("database dialog", error)
        detail = str(error).strip()
        code = getattr(error, "pgcode", None)
        if len(detail) > 700:
            detail = detail[:700] + "..."
        message = "The database could not complete that request.\\n\\n"
        if code:
            message += f"PostgreSQL error code: {code}\\n"
        if detail:
            message += f"Details: {detail}\\n\\n"
        message += "Check the Supabase connection, required migrations, table columns, and database permissions."
        messagebox.showerror("Database Error", message)

    def query(self, sql, values=(), fetch=False, commit=None):
        """Single data-access seam for every screen."""
        return db_query(sql, values, fetch, commit)

    def audit(self, action, table, record_id, label, old=None, new=None):
        """Add one row to the audit trail for a change just saved."""
        log_change(
            self.username, self.role, action, table, record_id, label, old, new
        )

    @staticmethod
    def like_contains(text):
        """A LIKE pattern that matches the typed text literally.

        % and _ are wildcards inside LIKE, so searching for "50%" or a
        username with an underscore used to match rows it never named. The
        escape character itself is escaped first, or "\\%" would turn into a
        wildcard again.
        """

        escaped = (
            text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )

        return f"%{escaped}%"

    def purge_unused_event(self, event_id):
        """Delete an Event / Organization once no record refers to it.

        Without this a deleted budget or allocation leaves its event name
        behind in every dropdown. If something still uses the event the
        database refuses and the event is simply kept.
        """
        if not event_id:
            return
        try:
            self.query("DELETE FROM events WHERE event_id=%s", (event_id,), commit=True)
        except Exception:
            pass

    def get_total(self, sql, values=()):

        rows = self.query(sql, values, True)

        return float(rows[0][0] or 0)

    def account_conflict(self, username, school_id, email, exclude_user_id=None):
        """Rows of another account already using this username, School ID or email.

        Create and Edit both use this lookup, so the duplicate rule (and its
        case-insensitive email match) cannot drift between the two forms.
        """

        # Usernames and School IDs are compared case-insensitively and without
        # accidental surrounding spaces, so "Juan" and "juan" cannot both
        # exist and " 2026-ABC-001 " cannot slip past a saved School ID.
        sql = (
            "SELECT user_id FROM users "
            "WHERE (lower(username)=lower(%s) OR lower(school_id)=lower(%s) "
            "OR lower(email)=lower(%s))"
        )

        values = [
            str(username or "").strip(),
            str(school_id or "").strip(),
            str(email or "").strip(),
        ]

        if exclude_user_id is not None:
            sql += " AND user_id<>%s"
            values.append(exclude_user_id)

        return self.query(sql, tuple(values), True)

    def get_or_create_event(self, name):
        """Return the event_id for this Event / Organization name.

        Forms let a user pick an existing event or type a new one, so the
        record is created here once and then reused by every module. The name
        is matched case-insensitively to avoid "ICT Week" and "ict week".
        """

        name = (name or "").strip()

        if not name:
            return None

        rows = self.query(
            "SELECT event_id FROM events WHERE lower(event_name)=lower(%s)",
            (name,),
            True,
        )

        if rows:
            return rows[0][0]

        saved = self.query(
            """
            INSERT INTO events (event_name)
            VALUES (%s)
            RETURNING event_id
            """,
            (name,),
            fetch=True,
            commit=True,
        )

        return saved[0][0] if saved else None

    def parse_amount(self, text):
        """A typed money amount, rounded to centavos.

        Raises ValueError for anything the database cannot hold, including
        "nan" and "inf", which float() would otherwise accept.
        """

        value = float(str(text).replace(",", "").strip())

        if not math.isfinite(value) or abs(value) >= 10**10:
            raise ValueError("Enter a valid amount.")

        return round(value, 2)

    def money(self, value):

        return f"₱{float(value):,.2f}"

    # --- spend helpers that include released liquidations ---

    def allocation_spent(self, allocation_id):
        """Recorded expense total; liquidations are supporting documents, not extra spend."""
        return self.get_total(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses "
            "WHERE allocation_id=%s",
            (allocation_id,),
        )

    def allocation_pending_liquidation_total(self, allocation_id):
        # Only pending unlinked disbursements reserve budget. Linked liquidations
        # support an expense already counted in expenses and must not double count.
        return self.get_total(
            "SELECT COALESCE(SUM(amount), 0) FROM liquidations "
            "WHERE allocation_id=%s AND status='Pending' "
            "AND expense_id IS NULL",
            (allocation_id,),
        )

    def allocation_available(self, allocation_id):
        rows = self.query(
            "SELECT allocated_amount FROM allocations "
            "WHERE allocation_id=%s",
            (allocation_id,), True,
        )
        if not rows:
            return None
        allocated = float(rows[0][0] or 0)
        return allocated - self.allocation_spent(allocation_id) - self.allocation_pending_liquidation_total(allocation_id)

    def make_label(self, parent, text, size=12, bold=False, color=BROWN):

        return ctk.CTkLabel(
            parent,
            text=text,
            font=(FONT, size, "bold" if bold else "normal"),
            text_color=color,
        )

    def make_field_label(self, parent, text):

        return ctk.CTkLabel(
            parent, text=text, font=(FONT, 13, "bold"), text_color=DARK
        )

    def make_entry(self, parent, width=300, show=None, placeholder=""):

        return ctk.CTkEntry(
            parent,
            width=width,
            height=42,
            font=(FONT, 14),
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
            fg_color=FIELD,
            text_color=DARK,
            placeholder_text=placeholder,
            placeholder_text_color=MUTED,
            show=show,
        )

    def restrict_input(self, entry, sanitize, on_change=None):
        """Stop characters that ``sanitize`` would remove from entering.

        Typing is filtered by the entry's validate command, and a custom
        paste handler inserts only the allowed characters, so an invalid
        character never appears and valid text is never cleared.
        """

        def allowed(proposed):
            return sanitize(proposed) == proposed

        try:
            entry.configure(
                validate="key",
                validatecommand=(self.root.register(allowed), "%P"),
            )
        except (tk.TclError, ValueError):
            pass

        def paste(event=None):
            try:
                text = self.root.clipboard_get()
            except tk.TclError:
                return "break"

            cleaned = sanitize(text)

            if not cleaned:
                return "break"

            try:
                if entry.select_present():
                    entry.delete("sel.first", "sel.last")
                entry.insert("insert", cleaned)
            except tk.TclError:
                return "break"

            if on_change is not None:
                on_change()

            return "break"

        entry.bind("<<Paste>>", paste)

    def make_combo(self, parent, values, width=300):

        # Keep the arrow integrated with the field (no separate white block).
        combo = FieldComboBox(
            parent,
            values=values,
            width=width,
            height=42,
            corner_radius=10,
            state="readonly",
            font=(FONT, 14),
            fg_color=FIELD,
            text_color=DARK,
            border_color=BORDER,
            border_width=1,
            button_color=FIELD,
            # No tint behind the arrow: the chevron drawn below is a small
            # canvas, and a square of the field colour over a tinted corner
            # would show as a patch.
            button_hover_color=FIELD,
            dropdown_fg_color=FIELD,
            dropdown_text_color=DARK,
            dropdown_hover_color=LIGHT,
            dropdown_font=(FONT, 14),
        )

        # Make the whole field clickable, not just the small arrow button.
        # CTkComboBox exposes _open_dropdown_menu for its own button command.
        def open_choices(event=None):
            try:
                combo._open_dropdown_menu()
            except (AttributeError, tk.TclError):
                pass
            return "break"

        try:
            combo._entry.bind("<Button-1>", open_choices, add="+")
            combo.bind("<Button-1>", open_choices, add="+")
        except (AttributeError, tk.TclError):
            pass

        # Hide the built-in arrow: customtkinter draws it as a thick canvas
        # stroke that reads as a stray glyph, not a chevron.
        try:
            combo._canvas.itemconfigure("dropdown_arrow", state="hidden")
        except (AttributeError, tk.TclError):
            pass

        # Our own crisp chevron, 15px in from the right edge (field radius
        # plus padding). It shares the field colour, so it never shows a seam.
        arrow = tk.Canvas(
            combo, width=16, height=16, bg=FIELD, highlightthickness=0, cursor="hand2"
        )
        arrow.create_line(
            4,
            6,
            8,
            10,
            12,
            6,
            fill=MUTED,
            width=2,
            capstyle="round",
            joinstyle="round",
        )
        arrow.place(relx=1.0, x=-15, rely=0.5, anchor="center")
        arrow.bind("<Button-1>", open_choices)

        return combo

    def make_button(self, parent, text, command, style=OUTLINE, width=150):

        # Minimal buttons: one filled primary action, outline secondaries, a
        # red danger. Styles are named rather than passed as colours because
        # the palette reuses hex values (light BROWN, MID and GREEN are all
        # "#201B10"), so a colour cannot say which style is wanted.

        if style == DANGER:

            look = {
                "fg_color": RED,
                "hover_color": RED_HOVER,
                "text_color": ON_PRIMARY,
                "border_width": 0,
            }

        elif style == SOLID:

            look = {
                "fg_color": PRIMARY,
                "hover_color": PRIMARY_HOVER,
                "text_color": ON_PRIMARY,
                "border_width": 0,
            }

        else:

            look = {
                "fg_color": CARD,
                "hover_color": LIGHT,
                "text_color": DARK,
                "border_width": 1,
                "border_color": BORDER,
            }

        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            width=width,
            height=40,
            corner_radius=10,
            font=(FONT, 13, "bold"),
            cursor="hand2",
            **look,
        )

    def theme_scrollbars(self):
        """Colour ttk scrollbars from the palette; clam paints them grey."""

        style = ttk.Style()

        for orient in ("Vertical", "Horizontal"):
            style.configure(
                f"{orient}.TScrollbar",
                background=BORDER,
                troughcolor=CARD,
                bordercolor=CARD,
                arrowcolor=MUTED,
                lightcolor=CARD,
                darkcolor=CARD,
            )
            style.map(f"{orient}.TScrollbar", background=[("active", MUTED)])

    def make_card(self, parent):

        # bg_color is what fills the area outside the rounded corners, so it
        # must match the page behind the card.
        return ctk.CTkFrame(
            parent,
            fg_color=CARD,
            bg_color=BG,
            corner_radius=16,
            border_width=1,
            border_color=BORDER,
        )

    def pill(self, parent, text, kind=None, bg=None):
        """Shared compact status badge. Active includes its native UI dot."""
        label = str(text).strip()
        if kind is None:
            kind = PILL_KINDS.get(label.lower(), "grey")
        fill, ink = pill_colors(kind)
        badge = ctk.CTkFrame(
            parent, fg_color=fill, corner_radius=12, width=1, height=24
        )
        badge.pack_propagate(True)
        if label.lower() == "active":
            ctk.CTkFrame(
                badge, width=7, height=7, corner_radius=4, fg_color=ink
            ).pack(side="left", padx=(10, 6), pady=0)
            ctk.CTkLabel(
                badge, text=label, text_color=ink,
                font=(FONT, 11, "bold"), fg_color="transparent", height=24,
            ).pack(side="left", padx=(0, 10), pady=0)
        else:
            ctk.CTkLabel(
                badge, text=label, text_color=ink,
                font=(FONT, 11, "bold"), fg_color="transparent", height=24,
            ).pack(fill="both", expand=True, padx=10, pady=0)
        return badge

    def hero_banner(self, parent=None):
        """Tinted banner card that opens every page (title, lines, actions)."""
        banner = ctk.CTkFrame(
            parent if parent is not None else self.content,
            fg_color=HERO,
            bg_color=BG,
            corner_radius=16,
            border_width=1,
            border_color=HERO_BORDER,
        )
        banner.pack(fill="x", padx=5, pady=(0, 16))
        return banner

    def show_error(self, label, message):

        label.configure(text=message, text_color=RED)

        try:
            # Some error labels are hidden until they have a message, so they
            # do not leave an empty gap in the form.
            if not label.winfo_manager():
                label.grid()
        except tk.TclError:
            pass

    def show_info(self, title, message):

        # Themed read-only detail window, used instead of messagebox.showinfo
        # so a long breakdown can be scrolled instead of being cut off by a
        # native dialog that ignores the app's colours.

        popup = ctk.CTkToplevel(self.root)

        popup.title(title)
        popup.resizable(False, False)
        popup.configure(fg_color=BG)
        popup.transient(self.root)

        card = self.make_card(popup)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(
            card,
            text=title,
            font=(FONT, 18, "bold"),
            text_color=BROWN,
            wraplength=380,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(14, 8))

        body = ctk.CTkTextbox(
            card,
            width=380,
            height=280,
            fg_color=LIGHT,
            text_color=DARK,
            border_width=0,
            font=(FONT, 13),
            wrap="word",
        )

        body.pack(fill="both", expand=True, padx=16)
        body.insert("1.0", message)
        body.configure(state="disabled")

        def close():

            try:
                popup.grab_release()
            except tk.TclError:
                pass

            try:
                popup.destroy()
            except tk.TclError:
                pass

        popup.protocol("WM_DELETE_WINDOW", close)
        popup.bind("<Escape>", lambda event: close())

        self.make_button(card, "Close", close, OUTLINE, 110).pack(pady=12)

        try:
            popup.focus_force()
        except tk.TclError:
            pass

    def ask_confirm(
        self,
        title,
        message,
        yes_text="Yes",
        no_text="No",
        danger=False,
        note=False,
        note_placeholder="",
    ):

        # Custom Yes / No window used instead of messagebox.askyesno.
        #
        # The standard Windows Yes/No box has its X button disabled,
        # so only Yes or No could be clicked. This window can also be
        # closed with the X button or the Escape key (counts as "No").
        #
        # note=True adds an optional Remarks box and returns
        # (confirmed, remarks); otherwise it returns True or False.

        result = {"value": False, "note": ""}

        popup = ctk.CTkToplevel(self.root)

        popup.title(title)
        popup.resizable(False, False)
        popup.configure(fg_color=BG)
        popup.transient(self.root)
        popup.withdraw()

        width = 430

        def close(value):

            result["value"] = value

            if value and note:
                try:
                    result["note"] = entry.get().strip()
                except tk.TclError:
                    result["note"] = ""

            try:
                popup.grab_release()
            except tk.TclError:
                pass

            try:
                popup.destroy()
            except tk.TclError:
                pass

        # The X button and the Escape key both mean "No"

        popup.protocol("WM_DELETE_WINDOW", lambda: close(False))
        popup.bind("<Escape>", lambda event: close(False))

        def take_focus():

            try:
                popup.grab_set()
                popup.lift()
                popup.focus_force()
            except tk.TclError:
                pass

        popup.after(80, take_focus)

        card = self.make_card(popup)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(
            card, text=title, font=(FONT, 18, "bold"), text_color=BROWN
        ).pack(anchor="w", padx=22, pady=(18, 6))

        ctk.CTkFrame(card, height=1, fg_color=BORDER).pack(
            fill="x", padx=22, pady=(0, 10)
        )

        ctk.CTkLabel(
            card,
            text=message,
            font=(FONT, 14),
            text_color=DARK,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", padx=22)

        if note:

            self.make_field_label(card, "Remarks (optional)").pack(
                anchor="w", padx=22, pady=(12, 3)
            )

            entry = self.make_entry(card, 340, placeholder=note_placeholder)
            entry.pack(fill="x", padx=22)

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack(pady=(18, 16))

        self.make_button(
            buttons, yes_text, lambda: close(True), DANGER if danger else SOLID, 130
        ).pack(side="left", padx=5)

        self.make_button(buttons, no_text, lambda: close(False), OUTLINE, 110).pack(
            side="left", padx=5
        )

        # Let the window grow with the content (long message or larger
        # system font) instead of clipping the Remarks box into the buttons.

        popup.update_idletasks()

        # CTk geometry sizes are in unscaled units, so convert the measured
        # pixel height back before handing it over (rounded up, never clipped).

        height = math.ceil(
            popup.winfo_reqheight() / ctk.ScalingTracker.get_window_scaling(popup)
        )

        try:

            self.root.update_idletasks()

            x = self.root.winfo_x() + (self.root.winfo_width() - width) // 2

            y = self.root.winfo_y() + (self.root.winfo_height() - height) // 2

        except tk.TclError:
            x, y = 250, 250

        popup.geometry(f"{width}x{height}+{max(x, 0)}+{max(y, 0)}")
        popup.deiconify()

        self.schedule_animations(popup, 40)

        # Wait here until the window is closed

        self.root.wait_window(popup)

        if note:
            return result["value"], result["note"]

        return result["value"]

    def page_header(self, title, subtitle="", action=None):

        # action (optional) = ("Button text", command), or a list of such
        # tuples when the page needs more than one top-right button.
        # Every page opens with the same tinted banner as the dashboard.

        header = self.hero_banner()

        text_box = ctk.CTkFrame(header, fg_color="transparent")
        text_box.pack(side="left", padx=(24, 0), pady=18)

        ctk.CTkLabel(
            text_box, text=title, font=(FONT, 28, "bold"), text_color=ACCENT_TEXT
        ).pack(anchor="w")

        if subtitle:

            ctk.CTkLabel(
                text_box, text=subtitle, font=(FONT, 13), text_color=MUTED
            ).pack(anchor="w")

        if action:

            if isinstance(action, tuple):
                actions = [action]
            else:
                actions = list(action)

            buttons = ctk.CTkFrame(header, fg_color="transparent")
            buttons.pack(side="right", padx=(10, 24), pady=18)

            # Packed right to left so the primary action ends up rightmost.
            for index, (action_text, action_command) in enumerate(actions):

                primary = index == 0

                ctk.CTkButton(
                    buttons,
                    text=action_text,
                    command=action_command,
                    fg_color=PRIMARY if primary else CARD,
                    hover_color=PRIMARY_HOVER if primary else LIGHT,
                    text_color=ON_PRIMARY if primary else DARK,
                    border_width=0 if primary else 1,
                    border_color=BORDER,
                    height=40,
                    corner_radius=10,
                    font=(FONT, 13, "bold"),
                    cursor="hand2",
                ).pack(side="right", padx=(10, 0))

    def section_title(self, text):

        ctk.CTkLabel(
            self.content, text=text, font=(FONT, 16, "bold"), text_color=ACCENT_TEXT
        ).pack(anchor="w", padx=8, pady=(18, 6))

    def form_card(self, title):

        card = self.make_card(self.content)
        card.pack(fill="x", padx=5, pady=(0, 10))

        ctk.CTkLabel(
            card, text=title, font=(FONT, 17, "bold"), text_color=ACCENT_TEXT
        ).pack(anchor="w", padx=22, pady=(18, 0))

        ctk.CTkFrame(card, height=1, fg_color=BORDER).pack(
            fill="x", padx=22, pady=(10, 6)
        )

        form = ctk.CTkFrame(card, fg_color="transparent")

        form.pack(fill="x", padx=22, pady=(0, 18))

        form.grid_columnconfigure(0, minsize=150)
        form.grid_columnconfigure(1, weight=1)

        return form

    def form_label(self, form, row, text):

        self.make_field_label(form, text).grid(row=row, column=0, sticky="w", pady=8)

    def stat_card(self, parent, column, title, value, color, amount=None):

        card = self.make_card(parent)

        card.grid(row=0, column=column, sticky="nsew", padx=5, pady=5)

        value_label = ctk.CTkLabel(
            card,
            text=value,
            font=(FONT, 21, "bold"),
            text_color=color if color not in (BROWN, DARK) else ACCENT_TEXT,
        )

        value_label.pack(anchor="w", padx=16, pady=(16, 0))

        self.dot_label(card, title, column).pack(anchor="w", padx=16, pady=(0, 14))

        # Animation: count the amount up
        if amount is not None:
            self.animate_money(value_label, amount)

    def dot_label(self, parent, text, index=0, color=None):
        """Small coloured dot followed by a muted caption (KPI card label)."""
        row = ctk.CTkFrame(parent, fg_color="transparent")
        dots = summary_dot_colors()
        ctk.CTkLabel(
            row,
            text="●",
            font=(FONT, 9),
            text_color=color or dots[index % len(dots)],
            width=12,
        ).pack(side="left", padx=(0, 4))
        ctk.CTkLabel(row, text=str(text), font=(FONT, 12), text_color=MUTED).pack(
            side="left"
        )
        return row

    def shorten(self, text, limit):

        text = str(text)

        if len(text) <= limit:
            return text

        return text[: max(limit - 1, 1)] + "…"

    def small_button(self, parent, text, color, hover, text_color, command, width=54):

        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            width=width,
            height=28,
            corner_radius=8,
            fg_color=color,
            hover_color=hover,
            text_color=text_color,
            font=(FONT, 12, "bold"),
            cursor="hand2",
        )

    def pill_heading(self, parent, icon, text):

        # Quiet heading chip used on the User Management cards
        # (the caller places it with pack or grid)

        pill = ctk.CTkFrame(parent, fg_color=LIGHT, corner_radius=8, height=46)

        if icon:
            ctk.CTkLabel(
                pill, text=icon, font=(FONT, 18), text_color=MUTED
            ).pack(side="left", padx=(16, 8), pady=8)

        ctk.CTkLabel(
            pill, text=text, font=(FONT, 16, "bold"), text_color=DARK
        ).pack(side="left", padx=(16 if not icon else 0, 22), pady=8)

        return pill

    def password_field(self, parent, placeholder, block_spaces=False, height=44):

        # Password box with a Show / Hide toggle on the right.
        # Returns (frame, entry). Place the frame, read the entry.
        # ``block_spaces`` is for fields where a NEW password is chosen:
        # spaces are then refused as they are typed or pasted.
        #
        # The toggle is packed BEFORE the entry. Pack gives the first widget
        # its requested space and only then divides what is left, so packing
        # the button last is what used to clip "Show" in narrow columns.

        frame = ctk.CTkFrame(
            parent,
            fg_color=FIELD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
            height=height,
        )

        frame.pack_propagate(False)

        shown = {"visible": False}

        toggle_button = ctk.CTkButton(
            frame,
            text="Show",
            width=64,
            height=28,
            corner_radius=8,
            fg_color=LIGHT,
            hover_color=BORDER,
            text_color=ACCENT_TEXT,
            font=(FONT, 12, "bold"),
            cursor="hand2",
        )

        toggle_button.pack(side="right", padx=(4, 8), pady=8)

        entry = ctk.CTkEntry(
            frame,
            height=max(34, height - 10),
            font=(FONT, 14),
            corner_radius=0,
            border_width=0,
            fg_color=FIELD,
            text_color=DARK,
            placeholder_text=placeholder,
            placeholder_text_color=MUTED,
            show="*",
        )

        entry.pack(side="left", fill="both", expand=True, padx=(10, 4), pady=2)

        if block_spaces:
            self.restrict_input(entry, without_spaces)

        def toggle():

            shown["visible"] = not shown["visible"]

            entry.configure(show="" if shown["visible"] else "*")

            toggle_button.configure(text="Hide" if shown["visible"] else "Show")

            entry.focus_set()

        toggle_button.configure(command=toggle)

        # Border glows with the accent while the box is focused

        frame._bd_cur = BORDER

        entry.bind("<FocusIn>", lambda event: self.tween_border(frame, PRIMARY), add="+")

        entry.bind(
            "<FocusOut>", lambda event: self.tween_border(frame, BORDER, 0.25), add="+"
        )

        return frame, entry

    def password_checklist(self, parent, entries, show_strength=True):

        """Live "Password must contain" checklist for one or more password fields.

        Typing in any of the entries re-evaluates the shared policy, so the
        list can never disagree with what the save handler enforces.
        """

        if not isinstance(entries, (list, tuple)):
            entries = [entries]

        box = ctk.CTkFrame(parent, fg_color="transparent")

        ctk.CTkLabel(
            box,
            text="Password must contain",
            font=(FONT, 12, "bold"),
            text_color=DARK,
        ).pack(anchor="w")

        rows = []
        for text, _test in PASSWORD_RULES:
            row = ctk.CTkLabel(
                box,
                text=f"○  {text}",
                font=(FONT, 11),
                text_color=MUTED,
                justify="left",
                anchor="w",
                wraplength=460,
            )
            row.pack(anchor="w")
            rows.append((row, text))

        strength_label = ctk.CTkLabel(
            box, text="", font=(FONT, 11, "bold"), text_color=MUTED
        )
        if show_strength:
            strength_label.pack(anchor="w", pady=(2, 0))

        def refresh(*_event):

            value = ""
            for widget in entries:
                try:
                    value = widget.get()
                except Exception:
                    continue
                break

            for (label, text), (_label, met) in zip(
                rows, password_rule_checks(value)
            ):
                label.configure(
                    text=f"{'✓' if met else '○'}  {text}",
                    text_color=STATUS_GREEN if met else MUTED,
                )

            if show_strength:
                title = password_strength(value)
                strength_label.configure(
                    text=f"Strength: {title}" if title else "",
                    text_color={
                        "Weak": RED,
                        "Medium": YELLOW,
                        "Strong": STATUS_GREEN,
                    }.get(title, MUTED),
                )

        for widget in entries:
            try:
                widget.bind("<KeyRelease>", refresh, add="+")
            except tk.TclError:
                pass
        refresh()

        return box, refresh

    def confirm_current_password(
        self, message="Enter your current password to continue."
    ):

        """Verify the signed-in account's password before a sensitive change.

        Returns True only when the typed password matches. Closing the window,
        Escape and Cancel all return False. The typed value is never stored,
        displayed, or logged.
        """

        if self.user_id is None:
            return False

        result = {"ok": False}

        popup = ctk.CTkToplevel(self.root)
        popup.title("Confirm Password")
        popup.resizable(False, False)
        popup.configure(fg_color=BG)
        popup.transient(self.root)
        popup.withdraw()
        popup.protocol("WM_DELETE_WINDOW", popup.destroy)
        popup.bind("<Escape>", lambda event: popup.destroy())

        card = self.make_card(popup)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(
            card,
            text="Confirm your password",
            font=(FONT, 18, "bold"),
            text_color=BROWN,
        ).pack(anchor="w", padx=22, pady=(18, 6))

        ctk.CTkFrame(card, height=1, fg_color=BORDER).pack(
            fill="x", padx=22, pady=(0, 10)
        )

        ctk.CTkLabel(
            card,
            text=message,
            font=(FONT, 13),
            text_color=MUTED,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", padx=22)

        frame, entry = self.password_field(card, "Your current password")
        frame.pack(fill="x", padx=22, pady=(12, 0))

        error_label = ctk.CTkLabel(
            card,
            text="",
            font=(FONT, 12),
            text_color=RED,
            wraplength=360,
            justify="left",
        )
        error_label.pack(anchor="w", padx=22, pady=(6, 0))

        def verify():

            typed = entry.get()
            if not typed:
                error_label.configure(text="Enter your current password.")
                entry.focus_set()
                return

            try:
                rows = self.query(
                    "SELECT password FROM users WHERE user_id=%s AND is_active",
                    (self.user_id,),
                    True,
                )
            except Exception:
                error_label.configure(
                    text="Could not check your password right now. Please try again."
                )
                return

            if not rows or not verify_password(rows[0][0], typed):
                error_label.configure(text="That password is incorrect.")
                entry.delete(0, "end")
                entry.focus_set()
                return

            result["ok"] = True
            popup.destroy()

        entry.bind("<Return>", lambda event: verify())

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack(pady=(14, 16))

        self.make_button(buttons, "Continue", verify, SOLID, 120).pack(
            side="left", padx=5
        )
        self.make_button(
            buttons, "Cancel", popup.destroy, OUTLINE, 110
        ).pack(side="left", padx=5)

        popup.update_idletasks()
        height = math.ceil(
            popup.winfo_reqheight() / ctk.ScalingTracker.get_window_scaling(popup)
        )
        width = 430

        try:
            self.root.update_idletasks()
            x = self.root.winfo_x() + (self.root.winfo_width() - width) // 2
            y = self.root.winfo_y() + (self.root.winfo_height() - height) // 2
        except tk.TclError:
            x, y = 250, 250

        popup.geometry(f"{width}x{height}+{max(x, 0)}+{max(y, 0)}")
        popup.deiconify()

        def grab():
            try:
                popup.grab_set()
                entry.focus_set()
            except tk.TclError:
                pass

        popup.after(80, grab)
        self.root.wait_window(popup)

        return result["ok"]

    def pending_request_count(self):

        """Pending budget requests, counted from the database (never cached)."""

        if not self.is_admin():
            return 0

        try:
            return int(
                self.get_total(
                    "SELECT COUNT(*) FROM budget_requests WHERE status='Pending'"
                )
            )
        except Exception:
            return 0

    def refresh_request_badge(self):

        """Update the sidebar badge; it is hidden when nothing is pending."""

        badge = getattr(self, "requests_badge", None)

        if badge is None:
            return

        count = self.pending_request_count()

        try:
            badge.configure(
                text=str(count), fg_color=RED, text_color=ON_PRIMARY
            )
            if count:
                badge.place(relx=1.0, x=-12, rely=0.5, anchor="e")
            else:
                badge.place_forget()
        except tk.TclError:
            pass

    def card_row(self, count, uniform):

        # A row of equal-width summary cards at the top of a page

        row = ctk.CTkFrame(self.content, fg_color="transparent")

        row.pack(fill="x", pady=(0, 10))

        for col in range(count):
            row.grid_columnconfigure(col, weight=1, uniform=uniform)

        return row

    def info_card(
        self,
        parent,
        column,
        icon,
        title,
        tint,
        icon_color,
        amount=None,
        text=None,
        subtitle=None,
        value_color=None,
    ):
        """Render a clean KPI card using the shared light/dark palette.

        The original signature is retained so existing pages and callbacks
        remain unchanged. The icon/tint parameters are intentionally not
        displayed, matching the requested minimal reference design.
        """
        card = ctk.CTkFrame(
            parent,
            fg_color=CARD,
            bg_color=BG,
            corner_radius=16,
            border_width=1,
            border_color=BORDER,
        )
        card.grid(row=0, column=column, sticky="nsew", padx=5, pady=3)

        value_label = ctk.CTkLabel(
            card,
            text=text if text is not None else self.money(0),
            font=(FONT, 21, "bold"),
            text_color=value_color or ACCENT_TEXT,
        )
        value_label.pack(anchor="w", padx=16, pady=(16, 0))

        if amount is not None:
            self.animate_money(value_label, amount)

        self.dot_label(card, title, column).pack(
            anchor="w", padx=16, pady=(0, 14 if not subtitle else 2)
        )

        if subtitle:
            ctk.CTkLabel(
                card, text=subtitle, font=(FONT, 12), text_color=MUTED
            ).pack(anchor="w", padx=16, pady=(0, 14))

        return card

    def card_heading(self, card, title, subtitle=""):

        ctk.CTkLabel(
            card, text=title, font=(FONT, 17, "bold"), text_color=ACCENT_TEXT
        ).pack(anchor="w", padx=22, pady=(20, 2 if subtitle else 10))

        if subtitle:

            ctk.CTkLabel(
                card, text=subtitle, font=(FONT, 12), text_color=MUTED
            ).pack(anchor="w", padx=22, pady=(0, 10))

    def data_table(
        self,
        parent,
        headers,
        weights,
        rows,
        row_actions=None,
        empty_text="No records found.",
        left_cols=(),
        bold_cols=(),
        color_cols=None,
        pill_cols=None,
    ):

        # Dashboard-style table: tinted uppercase header, left-aligned cells,
        # soft zebra rows and coloured pills for status-like words.
        #
        # headers   : column titles (the last one is "Actions" when
        #             row_actions is used)
        # weights   : relative width of every column
        # rows      : list of tuples with the cell texts
        # row_actions(frame, index) : puts buttons in the Actions cell
        # pill_cols : columns drawn as pills (default: any column whose text
        #             is a known status word, e.g. Pending, Approved, Login)
        # left_cols is kept for older callers; every column is left-aligned.

        color_cols = color_cols or {}
        cell_count = len(headers) - (1 if row_actions else 0)

        inner = ctk.CTkFrame(parent, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=(4, 14))

        uid = f"tbl{id(inner)}"

        head = ctk.CTkFrame(inner, fg_color=LIGHT, corner_radius=0)

        head.pack(fill="x")

        for col, weight in enumerate(weights):
            head.grid_columnconfigure(col, weight=weight, uniform=uid)

        for col, heading in enumerate(headers):

            is_action = bool(row_actions) and col == len(headers) - 1

            ctk.CTkLabel(
                head,
                text=str(heading).upper(),
                text_color=MUTED,
                font=(FONT, 11, "bold"),
                height=38,
                anchor="center" if is_action else "w",
            ).grid(row=0, column=col, sticky="ew", padx=(12, 0))

        if not rows:

            ctk.CTkLabel(
                inner, text=empty_text, font=(FONT, 13), text_color=MUTED, height=70
            ).pack(fill="x")

            return inner

        row_frames = []
        action_frames = []

        for index, cells in enumerate(rows):

            row_frame = ctk.CTkFrame(
                inner, fg_color=ROW_ALT if index % 2 else CARD, corner_radius=0
            )

            row_frames.append(row_frame)

            row_frame.pack(fill="x")

            for col, weight in enumerate(weights):
                row_frame.grid_columnconfigure(col, weight=weight, uniform=uid)

            for col, text in enumerate(list(cells)[:cell_count]):

                as_pill = (
                    col in pill_cols
                    if pill_cols is not None
                    else str(text).strip().lower() in PILL_KINDS
                )

                if as_pill:
                    holder = ctk.CTkFrame(row_frame, fg_color="transparent")
                    holder.grid(row=0, column=col, sticky="w", padx=(12, 0), pady=10)
                    self.pill(holder, text).pack()
                    continue

                ctk.CTkLabel(
                    row_frame,
                    text=str(text),
                    text_color=color_cols.get(col, DARK),
                    font=(FONT, 12, "bold" if col in bold_cols else "normal"),
                    height=44,
                    anchor="w",
                ).grid(row=0, column=col, sticky="ew", padx=(12, 0))

            if row_actions:

                actions = ctk.CTkFrame(row_frame, fg_color="transparent")

                actions.grid(row=0, column=len(headers) - 1, pady=8)

                row_actions(actions, index)

                action_frames.append(actions)

            # Hairline between rows.
            ctk.CTkFrame(inner, height=1, fg_color=BORDER, corner_radius=0).pack(
                fill="x"
            )

        if action_frames:

            # Row buttons have a fixed pixel width, so the Actions column keeps
            # at least that much room. Otherwise the last button is clipped on
            # a narrower window.

            need = max(frame.winfo_reqwidth() for frame in action_frames) + 4
            last = len(headers) - 1

            for frame in [head] + row_frames:
                frame.grid_columnconfigure(
                    last, weight=weights[last], uniform=uid, minsize=need
                )

        return inner

    def make_slices(self, rows, limit=5):

        # rows: (name, value). Returns (name, value, color) and
        # groups the smallest ones into "Others".

        cleaned = []

        for name, value in rows:

            value = float(value or 0)

            if value > 0:
                cleaned.append((str(name), value))

        cleaned.sort(key=lambda item: -item[1])

        if len(cleaned) > limit:

            rest = sum(v for _, v in cleaned[limit - 1 :])

            cleaned = cleaned[: limit - 1] + [("Others", rest)]

        return [
            (name, value, CHART_COLORS[i % len(CHART_COLORS)])
            for i, (name, value) in enumerate(cleaned)
        ]

    def donut_chart(self, parent, slices, center_text="", size=190):

        # Donut chart that sweeps in. slices: (name, value, color)

        canvas = tk.Canvas(
            parent, width=size, height=size, bg=CARD, highlightthickness=0
        )

        total = sum(value for _, value, _ in slices)

        pad = 8
        hole = size * 0.29
        center = size / 2

        def draw(progress):

            canvas.delete("all")

            box = (pad, pad, size - pad, size - pad)

            if total <= 0:

                # An empty ring still has to be visible on the card.
                canvas.create_oval(*box, fill=BORDER, outline=BORDER)

            elif progress > 0:

                start = 90
                sweep = 360 * progress

                for _, value, color in slices:

                    extent = -(value / total) * sweep

                    if abs(extent) >= 359.9:

                        canvas.create_oval(*box, fill=color, outline=color)

                    elif abs(extent) > 0.05:

                        canvas.create_arc(
                            *box,
                            start=start,
                            extent=extent,
                            fill=color,
                            outline=CARD,
                            width=2,
                        )

                    start += extent

            canvas.create_oval(
                center - hole,
                center - hole,
                center + hole,
                center + hole,
                fill=CARD,
                outline=CARD,
            )

            if center_text:

                canvas.create_text(
                    center,
                    center,
                    text=center_text,
                    font=(FONT, 16, "bold"),
                    fill=BROWN,
                    justify="center",
                )

        def animate(i=0, steps=30):

            try:

                if not canvas.winfo_exists():
                    return

                draw(self.ease_out(i / steps))

                if i < steps:
                    self.root.after(18, lambda: animate(i + 1, steps))

            except tk.TclError:
                return

        animate()

        return canvas

    def chart_legend(self, parent, slices):

        total = sum(value for _, value, _ in slices)

        legend = ctk.CTkFrame(parent, fg_color="transparent")
        legend.grid_columnconfigure(1, weight=1)

        if not slices:

            ctk.CTkLabel(
                legend, text="No data yet.", font=(FONT, 13), text_color=MUTED
            ).grid(row=0, column=0, columnspan=3, pady=6)

            return legend

        for row, (name, value, color) in enumerate(slices):

            ctk.CTkLabel(legend, text="●", font=(FONT, 18), text_color=color).grid(
                row=row, column=0, sticky="w", padx=(0, 6), pady=4
            )

            info = ctk.CTkFrame(legend, fg_color="transparent")
            info.grid(row=row, column=1, sticky="w", pady=4)

            ctk.CTkLabel(
                info,
                text=self.shorten(name, 22),
                font=(FONT, 13, "bold"),
                text_color=DARK,
            ).pack(anchor="w")

            ctk.CTkLabel(
                info, text=self.money(value), font=(FONT, 12), text_color=MUTED
            ).pack(anchor="w")

            percent = (value / total * 100) if total else 0

            ctk.CTkLabel(
                legend,
                text=f"{percent:.0f}%",
                font=(FONT, 14, "bold"),
                text_color=BROWN,
            ).grid(row=row, column=2, sticky="e", padx=(10, 0))

        return legend

    def bar_chart(self, parent, groups, height=250):

        # Grouped bar chart: allocated (light navy) vs expenses (navy)
        # groups: (label, allocated, expenses)

        canvas = tk.Canvas(parent, height=height, bg=CARD, highlightthickness=0)

        canvas.pack(fill="both", expand=True)

        def short_money(value):

            if value >= 1_000_000:
                return f"{value / 1_000_000:.1f}M".replace(".0M", "M")

            if value >= 1_000:
                return f"{value / 1_000:.0f}k"

            return f"{value:.0f}"

        def nice_max(value):

            if value <= 0:
                return 1

            magnitude = 10 ** math.floor(math.log10(value))

            for step in (1, 2, 2.5, 5, 10):

                if value <= step * magnitude:
                    return step * magnitude

            return 10 * magnitude

        def draw(event=None):

            try:

                canvas.delete("all")

                width = canvas.winfo_width()

                if width < 80:
                    return

                if not groups or max(max(a, s) for _, a, s in groups) <= 0:

                    canvas.create_text(
                        width / 2,
                        height / 2,
                        text="No data to display yet.",
                        font=(FONT, 13),
                        fill=MUTED,
                    )

                    return

                left, right, top, bottom = 52, 14, 14, 34

                plot_w = width - left - right
                plot_h = height - top - bottom

                peak = nice_max(max(max(a, s) for _, a, s in groups))

                for i in range(5):

                    value = peak * i / 4
                    y = top + plot_h - plot_h * i / 4

                    canvas.create_line(left, y, width - right, y, fill=BORDER)

                    canvas.create_text(
                        left - 8,
                        y,
                        text=short_money(value),
                        anchor="e",
                        font=(FONT, 11),
                        fill=MUTED,
                    )

                slot = plot_w / len(groups)
                bar_w = min(slot * 0.28, 34)

                for index, (label, allocated, spent) in enumerate(groups):

                    cx = left + slot * index + slot / 2

                    for shift, value, color in (
                        (-bar_w / 2 - 1, allocated, CHART_COLORS[2]),
                        (bar_w / 2 + 1, spent, PRIMARY),
                    ):

                        bar_h = plot_h * value / peak

                        x0 = cx + shift - bar_w / 2

                        canvas.create_rectangle(
                            x0,
                            top + plot_h - bar_h,
                            x0 + bar_w,
                            top + plot_h,
                            fill=color,
                            outline=color,
                        )

                    canvas.create_text(
                        cx,
                        top + plot_h + 15,
                        text=self.shorten(label, 12),
                        font=(FONT, 11),
                        fill=DARK,
                    )

            except tk.TclError:
                return

        canvas.bind("<Configure>", draw)

        return canvas

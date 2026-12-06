"""Login, account creation, password reset and logout screens."""

from tkinter import messagebox
import sys
import customtkinter as ctk
import tkinter as tk
from database.connection import Error
from config.theme import (
    NAV_ACTIVE,
    NAV_ACTIVE_TEXT,
    NAV_HOVER,
    NAV_TEXT,
    palette,
    FONT,
    ACCENT_TEXT,
    PAGE_TITLES,
    BG,
    BORDER,
    CARD,
    DARK,
    FIELD,
    GOLD_TEXT,
    LIGHT,
    MUTED,
    ON_PRIMARY,
    PRIMARY,
    PRIMARY_HOVER,
    RED,
    SHADOW,
)
from config import preferences
from core import password_reset
from core import login_guard
from core.security import (
    clean_email,
    clean_school_id,
    clean_username,
    email_characters,
    email_problem,
    hash_password,
    letters_and_spaces,
    password_needs_rehash,
    password_problem,
    school_id_problem,
    username_problem,
    verify_password,
    without_spaces,
)
from database.audit import CREATED, UPDATED, log_change
import threading
from ui.widgets.shadow import shadow_image

# Password recovery limits (cooldown, attempts, hourly cap) live in the database,
# see core/password_reset.py, so rebuilding this screen never resets them.

# One column of the sign-up / recovery forms. The card sizes itself from
# these fields, so both screens keep the same measure.
AUTH_FIELD_WIDTH = 250
AUTH_WRAP = AUTH_FIELD_WIDTH * 2 - 20

# Login card target sizes on a standard desktop window (do not shrink).
LOGIN_CARD_WIDTH = 440
LOGIN_CARD_PAD = 40
LOGIN_FIELD_HEIGHT = 50
LOGIN_LOGO_SIZE = 84
# Room around the card for its soft shadow.
LOGIN_SHADOW_MARGIN = 28


class AuthenticationView:
    def set_active(self, key, on_done=None):

        self.current_page_key = key
        self.nav_active_key = key

        # The compact top bar shows the page the user is on.
        title = getattr(self, "top_page_title", None)

        if title is not None:
            try:
                title.configure(text=PAGE_TITLES.get(key, key.title()))
            except tk.TclError:
                pass

        for name, button in self.nav_buttons.items():
            try:
                if name == key:
                    button.configure(
                        fg_color=NAV_ACTIVE,
                        hover_color=NAV_ACTIVE,
                        text_color=NAV_ACTIVE_TEXT,
                    )
                else:
                    button.configure(
                        fg_color="transparent",
                        hover_color=NAV_HOVER,
                        text_color=NAV_TEXT,
                    )
                icons = self.nav_icon_images.get(name)
                if icons:
                    button.configure(image=icons[name == key])
            except tk.TclError:
                pass

        if on_done is not None:
            on_done()

    # Every new page path resets the nav marker state so a page reload
    # (for example after a save) does not keep the old marker gliding.

    def reset_nav_state(self):

        self.nav_active_key = None
        self.nav_ind_y = None
        self.nav_job = None
        self.nav_glide = None
        self.nav_indicator = None

        if self.user_id is None:
            self.show_login()
            return

    def show_login(self):

        self.clear_screen()

        self.root.title("FundTrack | Login")
        self.root.unbind("<Return>")

        self._login_pending = False

        # Approved target sizes (see the login specification): do not shrink.
        card_width = LOGIN_CARD_WIDTH
        pad = LOGIN_CARD_PAD
        field_height = LOGIN_FIELD_HEIGHT

        # Simple centered login screen: no side panel and no copyright line.
        main = ctk.CTkFrame(self.root, fg_color=BG, corner_radius=0)
        main.pack(fill="both", expand=True)

        # Tk cannot blur, so the soft shadow is a picture (see
        # ui/widgets/shadow.py) shown behind the card. ``shadow`` is the frame
        # that is placed, animated and shaken; the white card sits inside it
        # with a margin, and every control lives in the card.
        shadow = ctk.CTkFrame(main, fg_color=BG, bg_color=BG, corner_radius=0)

        # The card sizes itself from its content (no fixed height), so a
        # shorter window can never clip a field or the footer.
        shadow.place(relx=0.5, rely=0.5, anchor="center")

        shadow_label = tk.Label(shadow, bd=0, highlightthickness=0, bg=BG)
        shadow_label.place(x=0, y=0)

        login_card = ctk.CTkFrame(
            shadow,
            fg_color=CARD,
            bg_color=BG,
            corner_radius=18,
            border_width=1,
            border_color=BORDER,
        )
        login_card.pack(padx=LOGIN_SHADOW_MARGIN, pady=LOGIN_SHADOW_MARGIN)

        self.login_card = shadow
        self.paint_login_shadow(shadow, shadow_label, login_card)
        shadow.bind(
            "<Configure>",
            lambda event: self.paint_login_shadow(shadow, shadow_label, login_card),
            add="+",
        )

        # An empty strip that holds the card at its target width. A frame that
        # sizes itself from its children would otherwise collapse to the
        # width of its widest label (the cause of the earlier small card).
        strut = ctk.CTkFrame(login_card, fg_color="transparent", width=card_width, height=1)
        strut.pack()

        # BRAND: logo above the name, school below, all centered

        self.add_college_logo(login_card, size=LOGIN_LOGO_SIZE).pack(pady=(32, 10))

        ctk.CTkLabel(
            login_card, text="FundTrack", font=(FONT, 24, "bold"), text_color=DARK
        ).pack()

        ctk.CTkLabel(
            login_card,
            text="Marikina Polytechnic College",
            font=(FONT, 13),
            text_color=MUTED,
        ).pack(pady=(2, 0))

        # WELCOME

        ctk.CTkLabel(
            login_card, text="Welcome back", font=(FONT, 28, "bold"), text_color=DARK
        ).pack(pady=(24, 2))

        ctk.CTkLabel(
            login_card,
            text="Log in to the school budget monitoring system.",
            font=(FONT, 13),
            text_color=MUTED,
        ).pack()

        # FORM

        form = ctk.CTkFrame(login_card, fg_color="transparent")
        form.pack(fill="x", padx=pad, pady=(24, 0))

        self.make_field_label(form, "Email or Username").pack(anchor="w", pady=(0, 6))

        self.login_username = ctk.CTkEntry(
            form,
            height=field_height,
            font=(FONT, 14),
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
            fg_color=FIELD,
            text_color=DARK,
            placeholder_text="Your email or username",
            placeholder_text_color=MUTED,
        )
        self.login_username.pack(fill="x", pady=(0, 18))

        self.make_field_label(form, "Password").pack(anchor="w", pady=(0, 6))

        password_frame, self.login_password = self.password_field(
            form, "Your password", height=field_height
        )
        password_frame.pack(fill="x")

        # REMEMBER ME (left) AND FORGOT PASSWORD (right) ON ONE ROW

        remembered = preferences.remembered_identifier()

        self.remember_var = ctk.BooleanVar(value=bool(remembered))

        options = ctk.CTkFrame(form, fg_color="transparent")
        options.pack(fill="x", pady=(16, 2))

        ctk.CTkButton(
            options,
            text="Forgot password?",
            command=self.show_forgot_password,
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=ACCENT_TEXT,
            font=(FONT, 13, "bold"),
            height=26,
            width=130,
            cursor="hand2",
        ).pack(side="right")

        ctk.CTkCheckBox(
            options,
            text="Remember me",
            variable=self.remember_var,
            onvalue=True,
            offvalue=False,
            font=(FONT, 13),
            text_color=DARK,
            fg_color=PRIMARY,
            hover_color=PRIMARY_HOVER,
            border_color=MUTED,
            border_width=2,
            checkbox_width=20,
            checkbox_height=20,
            corner_radius=4,
            height=26,
            cursor="hand2",
        ).pack(side="left")

        # ERROR MESSAGE

        self.login_error = ctk.CTkLabel(
            form,
            text="",
            text_color=RED,
            font=(FONT, 12),
            wraplength=card_width - 2 * pad,
            justify="left",
        )
        self.login_error.pack(anchor="w", pady=(8, 10))

        # LOGIN BUTTON

        self.login_button = ctk.CTkButton(
            login_card,
            text="Log in",
            command=self.login,
            height=field_height,
            corner_radius=10,
            fg_color=PRIMARY,
            hover_color=PRIMARY_HOVER,
            text_color=ON_PRIMARY,
            font=(FONT, 16, "bold"),
            cursor="hand2",
        )
        self.login_button.pack(fill="x", padx=pad, pady=(2, 0))
        self.login_button._wiggle = True

        # CREATE ACCOUNT, one centered line

        footer = ctk.CTkFrame(login_card, fg_color="transparent")
        footer.pack(pady=(18, 0))

        ctk.CTkLabel(
            footer, text="New to FundTrack?", font=(FONT, 13), text_color=MUTED
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="Create an account",
            command=self.show_register,
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=ACCENT_TEXT,
            font=(FONT, 13, "bold"),
            height=24,
            width=130,
            cursor="hand2",
        ).pack(side="left", padx=(2, 0))

        # TERMS AND PRIVACY POLICY (centered, clickable, no copyright line)

        legal = ctk.CTkFrame(login_card, fg_color="transparent")
        legal.pack(pady=(16, 30))

        ctk.CTkLabel(
            legal,
            text="By using this service, you agree to the",
            font=(FONT, 11),
            text_color=MUTED,
        ).pack()

        ctk.CTkButton(
            legal,
            text="MPC Online Services Terms of Use and Privacy Policy",
            command=self.show_terms,
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=ACCENT_TEXT,
            font=ctk.CTkFont(family=FONT, size=11, weight="bold", underline=True),
            height=22,
            width=10,
            cursor="hand2",
        ).pack()

        # SAVED EMAIL / USERNAME SUGGESTIONS

        self.setup_identifier_suggestions(login_card, form)

        # Remember me decides whether this identifier is saved after a
        # successful sign-in (see authenticate_login). It never saves a
        # password or token.

        # A remembered identifier is prefilled; a password never is.

        if remembered:
            self.login_username.insert(0, remembered)
            self.login_password.focus_set()
        else:
            self.login_username.focus_set()

        # ANIMATION, RESPONSIVE LAYOUT AND ENTER KEY

        self._login_animating = True
        self._login_scroll = 0
        self._login_scroll_low = None

        self.slide_in(
            shadow, relx=0.5, start_rely=0.56, end_rely=0.5, duration=450
        )

        def animation_done():
            self._login_animating = False
            self.fit_login_card(main, shadow, strut, pad)

        self.root.after(500, animation_done)

        main.bind(
            "<Configure>",
            lambda event: self.fit_login_card(main, shadow, strut, pad),
            add="+",
        )
        self.root.bind("<Return>", lambda event: self.press_login())

    def paint_login_shadow(self, shadow, label, card):
        """Redraw the card's shadow whenever the card changes size."""

        try:
            if not shadow.winfo_exists():
                return

            width, height = shadow.winfo_width(), shadow.winfo_height()
            box = (card.winfo_x(), card.winfo_y(), card.winfo_width(), card.winfo_height())

            if width < 50 or box[2] < 50:
                return

            key = (width, height, box, self.theme_mode)
            if getattr(label, "_shadow_key", None) == key:
                return
            label._shadow_key = key

            try:
                scale = float(ctk.ScalingTracker.get_widget_scaling(shadow))
            except (AttributeError, TypeError, ValueError):
                scale = 1.0

            image, corner = shadow_image(
                (width, height),
                box,
                page=BG,
                tint=SHADOW,
                alpha=120 if self.theme_mode == "dark" else 46,
                radius=int(18 * scale),
                offset=int(7 * scale),
                blur=max(int(8 * scale), 1),
            )

            from PIL import ImageTk

            photo = ImageTk.PhotoImage(image)
            label.configure(image=photo)
            label.image = photo  # keep a reference or Tk drops the picture
            label.place(x=0, y=0)
            card.configure(bg_color=corner)
        except (tk.TclError, AttributeError, ValueError, ImportError):
            return

    def fit_login_card(self, main, card, strut, pad):
        """Keep the card inside the window without shrinking its controls.

        A narrow window reduces the outer margin first and only then the card
        width; a short window keeps every control at full size and lets the
        mouse wheel scroll the card instead.
        """

        if self._login_animating:
            return

        try:
            if not card.winfo_exists():
                return

            width = max(main.winfo_width(), 1)
            height = max(main.winfo_height(), 1)

            target = min(
                LOGIN_CARD_WIDTH, max(width - 24 - 2 * LOGIN_SHADOW_MARGIN, 320)
            )
            if int(strut.cget("width")) != target:
                strut.configure(width=target)
                self.login_error.configure(wraplength=max(target - 2 * pad, 200))

            needed = card.winfo_reqheight()

            if needed + 24 <= height:
                self._login_scroll = 0
                card.place_configure(relx=0.5, rely=0.5, anchor="center", y=0)
                self._login_scroll_low = None
                return

            low = height - needed - 12
            self._login_scroll_low = low
            self._login_scroll = min(12, max(low, self._login_scroll))
            card.place_configure(
                relx=0.5, rely=0, anchor="n", y=int(self._login_scroll)
            )

            # Bound once and added to (never replacing) other wheel handlers.
            if not getattr(self, "_login_wheel_bound", False):
                self._login_wheel_bound = True
                self.root.bind_all("<MouseWheel>", self.login_wheel, add="+")

        except (tk.TclError, AttributeError, ValueError):
            return

    def login_wheel(self, event):
        """Scroll the login card when the window is too short to show it."""

        low = getattr(self, "_login_scroll_low", None)
        card = getattr(self, "login_card", None)

        if low is None or card is None:
            return

        step = 40 if event.delta > 0 else -40
        self._login_scroll = min(12, max(low, self._login_scroll + step))

        try:
            card.place_configure(y=int(self._login_scroll))
        except tk.TclError:
            pass

    def setup_identifier_suggestions(self, card, form):
        """A Gmail-style list of identifiers saved on this device.

        Opens when the Email or Username box is focused or typed in, floats
        over the card (it does not move the password field), and lists only
        identifiers saved by the current operating-system user. Each row has
        a button that removes it.
        """

        entry = self.login_username
        panel = ctk.CTkFrame(
            card,
            fg_color=CARD,
            bg_color=CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
        )
        state = {"hide_job": None}

        def hide(event=None):
            state["hide_job"] = None
            try:
                panel.place_forget()
            except tk.TclError:
                pass

        def hide_soon(event=None):
            # Short delay so a click on a suggestion lands before it closes.
            try:
                state["hide_job"] = self.root.after(180, hide)
            except tk.TclError:
                pass

        def pick(value):
            entry.delete(0, "end")
            entry.insert(0, value)
            hide()
            self.login_password.focus_set()

        def remove(value):
            preferences.forget(value)
            show()

        def show(event=None):
            if state["hide_job"] is not None:
                try:
                    self.root.after_cancel(state["hide_job"])
                except (tk.TclError, ValueError):
                    pass
                state["hide_job"] = None

            try:
                items = preferences.suggestions(entry.get())[:5]

                for child in panel.winfo_children():
                    child.destroy()

                if not items:
                    hide()
                    return

                for value in items:
                    row = ctk.CTkFrame(panel, fg_color="transparent")
                    row.pack(fill="x", padx=4, pady=(3, 0))

                    ctk.CTkButton(
                        row,
                        text=value,
                        anchor="w",
                        command=lambda v=value: pick(v),
                        fg_color="transparent",
                        hover_color=LIGHT,
                        text_color=DARK,
                        font=(FONT, 13),
                        height=34,
                        cursor="hand2",
                    ).pack(side="left", fill="x", expand=True)

                    ctk.CTkButton(
                        row,
                        text="✕",
                        width=30,
                        height=30,
                        command=lambda v=value: remove(v),
                        fg_color="transparent",
                        hover_color=LIGHT,
                        text_color=MUTED,
                        font=(FONT, 12, "bold"),
                        cursor="hand2",
                    ).pack(side="right")

                ctk.CTkFrame(panel, fg_color="transparent", height=3).pack()

                card.update_idletasks()
                x = entry.winfo_rootx() - card.winfo_rootx()
                y = entry.winfo_rooty() - card.winfo_rooty() + entry.winfo_height() + 2
                panel.place(x=x, y=y, width=entry.winfo_width())
                panel.lift()
            except tk.TclError:
                return

        entry.bind("<FocusIn>", show, add="+")
        entry.bind("<KeyRelease>", show, add="+")
        entry.bind("<FocusOut>", hide_soon, add="+")
        entry.bind("<Escape>", hide, add="+")
        self.login_password.bind("<FocusIn>", hide, add="+")

    def show_terms(self):
        """Terms of Use and Privacy Policy in the themed, scrollable window."""

        self.show_info(
            "MPC Online Services Terms of Use and Privacy Policy",
            "TERMS OF USE\n"
            "FundTrack is the budget monitoring system of Marikina Polytechnic "
            "College. Use it only for school budget planning, allocation, "
            "expense and liquidation work that your role allows. Keep your "
            "username and password to yourself, and log out on shared "
            "computers. Records you enter must be accurate; every change is "
            "kept in the audit trail. Accounts that misuse the system may be "
            "disabled by an administrator.\n\n"
            "PRIVACY POLICY\n"
            "FundTrack keeps the details you give when registering (name, "
            "school ID, department, course and year level, email and "
            "username) and a record of your actions in the system. Passwords "
            "are stored only as salted hashes and are never shown to anyone. "
            "Your details are used to run the system, to send password "
            "recovery codes, and for school audit purposes; they are not "
            "sold or shared outside the college. "
            "The login screen can remember your email or username on this "
            "computer so it can suggest it next time; it never saves your "
            "password. Remove a saved entry with the \u2715 beside it.\n\n"
            "Questions about your account or data go to your FundTrack "
            "administrator.",
        )

    def login_failed(self, message, focus=None):

        # Shows the error and shakes the login card

        self.show_error(self.login_error, message)

        if self.login_card is not None:
            self.shake(self.login_card)

        if focus is not None:
            focus.focus_set()

    def set_login_busy(self, busy):
        """Disable the Log in button while a sign-in request is running."""

        self._login_pending = busy

        try:
            self.login_button.configure(
                state="disabled" if busy else "normal",
                text="Logging in…" if busy else "Log in",
            )
        except (AttributeError, tk.TclError, RuntimeError):
            # The button is gone once a successful sign-in opens the dashboard.
            pass

    def login(self):

        # A second click or Enter press during a sign-in is ignored.
        if self._login_pending:
            return

        username = self.login_username.get().strip()
        # The password is never trimmed: spaces are part of it.
        password = self.login_password.get()

        self.login_error.configure(text="")

        # CHECK EMPTY USERNAME

        if not username:

            self.login_failed(
                "Please enter your email or username.", self.login_username
            )
            return

        # CHECK EMPTY PASSWORD

        if not password:

            self.login_failed("Please enter your password.", self.login_password)
            return

        # CHECK USERNAME LENGTH

        if len(username) > 255:

            self.login_failed(
                "Email or username must be 255 characters or fewer.",
                self.login_username,
            )
            return

        self.set_login_busy(True)
        # The sign-in below blocks the window, so paint the disabled
        # "Logging in…" button first.
        try:
            self.root.update_idletasks()
        except tk.TclError:
            pass

        try:
            self.authenticate_login(username, password)
        finally:
            self.set_login_busy(False)

    def authenticate_login(self, username, password):

        try:

            # Repeated failures are counted in the database, so closing and
            # reopening the application does not reset the lockout.
            locked = login_guard.lock_remaining(username)

            if locked:

                self.login_failed(login_guard.message(locked), self.login_password)
                return

            # GET USER ACCOUNT FROM DATABASE
            # Username wins, then email, so one account is always picked:
            # a single OR query could return either row and match the
            # password against the wrong one.

            rows = self.query(
                """SELECT user_id, username, password, role, is_active
                   FROM users WHERE username=%s LIMIT 1""",
                (username,),
                True,
            )

            if not rows:

                rows = self.query(
                    """SELECT user_id, username, password, role, is_active
                       FROM users WHERE lower(email)=lower(%s) LIMIT 1""",
                    (username,),
                    True,
                )

            # CHECK IF USER EXISTS

            if not rows:

                minutes = login_guard.record_failure(username)
                self.login_failed(
                    login_guard.message(minutes)
                    if minutes
                    else "Incorrect username or password."
                )
                return

            user_id, saved_username, saved_password, role, is_active = rows[0]

            # CHECK PASSWORD

            if not verify_password(saved_password, password):

                minutes = login_guard.record_failure(username)
                self.login_failed(
                    login_guard.message(minutes)
                    if minutes
                    else "Incorrect username or password.",
                    self.login_password,
                )
                return

            # An account an administrator switched off keeps its records but
            # cannot start a session.

            if is_active is False:

                self.login_failed(
                    "This account is inactive. Contact an administrator."
                )
                return

            # UPGRADE LEGACY HASHES (UNSALTED SHA-256 OR PLAIN TEXT) ON SUCCESS

            if password_needs_rehash(saved_password):

                self.query(
                    "UPDATE users SET password=%s WHERE user_id=%s",
                    (hash_password(password), user_id),
                )

            # REMEMBER ME
            # The account is checked directly against the database and no
            # session token is issued, so there is no safe way to keep the
            # user signed in across restarts (storing a password or token for
            # that would be unsafe). The checkbox therefore saves only the
            # email or username typed, after this successful sign-in, in this
            # Windows user's own settings folder, and offers it as a
            # suggestion next time. Unticked: nothing new is saved; a saved
            # entry can be removed with its x in the suggestion list.

            if self.remember_var.get():
                preferences.remember(username)

            # SAVE USER SESSION

            self.root.unbind("<Return>")

            self.user_id = user_id
            self.username = saved_username
            self.role = role

            # A good sign-in clears the failure count, then the idle countdown
            # starts (click and key tracking is bound once in ui/app.py).
            login_guard.record_success(saved_username)
            self.session_start()

            self.audit("Login", "Sessions", user_id, f"Login: {saved_username}")

            # OPEN DASHBOARD

            self.show_dashboard()

        except Error as error:

            self.show_error(
                self.login_error,
                "Could not reach the database. Check your internet connection "
                "and try again.",
            )

            self.db_error(error)

    # ------------------------------------------------------------------
    # Login, Create Account and Password Recovery share one centered,
    # self-sizing card: it measures its own content, so a longer form
    # can never clip no matter the window size.
    # ------------------------------------------------------------------

    @staticmethod
    def auth_gap(col):
        # Even space between the two card columns.
        return (0, 10) if col == 0 else (10, 0)

    def auth_card(self, heading, subtitle):

        main = ctk.CTkFrame(self.root, fg_color=BG, corner_radius=0)
        main.pack(fill="both", expand=True)

        # A solid background (not "transparent") so the rounded card corners
        # are painted with the page color instead of a guessed default.
        center = ctk.CTkFrame(main, fg_color=BG)
        center.place(relx=0.5, rely=0.5, anchor="center")
        self.slide_in(center, relx=0.5, start_rely=0.54, end_rely=0.5, duration=450)

        card = ctk.CTkFrame(
            center,
            fg_color=CARD,
            bg_color=BG,
            corner_radius=18,
            border_width=1,
            border_color=BORDER,
        )
        card.pack()

        ctk.CTkLabel(
            card,
            text=heading,
            font=(FONT, 26, "bold"),
            text_color=DARK,
            anchor="w",
        ).pack(fill="x", padx=36, pady=(24, 2))

        ctk.CTkLabel(
            card,
            text=subtitle,
            font=(FONT, 13),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=AUTH_WRAP,
        ).pack(fill="x", padx=36, pady=(0, 14))

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=36)
        form.grid_columnconfigure(0, weight=1, uniform="auth_cols")
        form.grid_columnconfigure(1, weight=1, uniform="auth_cols")

        return card, form

    def auth_field_label(self, form, text, row, col, colspan=1):

        self.make_field_label(form, text).grid(
            row=row,
            column=col,
            columnspan=colspan,
            sticky="w",
            padx=self.auth_gap(col) if colspan == 1 else 0,
            pady=(0, 5),
        )

    def auth_hint(self, form, text, row, col, colspan=1):
        """Small helper text on a field's label row, right-aligned."""

        hint = ctk.CTkLabel(form, text=text, font=(FONT, 11), text_color=MUTED)
        hint.grid(
            row=row,
            column=col,
            columnspan=colspan,
            sticky="e",
            padx=self.auth_gap(col) if colspan == 1 else 0,
            pady=(0, 5),
        )
        return hint

    def auth_primary_button(self, form, text, command, row):

        ctk.CTkButton(
            form,
            text=text,
            command=command,
            height=48,
            corner_radius=10,
            fg_color=PRIMARY,
            hover_color=PRIMARY_HOVER,
            text_color=ON_PRIMARY,
            font=(FONT, 14, "bold"),
            cursor="hand2",
        ).grid(row=row, column=0, columnspan=2, sticky="ew", pady=(12, 12))

    def auth_footer(self, card, question, link_text, command):

        footer = ctk.CTkFrame(card, fg_color="transparent")
        footer.pack(fill="x", padx=36, pady=(0, 24))

        ctk.CTkLabel(
            footer, text=question, font=(FONT, 13), text_color=MUTED
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text=link_text,
            command=command,
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=GOLD_TEXT,
            font=(FONT, 13, "bold"),
            height=24,
            width=54,
            cursor="hand2",
        ).pack(side="left", padx=(4, 0))

    def auth_add_field(self, form, label, row, col, colspan=1, placeholder=""):

        self.auth_field_label(form, label, row * 2, col, colspan)

        widget = self.make_entry(form, width=AUTH_FIELD_WIDTH, placeholder=placeholder)
        widget.grid(
            row=row * 2 + 1,
            column=col,
            columnspan=colspan,
            sticky="ew",
            padx=self.auth_gap(col) if colspan == 1 else 0,
            pady=(0, 12),
        )
        return widget

    def auth_helper(self, form, text, row):

        ctk.CTkLabel(
            form, text=text, font=(FONT, 12), text_color=MUTED
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=(7, 0))

    def auth_error(self, form, row):

        label = ctk.CTkLabel(
            form,
            text="",
            text_color=RED,
            font=(FONT, 12),
            wraplength=AUTH_WRAP,
            justify="left",
        )
        label.grid(row=row, column=0, columnspan=2, sticky="w", pady=(4, 0))
        label.grid_remove()  # no empty gap until there is something to say
        return label

    def show_register(self):

        self.clear_screen()
        self.root.title("FundTrack | Create Account")
        self.root.unbind("<Return>")
        self.root.unbind("<space>")

        card, form = self.auth_card(
            "Create your account",
            "A few details help us connect your budget activity to the right profile.",
        )

        full_name = self.auth_add_field(
            form, "Full name", 0, 0, 2, "Juan Dela Cruz"
        )
        # Numbers and symbols are blocked as they are typed or pasted.
        self.restrict_input(full_name, letters_and_spaces)
        self.auth_hint(form, "Letters and spaces only.", 0, 0, 2)
        school_id = self.auth_add_field(
            form, "School ID", 1, 0, placeholder="e.g., 2026-ABC-001"
        )

        # School IDs are stored uppercase: lowercase typing is converted as it
        # happens. Spaces and other special characters are left in place so the
        # save step can reject them with a clear message.
        def upper_school_id(event=None):
            try:
                current = school_id.get()
            except Exception:
                return
            cleaned = current.upper()
            if cleaned != current:
                school_id.delete(0, "end")
                school_id.insert(0, cleaned)

        school_id.bind("<KeyRelease>", upper_school_id, add="+")

        self.auth_field_label(form, "I am a", 2, 1)
        # Admin is deliberately absent: a public sign-up form must not be
        # able to grant itself administrative access. Admins are created
        # from the Users screen, which only an Admin can open.
        role = self.make_combo(form, ["Student", "Staff"], AUTH_FIELD_WIDTH)
        role.grid(row=3, column=1, sticky="ew", padx=self.auth_gap(1), pady=(0, 12))
        role.set("Student")

        # Profile details asked once, at registration, so the account always
        # knows which department and course/year the student belongs to.
        department = self.auth_add_field(
            form, "Department", 2, 0, placeholder="Information Technology"
        )
        self.restrict_input(department, letters_and_spaces)
        self.auth_hint(form, "Letters and spaces only.", 4, 0)
        course = self.auth_add_field(
            form, "Course & Year Level", 2, 1, placeholder="e.g. BSIT 2nd Year / Faculty"
        )
        username = self.auth_add_field(
            form, "Username", 3, 0, placeholder="juan.delacruz"
        )
        # Spaces are refused at input time; the other username rules are the
        # project's existing ones and still run before saving.
        self.restrict_input(username, without_spaces)

        email = self.auth_add_field(
            form, "Email", 3, 1, placeholder="juan.delacruz@example.com"
        )
        email_hint = self.auth_hint(form, "Enter a valid email address.", 6, 1)

        def email_feedback(event=None):
            valid = not email_problem(email.get())
            email_hint.configure(
                text="Email format looks correct."
                if valid
                else "Enter a valid email address.",
                text_color=ACCENT_TEXT if valid else MUTED,
            )

        self.restrict_input(email, email_characters, on_change=email_feedback)
        email.bind("<KeyRelease>", email_feedback, add="+")

        self.auth_field_label(form, "Password", 8, 0)
        self.auth_field_label(form, "Confirm password", 8, 1)

        password_box, password = self.password_field(
            form, "", block_spaces=True
        )
        password_box.grid(row=9, column=0, sticky="ew", padx=self.auth_gap(0))

        confirm_box, confirm = self.password_field(form, "", block_spaces=True)
        confirm_box.grid(row=9, column=1, sticky="ew", padx=self.auth_gap(1))

        # Live "Password must contain" checklist, evaluated with the same
        # policy the save handler (and the server side) enforces.
        checklist, _refresh_checklist = self.password_checklist(
            form, [password, confirm]
        )
        checklist.grid(row=10, column=0, columnspan=2, sticky="w", pady=(4, 0))

        error_label = self.auth_error(form, 11)

        def register():
            name = clean_username(username.get())
            full = full_name.get().strip()
            sid = clean_school_id(school_id.get())
            selected_role = role.get()
            mail = clean_email(email.get())
            dept = department.get().strip()
            course_level = course.get().strip()
            secret = password.get()
            confirm_secret = confirm.get()
            error_label.configure(text="")

            if not all(
                [
                    full,
                    sid,
                    selected_role,
                    name,
                    mail,
                    dept,
                    course_level,
                    secret,
                    confirm_secret,
                ]
            ):
                self.show_error(error_label, "Please complete all required fields.")
                return
            if len(full) > 150:
                self.show_error(
                    error_label, "Full Name must be 150 characters or fewer."
                )
                full_name.focus_set()
                return
            # Second layer of protection: the fields already block these
            # characters, and nothing invalid is sent to the database either.
            if letters_and_spaces(full) != full:
                self.show_error(
                    error_label, "Full Name can contain letters and spaces only."
                )
                full_name.focus_set()
                return
            if letters_and_spaces(dept) != dept:
                self.show_error(
                    error_label, "Department can contain letters and spaces only."
                )
                department.focus_set()
                return
            problem = school_id_problem(sid)
            if problem:
                self.show_error(error_label, problem)
                school_id.focus_set()
                return
            if len(dept) > 120 or len(course_level) > 120:
                self.show_error(
                    error_label,
                    "Department and Course & Year Level must be 120 characters or fewer.",
                )
                return
            problem = username_problem(name)
            if problem:
                self.show_error(error_label, problem)
                username.focus_set()
                return
            problem = email_problem(mail)
            if problem:
                self.show_error(error_label, problem)
                email.focus_set()
                return
            if selected_role not in ["Student", "Staff"]:
                self.show_error(error_label, "Please select a valid account role.")
                return
            problem = password_problem(secret, name, mail)
            if problem:
                self.show_error(error_label, problem)
                password.focus_set()
                return
            if secret != confirm_secret:
                self.show_error(error_label, "Passwords do not match.")
                confirm.focus_set()
                return

            try:
                # Each duplicate is reported on its own field, so the user
                # knows exactly what to change. Comparisons ignore case and
                # accidental surrounding spaces.
                duplicate = self.query(
                    "SELECT user_id FROM users WHERE lower(username)=lower(%s)",
                    (name,),
                    True,
                )
                if duplicate:
                    self.show_error(
                        error_label,
                        f"The username '{name}' is already taken. "
                        "Choose a different one.",
                    )
                    username.focus_set()
                    return

                duplicate = self.query(
                    "SELECT user_id FROM users WHERE lower(email)=lower(%s)",
                    (mail,),
                    True,
                )
                if duplicate:
                    self.show_error(
                        error_label,
                        "That email address is already registered to another "
                        "account.",
                    )
                    email.focus_set()
                    return

                duplicate = self.query(
                    "SELECT user_id FROM users WHERE lower(school_id)=lower(%s)",
                    (sid,),
                    True,
                )
                if duplicate:
                    self.show_error(
                        error_label,
                        f"School ID '{sid}' is already registered to another "
                        "account.",
                    )
                    school_id.focus_set()
                    return
                created = self.query(
                    """
                    INSERT INTO users
                        (full_name, school_id, role, username, email, password,
                         department, course_year, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING user_id
                """,
                    (
                        full,
                        sid,
                        selected_role,
                        name,
                        mail,
                        hash_password(secret),
                        dept,
                        course_level,
                        # Anyone can pick "Staff" here, and Staff can record
                        # expenses, so an administrator switches it on first.
                        selected_role != "Staff",
                    ),
                    fetch=True,
                    commit=True,
                )

                # There is no session yet, so the new account is the actor:
                # registering is itself an account creation worth recording.

                if created:

                    log_change(
                        name,
                        selected_role,
                        CREATED,
                        "Users",
                        created[0][0],
                        f"User {name}",
                        None,
                        {
                            "Full Name": full,
                            "Username": name,
                            "Role": selected_role,
                            "Email": mail,
                            "School ID": sid,
                            "Department": dept,
                            "Course & Year Level": course_level,
                        },
                    )

                if selected_role == "Staff":
                    next_step = (
                        "An administrator must activate this Staff account "
                        "before you can log in."
                    )
                else:
                    next_step = "You can now log in."

                messagebox.showinfo(
                    "Account Created",
                    f"Your {selected_role} account was created successfully."
                    f"\n\n{next_step}",
                )
                self.show_login()
            except Error as error:
                if error.pgcode == "23505":
                    self.show_error(
                        error_label,
                        "Username, School ID, or email is already registered.",
                    )
                else:
                    self.show_error(
                        error_label, "Unable to create your account. Please try again."
                    )
                    self.db_error(error)

        self.auth_primary_button(form, "Create my account", register, 12)
        self.auth_footer(card, "Already registered?", "Log in", self.show_login)

        full_name.focus_set()

    # ------------------------------------------------------------------
    # Forgot password: email -> "Enter Your Code" -> new password
    # ------------------------------------------------------------------

    def auth_text_action(self, form, text, command, row):
        """The main action of a recovery step, styled as a clickable text link."""

        button = ctk.CTkButton(
            form,
            text=text,
            command=command,
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=GOLD_TEXT,
            font=(FONT, 15, "bold"),
            height=38,
            cursor="hand2",
        )
        button.grid(row=row, column=0, columnspan=2, pady=(10, 6))
        return button

    def auth_run_async(self, work, done):
        """Run slow work (database + email) off the UI thread.

        ``done(result, error)`` runs back on the UI thread. Polling with
        ``after`` keeps every Tk call on the main thread.
        """

        outcome = {}

        def target():
            try:
                outcome["result"] = work()
            except Exception as error:  # reported to the caller, never raised here
                outcome["error"] = error

        worker = threading.Thread(target=target, daemon=True)
        worker.start()

        def poll():
            if worker.is_alive():
                self.root.after(80, poll)
                return
            done(outcome.get("result"), outcome.get("error"))

        self.root.after(80, poll)

    @staticmethod
    def mask_email(email):
        name, _, domain = email.partition("@")
        return f"{name[:1]}{'*' * max(2, len(name) - 1)}@{domain}"

    def show_forgot_password(self, step="email", email=""):

        self.clear_screen()
        self.root.title("FundTrack | Password Recovery")
        self.root.unbind("<Return>")

        if step != "password":
            self._reset_token = None

        if step == "code" and email:
            self._forgot_code_step(email)
        elif step == "password" and email and getattr(self, "_reset_token", None):
            self._forgot_password_step(email)
        else:
            self._forgot_email_step()

    def _forgot_email_step(self):

        card, form = self.auth_card(
            "Forgot password",
            "Enter your email address and we will send you a verification code.",
        )

        email_entry = self.auth_add_field(
            form, "Email Address", 0, 0, 2, "you@example.com"
        )
        error_label = self.auth_error(form, 2)
        state = {"busy": False}

        def send_code():
            if state["busy"]:
                return
            mail = email_entry.get().strip()
            if not mail:
                self.show_error(error_label, "Enter your email address.")
                email_entry.focus_set()
                return
            if not password_reset.is_valid_email(mail.lower()):
                self.show_error(error_label, "Enter a valid email address.")
                email_entry.focus_set()
                return

            state["busy"] = True
            action.configure(text="Sending code...", state="disabled")

            def done(result, error):
                if not action.winfo_exists():
                    return
                state["busy"] = False
                action.configure(text="Send code", state="normal")
                if error:
                    self.show_error(
                        error_label,
                        "We could not send a code right now. Please try again.",
                    )
                    return
                status, seconds = result
                if status == "sent":
                    self.show_forgot_password("code", mail.lower())
                elif status == "cooldown":
                    # A code was requested a moment ago; continue with it.
                    self._pending_cooldown = seconds
                    self.show_forgot_password("code", mail.lower())
                elif status == "limit":
                    self.show_error(
                        error_label,
                        "Too many code requests for this email. Please try again in an hour.",
                    )
                elif status == "unconfigured":
                    self.show_error(
                        error_label,
                        "Email delivery is not set up yet. Please contact your administrator.",
                    )
                else:
                    self.show_error(error_label, "Enter a valid email address.")

            self.auth_run_async(lambda: password_reset.request_code(mail), done)

        action = self.auth_text_action(form, "Send code", send_code, 3)
        self.auth_footer(card, "Remembered it?", "Log in", self.show_login)
        email_entry.focus_set()

    def _forgot_code_step(self, email):

        masked = self.mask_email(email)
        card, form = self.auth_card(
            "Enter Your Code",
            f"If an account exists for {masked}, we sent a "
            f"{password_reset.CODE_LENGTH}-digit code. It expires in "
            f"{password_reset.CODE_TTL_MINUTES} minutes.",
        )

        code_entry = self.auth_add_field(
            form, "Verification Code", 0, 0, 2, "6-digit code"
        )
        error_label = self.auth_error(form, 2)
        state = {"busy": False}

        def verify():
            if state["busy"]:
                return
            code = code_entry.get().strip()
            if not code:
                self.show_error(error_label, "Enter the code from your email.")
                code_entry.focus_set()
                return
            if not (code.isdigit() and len(code) == password_reset.CODE_LENGTH):
                self.show_error(
                    error_label,
                    f"The code is {password_reset.CODE_LENGTH} digits. Check your email and try again.",
                )
                code_entry.focus_set()
                return

            state["busy"] = True
            verify_button.configure(text="Verifying...", state="disabled")

            def done(result, error):
                if not verify_button.winfo_exists():
                    return
                state["busy"] = False
                verify_button.configure(text="Verify code", state="normal")
                if error:
                    self.show_error(
                        error_label, "We could not verify the code. Please try again."
                    )
                    return
                status, value = result
                if status == "ok":
                    self._reset_token = value
                    self.show_forgot_password("password", email)
                elif status == "expired":
                    self.show_error(
                        error_label, "That code has expired. Request a new code."
                    )
                elif status == "locked":
                    self.show_error(
                        error_label,
                        "Too many incorrect codes. Request a new code to continue.",
                    )
                elif value:
                    self.show_error(
                        error_label,
                        f"That code is incorrect. {value} attempt(s) left.",
                    )
                else:
                    self.show_error(
                        error_label,
                        "That code is incorrect, expired, or already used.",
                    )
                code_entry.focus_set()

            self.auth_run_async(lambda: password_reset.verify_code(email, code), done)

        verify_button = self.auth_text_action(form, "Verify code", verify, 3)

        # Resend with a cooldown. The server enforces the same limits.
        links = ctk.CTkFrame(form, fg_color="transparent")
        links.grid(row=4, column=0, columnspan=2, pady=(0, 4))

        resend = ctk.CTkButton(
            links,
            text="Resend code",
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=GOLD_TEXT,
            text_color_disabled=MUTED,
            font=(FONT, 13, "bold"),
            height=24,
            cursor="hand2",
        )
        resend.pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            links,
            text="Use a different email",
            command=lambda: self.show_forgot_password(),
            fg_color="transparent",
            hover_color=LIGHT,
            text_color=MUTED,
            font=(FONT, 13),
            height=24,
            cursor="hand2",
        ).pack(side="left")

        countdown = {"left": getattr(self, "_pending_cooldown", None)}
        if countdown["left"] is None:
            countdown["left"] = password_reset.RESEND_COOLDOWN_SECONDS
        self._pending_cooldown = None

        def tick():
            try:
                if not resend.winfo_exists():
                    return
                if countdown["left"] > 0:
                    resend.configure(
                        text=f"Resend code in {countdown['left']}s", state="disabled"
                    )
                    countdown["left"] -= 1
                    self.root.after(1000, tick)
                else:
                    resend.configure(text="Resend code", state="normal")
            except tk.TclError:
                return

        def resend_code():
            resend.configure(text="Sending...", state="disabled")

            def done(result, error):
                if not resend.winfo_exists():
                    return
                if error:
                    resend.configure(text="Resend code", state="normal")
                    self.show_error(
                        error_label, "We could not send a code right now. Please try again."
                    )
                    return
                status, seconds = result
                if status == "sent":
                    countdown["left"] = password_reset.RESEND_COOLDOWN_SECONDS
                    error_label.configure(
                        text="A new code has been sent. Older codes no longer work.",
                        text_color=MUTED,
                    )
                    error_label.grid()
                elif status == "cooldown":
                    countdown["left"] = seconds
                elif status == "limit":
                    self.show_error(
                        error_label,
                        "Too many code requests for this email. Please try again in an hour.",
                    )
                    countdown["left"] = password_reset.RESEND_COOLDOWN_SECONDS
                elif status == "unconfigured":
                    self.show_error(
                        error_label,
                        "Email delivery is not set up yet. Please contact your administrator.",
                    )
                tick()

            self.auth_run_async(lambda: password_reset.request_code(email), done)

        resend.configure(command=resend_code)
        tick()

        self.auth_footer(card, "Remembered it?", "Log in", self.show_login)
        code_entry.focus_set()

    def _forgot_password_step(self, email):

        card, form = self.auth_card(
            "New password",
            "Your code was verified. Choose a new password for your account.",
        )

        self.auth_field_label(form, "New Password", 0, 0)
        self.auth_field_label(form, "Confirm New Password", 0, 1)

        new_box, new_password = self.password_field(form, "", block_spaces=True)
        new_box.grid(row=1, column=0, sticky="ew", padx=self.auth_gap(0))

        confirm_box, confirm_entry = self.password_field(
            form, "", block_spaces=True
        )
        confirm_box.grid(row=1, column=1, sticky="ew", padx=self.auth_gap(1))

        # The same checklist as Create Account: one password policy everywhere.
        checklist, _refresh_checklist = self.password_checklist(
            form, [new_password, confirm_entry]
        )
        checklist.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

        error_label = self.auth_error(form, 3)
        state = {"busy": False}

        def reset_password():
            if state["busy"]:
                return
            new = new_password.get()
            conf = confirm_entry.get()

            if not new or not conf:
                self.show_error(error_label, "Enter and confirm your new password.")
                return
            problem = password_problem(new, email)
            if problem:
                self.show_error(
                    error_label,
                    problem + " Fill in every requirement in the checklist.",
                )
                new_password.focus_set()
                return
            if new != conf:
                self.show_error(error_label, "The new passwords do not match.")
                confirm_entry.focus_set()
                return

            token = self._reset_token
            state["busy"] = True
            action.configure(text="Saving...", state="disabled")

            def done(result, error):
                if not action.winfo_exists():
                    return
                state["busy"] = False
                action.configure(text="Reset Password", state="normal")
                if error:
                    self.show_error(
                        error_label, "Unable to reset the password. Please try again."
                    )
                    return
                status, info = result
                if status == "ok":
                    user_id, uname, role = info
                    # Nobody is signed in, but a password change belongs in the audit trail.
                    try:
                        log_change(
                            uname,
                            role,
                            UPDATED,
                            "Users",
                            user_id,
                            f"User {uname}",
                            None,
                            {"Password": "changed by password recovery"},
                        )
                    except Error as audit_error:
                        self.db_error(audit_error)
                    self._reset_token = None
                    messagebox.showinfo(
                        "Password Updated",
                        "Your password has been reset. Please log in with your new password.",
                    )
                    self.show_login()
                elif status == "weak":
                    self.show_error(error_label, info)
                else:
                    self._reset_token = None
                    messagebox.showinfo(
                        "Verification Expired",
                        "Your verification expired. Please request a new code.",
                    )
                    self.show_forgot_password()

            self.auth_run_async(
                lambda: password_reset.complete_reset(email, token, new), done
            )

        action = self.auth_text_action(form, "Reset Password", reset_password, 4)
        self.auth_footer(card, "Remembered it?", "Log in", self.show_login)
        new_password.focus_set()

    def logout(self, confirm=True):

        # Uses the custom confirm window so the X button works too
        # (closing it with X or Esc simply cancels the logout)

        if confirm:

            answer = self.ask_confirm(
                "Confirm Logout",
                "Are you sure you want to log out?\n"
                "Your current session will be cleared.",
                yes_text="Logout",
                no_text="Cancel",
                danger=True,
            )

            if not answer:
                return

        if self.user_id is not None:
            self.audit("Logout", "Sessions", self.user_id, f"Logout: {self.username}")
        self.session_stop()
        self.user_id = None
        self.username = None
        self.role = None

        self.show_login()

    def set_theme(self, mode):
        """Apply the selected theme to every screen and re-render it."""
        self.theme_mode = "light" if mode == "light" else "dark"
        ctk.set_appearance_mode(self.theme_mode)

        colors = palette(self.theme_mode)
        self.root.configure(fg_color=colors["BG"])

        # Each screen module imported the palette by name, so the new values
        # have to be written into every one of those module namespaces.
        for module in list(sys.modules.values()):
            if not getattr(module, "__name__", "").startswith("ui."):
                continue
            for key, value in colors.items():
                if hasattr(module, key):
                    setattr(module, key, value)

        self.refresh_theme()

    def refresh_theme(self):
        """Re-render the current screen so widgets pick up the new palette."""
        if self.user_id is None:
            self.show_login()
            return
        key = (
            self.current_page_key
            if self.current_page_key in self.nav_commands
            else "dashboard"
        )
        self.show_dashboard()
        if key != "dashboard":
            self.nav_commands[key]()

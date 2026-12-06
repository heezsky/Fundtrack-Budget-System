"""Settings screen: the signed-in account's profile and system preferences."""

import customtkinter as ctk
from database.connection import Error
from config.theme import (
    FONT,
    BORDER,
    DARK,
    LIGHT,
    MUTED,
    ON_PRIMARY,
    OUTLINE,
    PRIMARY,
    PRIMARY_HOVER,
)
from core import notifications
from core.security import (
    clean_email,
    clean_school_id,
    clean_username,
    email_problem,
    hash_password,
    password_problem,
    school_id_problem,
    username_problem,
    verify_password,
)


class SettingsView:
    def show_settings(self):

        self.clear_content()
        self.reset_nav_state()
        self.set_active("settings")

        self.page_header(
            "Settings",
            "Your account details, password, and system preferences.",
        )

        if self.user_id is None:
            self.view_only_notice()
            return

        try:
            rows = self.query(
                """
                SELECT username, role, full_name, email, school_id,
                       department, course_year
                FROM users
                WHERE user_id=%s
                """,
                (self.user_id,),
                True,
            )
        except Error as error:
            self.db_error(error)
            return

        if not rows:
            self.show_info(
                "Account not found",
                "This account no longer exists. Please log in again.",
            )
            self.logout()
            return

        (
            username,
            role,
            full_name,
            email,
            school_id,
            department,
            course_year,
        ) = rows[0]

        card = self.make_card(self.content)
        card.pack(fill="x", padx=5, pady=(0, 10))

        self.card_heading(
            card, "Account Settings", "Profile details saved with your account"
        )

        details = ctk.CTkFrame(card, fg_color="transparent")
        details.pack(fill="x", padx=18, pady=(0, 6))
        details.grid_columnconfigure(0, weight=1, uniform="settings_cols")
        details.grid_columnconfigure(1, weight=1, uniform="settings_cols")

        pairs = [
            ("Username", username or "—"),
            ("Role", role or "—"),
            ("Full name", full_name or "—"),
            ("Email", email or "—"),
            ("School ID", school_id or "—"),
            ("Department", department or "—"),
            ("Course & Year Level", course_year or "—"),
        ]

        for index, (label, value) in enumerate(pairs):
            box = ctk.CTkFrame(details, fg_color="transparent")
            box.grid(
                row=index // 2,
                column=index % 2,
                sticky="ew",
                padx=(0, 18),
                pady=(0, 12),
            )
            ctk.CTkLabel(
                box,
                text=label,
                font=(FONT, 12, "bold"),
                text_color=MUTED,
                anchor="w",
            ).pack(anchor="w")
            ctk.CTkLabel(
                box,
                text=str(value),
                font=(FONT, 14),
                text_color=DARK,
                anchor="w",
                wraplength=360,
                justify="left",
            ).pack(anchor="w")

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack(fill="x", padx=18, pady=(0, 18))

        self.make_button(
            buttons, "Edit Profile", self.edit_own_profile, OUTLINE, 150
        ).pack(side="left")

        self.make_button(
            buttons, "Change Password", self.change_own_password, OUTLINE, 170
        ).pack(side="left", padx=(10, 0))

        # -------------------------------------------------
        # SYSTEM PREFERENCES (Admin)
        # -------------------------------------------------

        if self.is_admin():

            prefs = self.make_card(self.content)
            prefs.pack(fill="x", padx=5, pady=(0, 10))

            self.card_heading(
                prefs,
                "System Preferences",
                "Appearance and administrative shortcuts",
            )

            theme_row = ctk.CTkFrame(prefs, fg_color="transparent")
            theme_row.pack(fill="x", padx=18, pady=(0, 18))

            ctk.CTkLabel(
                theme_row,
                text="Appearance",
                font=(FONT, 13, "bold"),
                text_color=DARK,
                width=120,
                anchor="w",
            ).pack(side="left")

            for mode in ("light", "dark"):
                ctk.CTkButton(
                    theme_row,
                    text=mode.capitalize(),
                    command=lambda m=mode: self.change_theme(m),
                    width=100,
                    height=34,
                    corner_radius=8,
                    fg_color=LIGHT if self.theme_mode != mode else PRIMARY,
                    hover_color=BORDER
                    if self.theme_mode != mode
                    else PRIMARY_HOVER,
                    text_color=DARK if self.theme_mode != mode else ON_PRIMARY,
                    border_width=1,
                    border_color=BORDER,
                    font=(FONT, 13, "bold"),
                    cursor="hand2",
                ).pack(side="left", padx=(0, 8))

        # -------------------------------------------------
        # SESSION
        # -------------------------------------------------

        session = self.make_card(self.content)
        session.pack(fill="x", padx=5, pady=(0, 10))

        self.card_heading(session, "Session", "End this session when you are done")

        session_row = ctk.CTkFrame(session, fg_color="transparent")
        session_row.pack(fill="x", padx=18, pady=(0, 18))

        ctk.CTkLabel(
            session_row,
            text=f"Signed in as {username} ({role}). Logging out clears the "
            "session and returns to the login page. Saved records are kept.",
            font=(FONT, 12),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=480,
        ).pack(side="left", fill="x", expand=True)

        self.make_button(session_row, "Log Out", self.logout, OUTLINE, 120).pack(
            side="right"
        )

    # ------------------------------------------------------------------

    def edit_own_profile(self):

        # Account information is sensitive, so the current password is checked
        # before the edit form opens and before anything is written.
        if not self.confirm_current_password(
            "To protect your account, confirm your current password before "
            "editing your account information."
        ):
            return

        # Everything shown under Account Settings except Role, which is never
        # part of this form and is never written by it.
        try:
            rows = self.query(
                """
                SELECT username, full_name, email, school_id, department, course_year
                FROM users
                WHERE user_id=%s AND is_active
                """,
                (self.user_id,),
                True,
            )
        except Error as error:
            self.db_error(error)
            return
        if not rows:
            return

        old_username, full_name, old_email, old_school_id, department, course_year = rows[0]

        def save(values):

            new_username = clean_username(values["username"])
            new_full = values["full_name"].strip()
            new_email = clean_email(values["email"])
            new_school_id = clean_school_id(values["school_id"])
            new_department = values["department"].strip()
            new_course_year = values["course_year"].strip()

            problem = username_problem(new_username)
            if problem:
                return problem
            if not new_full:
                return "Enter your full name."
            if len(new_full) > 150:
                return "Full name must be 150 characters or fewer."
            problem = email_problem(new_email)
            if problem:
                return problem
            problem = school_id_problem(new_school_id)
            if problem:
                return problem
            if len(new_department) > 120 or len(new_course_year) > 120:
                return "Department and Course & Year Level must be 120 characters or fewer."

            conflict_message = (
                "That username, School ID or email is already registered to "
                "another account."
            )
            if self.account_conflict(
                new_username, new_school_id, new_email, exclude_user_id=self.user_id
            ):
                return conflict_message

            # Role and active status are deliberately not touched here.
            try:
                updated = self.query(
                    """
                    UPDATE users
                    SET username=%s, full_name=%s, email=%s, school_id=%s,
                        department=%s, course_year=%s
                    WHERE user_id=%s AND is_active
                    RETURNING user_id
                    """,
                    (
                        new_username,
                        new_full,
                        new_email,
                        new_school_id,
                        new_department or None,
                        new_course_year or None,
                        self.user_id,
                    ),
                    fetch=True,
                    commit=True,
                )
            except Error as error:
                if getattr(error, "pgcode", None) == "23505":
                    return conflict_message
                raise

            if not updated:
                return "Your account could not be found. Please log in again."

            # The audit entry for this change is written under the new name.
            self.username = new_username

            self.audit(
                "Updated",
                "Users",
                self.user_id,
                f"User {new_username}",
                {
                    "Username": old_username or "",
                    "Full Name": full_name or "",
                    "Email": old_email or "",
                    "School ID": old_school_id or "",
                    "Department": department or "",
                    "Course & Year Level": course_year or "",
                },
                {
                    "Username": new_username,
                    "Full Name": new_full,
                    "Email": new_email,
                    "School ID": new_school_id,
                    "Department": new_department,
                    "Course & Year Level": new_course_year,
                },
            )

            # A saved profile change is worth telling the account owner about.
            notifications.account_changed(
                new_email,
                "your account information was updated",
                "Your FundTrack account information was changed from Settings.\n\n"
                f"Username:  {new_username}\n"
                f"Email:  {new_email}\n"
                f"School ID:  {new_school_id}\n\n"
                "If you did not make this change, contact your administrator "
                "immediately.",
            )
            return None

        self.open_editor(
            "Edit Profile",
            [
                (
                    "username",
                    "Username",
                    old_username or "",
                    None,
                    False,
                    "e.g., juan.delacruz",
                    "Letters, numbers, dot, dash and underscore only; must be unique.",
                ),
                ("full_name", "Full Name", full_name or "", None, False,
                 "e.g., Juan Dela Cruz"),
                (
                    "email",
                    "Email Address",
                    old_email or "",
                    None,
                    False,
                    "e.g., juan.delacruz@example.com",
                    "Used for password recovery and notifications; must be unique.",
                ),
                (
                    "school_id",
                    "School ID",
                    old_school_id or "",
                    None,
                    False,
                    "e.g., 2026-ABC-001",
                    "2-30 characters: uppercase letters, numbers and hyphens only.",
                ),
                ("department", "Department", department or "", None, False,
                 "e.g., Information and Communications Technology"),
                ("course_year", "Course & Year Level", course_year or "", None, False,
                 "e.g., BSIT 2nd Year / Faculty"),
            ],
            save,
            self.show_settings,
        )

    def change_own_password(self):

        def save(values):

            current = values["current"]
            new_password = values["new_password"]
            confirm = values["confirm"]

            if not current or not new_password or not confirm:
                return "Complete all three password fields."
            problem = password_problem(new_password, self.username)
            if problem:
                return problem
            if new_password != confirm:
                return "The new passwords do not match."

            rows = self.query(
                "SELECT password, email FROM users WHERE user_id=%s",
                (self.user_id,),
                True,
            )
            if not rows or not verify_password(rows[0][0], current):
                return "Your current password is incorrect."

            self.query(
                "UPDATE users SET password=%s WHERE user_id=%s",
                (hash_password(new_password), self.user_id),
                commit=True,
            )

            if rows[0][1]:
                notifications.account_changed(
                    rows[0][1],
                    "your password was changed",
                    "The password for your FundTrack account was just changed "
                    "from Settings.\n\nIf you did not make this change, contact "
                    "your administrator immediately and reset your password.",
                )

            self.audit(
                "Updated",
                "Users",
                self.user_id,
                f"User {self.username}",
                None,
                {"Password": "changed by the account owner"},
            )
            return None

        self.open_editor(
            "Change Password",
            [
                (
                    "current",
                    "Current Password",
                    "",
                    None,
                    True,
                    "Your current password",
                ),
                (
                    "new_password",
                    "New Password",
                    "",
                    None,
                    True,
                    "e.g., FundTrack@2026",
                    "8-256 characters with uppercase, lowercase, a number and a "
                    "special character other than %.",
                    True,
                ),
                ("confirm", "Confirm New Password", "", None, True,
                 "Repeat the new password", "", True),
            ],
            save,
            self.show_settings,
        )

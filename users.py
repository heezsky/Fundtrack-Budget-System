"""User management screen: accounts, roles and search."""

from tkinter import messagebox
import customtkinter as ctk
import math
from database.connection import Error
from config.theme import (
    FONT,
    ACCENT_SOFT,
    ACCENT_TEXT,
    ROW_FILL,
    ROW_HOVER,
    BORDER,
    BROWN,
    CARD,
    DARK,
    LIGHT,
    MUTED,
    OUTLINE,
    RED,
    SOLID,
    STATUS_GREEN,
    ROW_TEXT,
    YELLOW,
    YELLOW_HOVER,
)
from core.security import (
    clean_email,
    clean_school_id,
    clean_username,
    email_problem,
    hash_password,
    password_problem,
    school_id_problem,
    username_problem,
)


class UsersView:
    def show_users(self):

        self.clear_content()
        self.set_active("users")

        self.page_header(
            "User Management", "Create accounts and manage registered users"
        )

        if not self.require_admin():
            return

        # Two administrator levels: Full Admin ("Admin") can also disable and
        # delete accounts; "Restricted Admin" manages everything else.
        roles = ["Admin", "Restricted Admin", "Staff", "Student"]

        # -------------------------------------------------
        # CREATE NEW USER CARD
        # -------------------------------------------------

        create_card = self.make_card(self.content)
        create_card.pack(fill="x", padx=5, pady=(0, 12))

        self.pill_heading(create_card, "", "Create New User").pack(
            anchor="w", padx=14, pady=(14, 4)
        )

        body = ctk.CTkFrame(create_card, fg_color="transparent")
        body.pack(fill="x", padx=18, pady=(8, 18))

        body.grid_columnconfigure(0, weight=1, uniform="user_form")
        body.grid_columnconfigure(1, weight=1, uniform="user_form")

        def field_label(row, column, text):

            holder = ctk.CTkFrame(body, fg_color="transparent")

            holder.grid(row=row, column=column, sticky="w", padx=(0, 14), pady=(0, 3))

            ctk.CTkLabel(
                holder, text=text, font=(FONT, 14, "bold"), text_color=BROWN
            ).pack(side="left")

            ctk.CTkLabel(
                holder, text=" *", font=(FONT, 14, "bold"), text_color=RED
            ).pack(side="left")

        # Row 1: full name

        field_label(0, 0, "Full Name")

        full_name = self.make_entry(body, 300)
        full_name.configure(placeholder_text="e.g., Juan Dela Cruz")

        full_name.grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=(0, 14), pady=(0, 12)
        )

        # Row 2: username + role

        field_label(2, 0, "Username")

        username = self.make_entry(body, 300)
        username.configure(placeholder_text="e.g., juan.delacruz")

        username.grid(row=3, column=0, sticky="ew", padx=(0, 14), pady=(0, 12))

        field_label(2, 1, "Role")

        role = self.make_combo(body, roles, 300)
        role.set("Select role")

        role.grid(row=3, column=1, sticky="ew", padx=(0, 14), pady=(0, 12))

        # Row 3: email + school id (needed for password recovery)

        field_label(4, 0, "Email")

        email = self.make_entry(body, 300)
        email.configure(placeholder_text="e.g., juan.delacruz@example.com")

        email.grid(row=5, column=0, sticky="ew", padx=(0, 14), pady=(0, 12))

        field_label(4, 1, "School ID")

        school_id = self.make_entry(body, 300)
        school_id.configure(placeholder_text="e.g., 2026-ABC-001")

        # School IDs are stored uppercase: lowercase letters typed here are
        # converted as the user types. Spaces and other special characters stay
        # so the save step can reject them with a clear message.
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

        school_id.grid(row=5, column=1, sticky="ew", padx=(0, 14), pady=(0, 12))

        # Row 4: profile details captured at registration

        field_label(6, 0, "Department")

        department = self.make_entry(body, 300)
        department.configure(placeholder_text="e.g. Information Technology")

        department.grid(row=7, column=0, sticky="ew", padx=(0, 14), pady=(0, 12))

        field_label(6, 1, "Course & Year Level")

        course_year = self.make_entry(body, 300)
        course_year.configure(placeholder_text="e.g. BSIT 2nd Year")

        course_year.grid(row=7, column=1, sticky="ew", padx=(0, 14), pady=(0, 12))

        # Row 5: password + confirm password

        field_label(8, 0, "Password")

        password_box, password = self.password_field(
            body, "Enter password", block_spaces=True
        )

        password_box.grid(row=9, column=0, sticky="ew", padx=(0, 14), pady=(0, 12))

        field_label(8, 1, "Confirm Password")

        confirm_box, confirm = self.password_field(
            body, "Re-enter password", block_spaces=True
        )

        confirm_box.grid(row=9, column=1, sticky="ew", padx=(0, 14), pady=(0, 12))

        # Live password requirements, using the same policy the save handler
        # checks so the two can never disagree.
        checklist, _refresh_checklist = self.password_checklist(
            body, [password, confirm]
        )
        checklist.grid(
            row=10, column=0, columnspan=2, sticky="w", padx=(0, 14), pady=(0, 4)
        )

        # Error message + buttons

        error_label = ctk.CTkLabel(
            body,
            text="",
            font=(FONT, 13),
            text_color=RED,
            wraplength=520,
            justify="left",
        )

        error_label.grid(row=11, column=0, columnspan=2, sticky="w", pady=(2, 0))

        buttons = ctk.CTkFrame(body, fg_color="transparent")

        buttons.grid(
            row=12, column=0, columnspan=2, sticky="e", padx=(0, 14), pady=(8, 0)
        )

        def clear_form():

            full_name.delete(0, "end")
            username.delete(0, "end")
            email.delete(0, "end")
            school_id.delete(0, "end")
            department.delete(0, "end")
            course_year.delete(0, "end")
            password.delete(0, "end")
            confirm.delete(0, "end")

            role.set("Select role")

            error_label.configure(text="")

            username.focus_set()

        def save_user():

            full = full_name.get().strip()
            name = clean_username(username.get())
            selected_role = role.get()
            mail = clean_email(email.get())
            sid = clean_school_id(school_id.get())
            dept = department.get().strip()
            course_level = course_year.get().strip()
            secret = password.get()
            confirm_secret = confirm.get()

            error_label.configure(text="")

            if not all(
                [
                    full,
                    name,
                    selected_role,
                    mail,
                    sid,
                    dept,
                    course_level,
                    secret,
                    confirm_secret,
                ]
            ):

                self.show_error(error_label, "Please complete all required fields.")

                return

            if len(dept) > 120 or len(course_level) > 120:

                self.show_error(
                    error_label,
                    "Department and Course & Year Level must be 120 characters or fewer.",
                )

                return

            if len(full) > 150:

                self.show_error(
                    error_label, "Full Name must be 150 characters or fewer."
                )

                full_name.focus_set()
                return

            problem = school_id_problem(sid)

            if problem:

                self.show_error(error_label, problem)

                school_id.focus_set()
                return

            problem = email_problem(mail)

            if problem:

                self.show_error(error_label, problem)

                email.focus_set()
                return

            problem = username_problem(name)

            if problem:

                self.show_error(error_label, problem)

                username.focus_set()
                return

            if selected_role not in roles:

                self.show_error(error_label, "Please select a role.")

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

            conflict_message = (
                "That username, School ID, or email is already registered."
            )

            try:

                # Field-specific feedback is clearer than one generic message.
                if self.query(
                    "SELECT user_id FROM users WHERE lower(username)=lower(%s)",
                    (name,),
                    True,
                ):
                    self.show_error(
                        error_label,
                        f"The username '{name}' is already taken. "
                        "Choose a different one.",
                    )
                    username.focus_set()
                    return

                if self.query(
                    "SELECT user_id FROM users WHERE lower(email)=lower(%s)",
                    (mail,),
                    True,
                ):
                    self.show_error(
                        error_label,
                        "That email address is already registered to another account.",
                    )
                    email.focus_set()
                    return

                if self.query(
                    "SELECT user_id FROM users WHERE lower(school_id)=lower(%s)",
                    (sid,),
                    True,
                ):
                    self.show_error(
                        error_label,
                        f"School ID '{sid}' is already registered to another account.",
                    )
                    school_id.focus_set()
                    return

                if self.account_conflict(name, sid, mail):

                    self.show_error(error_label, conflict_message)

                    username.focus_set()
                    return

                saved = self.query(
                    """
                    INSERT INTO users
                        (username, password, role, email, school_id, full_name,
                         department, course_year)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING user_id
                """,
                    (
                        name,
                        hash_password(secret),
                        selected_role,
                        mail,
                        sid,
                        full,
                        dept,
                        course_level,
                    ),
                    fetch=True,
                    commit=True,
                )

                if saved:

                    self.audit(
                        "Created",
                        "Users",
                        saved[0][0],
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

                messagebox.showinfo("Success", "User account created.")

                self.show_users()

            except Error as error:

                if error.pgcode == "23505":

                    self.show_error(error_label, conflict_message)

                    username.focus_set()

                else:
                    self.db_error(error)

        self.make_button(buttons, "⟳  Clear Form", clear_form, OUTLINE, 150).pack(
            side="left", padx=(0, 10)
        )

        self.make_button(buttons, "＋  Create User", save_user, SOLID, 150).pack(
            side="left"
        )

        # -------------------------------------------------
        # REGISTERED USERS CARD
        # -------------------------------------------------

        users_card = self.make_card(self.content)
        users_card.pack(fill="x", padx=5, pady=(0, 10))

        top = ctk.CTkFrame(users_card, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(14, 6))

        self.pill_heading(top, "", "Registered Users").pack(side="left")

        role_filter = self.make_combo(top, ["All Roles"] + roles, 130)

        role_filter.set("All Roles")
        role_filter.pack(side="right")

        search_entry = self.make_entry(top, 240)
        search_entry.configure(placeholder_text="Search users...")
        search_entry.pack(side="right", padx=(0, 10))

        holder = ctk.CTkFrame(users_card, fg_color="transparent")
        holder.pack(fill="x")

        page_size = 5
        state = {"page": 1}

        role_colors = {
            "Admin": (ACCENT_SOFT, ACCENT_TEXT),
            "Restricted Admin": (ACCENT_SOFT, ACCENT_TEXT),
            "Staff": (LIGHT, STATUS_GREEN),
            "Student": (LIGHT, MUTED),
        }

        def render(reset_page=False):

            # Rebuilds only the table area, so typing in the search
            # box never reloads the page or loses the cursor

            if reset_page:
                state["page"] = 1

            for child in holder.winfo_children():
                child.destroy()

            keyword = search_entry.get().strip()
            chosen = role_filter.get()

            conditions = []
            params = []

            if keyword:
                conditions.append("(username LIKE %s OR full_name LIKE %s)")
                match = self.like_contains(keyword)
                params.extend([match, match])

            if chosen in roles:
                conditions.append("role=%s")
                params.append(chosen)

            where = "WHERE " + " AND ".join(conditions) if conditions else ""

            try:

                rows = self.query(
                    f"""
                    SELECT user_id, username, full_name, role, is_active
                    FROM users
                    {where}
                    ORDER BY user_id
                """,
                    tuple(params),
                    True,
                )

            except Error as error:
                self.db_error(error)
                return

            total = len(rows)
            pages = max(math.ceil(total / page_size), 1)

            state["page"] = min(max(state["page"], 1), pages)

            start = (state["page"] - 1) * page_size
            chunk = rows[start : start + page_size]

            # ----- table -----

            inner = ctk.CTkFrame(holder, fg_color="transparent")
            inner.pack(fill="x", padx=12, pady=(4, 6))

            weights = [1, 3, 4, 3, 2, 6]
            uid = f"users{id(inner)}"

            head = ctk.CTkFrame(inner, fg_color=LIGHT, corner_radius=6)

            head.pack(fill="x")

            for col, weight in enumerate(weights):
                head.grid_columnconfigure(col, weight=weight, uniform=uid)

            for col, heading in enumerate(
                ["#", "Username", "Full Name", "Role", "Status", "Actions"]
            ):

                ctk.CTkLabel(
                    head,
                    text=heading,
                    text_color=MUTED,
                    font=(FONT, 12, "bold"),
                    height=40,
                ).grid(row=0, column=col, sticky="ew")

            if not chunk:

                ctk.CTkLabel(
                    inner,
                    text="No users found.",
                    font=(FONT, 14),
                    text_color=MUTED,
                    height=70,
                ).pack(fill="x")

            for index, (user_id, name, full_name, user_role, is_active) in enumerate(
                chunk
            ):

                row_frame = ctk.CTkFrame(
                    inner, fg_color=LIGHT if index % 2 else CARD, corner_radius=0
                )

                row_frame.pack(fill="x", pady=(2, 0))

                for col, weight in enumerate(weights):
                    row_frame.grid_columnconfigure(col, weight=weight, uniform=uid)

                ctk.CTkLabel(
                    row_frame,
                    text=str(start + index + 1),
                    text_color=DARK,
                    font=(FONT, 13),
                    height=46,
                ).grid(row=0, column=0, sticky="ew")

                ctk.CTkLabel(
                    row_frame,
                    text=self.shorten(name, 28),
                    text_color=DARK,
                    font=(FONT, 13, "bold"),
                    height=46,
                ).grid(row=0, column=1, sticky="ew")

                ctk.CTkLabel(
                    row_frame,
                    text=self.shorten(full_name or "—", 24),
                    text_color=DARK,
                    font=(FONT, 12),
                    height=46,
                ).grid(row=0, column=2, sticky="ew")

                badge_bg, badge_fg = role_colors.get(user_role, (LIGHT, MUTED))

                ctk.CTkLabel(
                    row_frame,
                    text=user_role,
                    text_color=badge_fg,
                    fg_color=badge_bg,
                    corner_radius=8,
                    font=(FONT, 12, "bold"),
                    width=84,
                    height=24,
                ).grid(row=0, column=3, pady=10)

                status_cell = ctk.CTkFrame(row_frame, fg_color="transparent")
                status_cell.grid(row=0, column=4)
                self.pill(status_cell, "Active" if is_active is not False else "Inactive").pack()

                actions = ctk.CTkFrame(row_frame, fg_color="transparent")
                actions.grid(row=0, column=5, pady=8)

                def toggle(i=user_id, make_active=(is_active is False)):

                    if self.set_user_active(i, make_active):
                        render()

                action_width = 86
                self.small_button(
                    actions,
                    "Edit",
                    ROW_FILL,
                    ROW_HOVER,
                    ROW_TEXT,
                    lambda i=user_id: self.edit_user(i, render),
                    action_width,
                ).pack(side="left", padx=3)

                inactive = is_active is False

                # Only a Full Admin may disable, reactivate or delete an
                # account; a Restricted Admin sees the account list without
                # those controls (and the action handlers enforce it too).
                if self.can_disable_accounts():

                    self.small_button(
                        actions,
                        "Activate" if inactive else "Deactivate",
                        ROW_FILL,
                        ROW_HOVER,
                        ROW_TEXT,
                        toggle,
                        action_width,
                    ).pack(side="left", padx=3)

                    if inactive:

                        self.small_button(
                            actions,
                            "Delete",
                            ROW_FILL,
                            ROW_HOVER,
                            ROW_TEXT,
                            lambda i=user_id: self.delete_user(i, render),
                            action_width,
                        ).pack(side="left", padx=3)

            # ----- footer: count + pager -----

            footer = ctk.CTkFrame(holder, fg_color="transparent")
            footer.pack(fill="x", padx=16, pady=(6, 14))

            if total:

                first = start + 1
                last = start + len(chunk)

                summary = (
                    f"Showing {first}–{last} of {total} "
                    f"user{'s' if total != 1 else ''}"
                )

            else:
                summary = "Showing 0 users"

            ctk.CTkLabel(
                footer, text=summary, font=(FONT, 13), text_color=DARK
            ).pack(side="left")

            def go_to(page):

                if page < 1 or page > pages or page == state["page"]:
                    return

                state["page"] = page
                render()

            def pager_button(text, page, active=False):

                return ctk.CTkButton(
                    footer,
                    text=text,
                    command=lambda p=page: go_to(p),
                    width=34,
                    height=34,
                    corner_radius=17,
                    fg_color=YELLOW if active else CARD,
                    hover_color=YELLOW_HOVER if active else LIGHT,
                    text_color=ACCENT_TEXT if active else DARK,
                    border_width=0 if active else 1,
                    border_color=BORDER,
                    font=(FONT, 13, "bold"),
                    cursor="hand2",
                )

            # Packed right-to-left, so the next arrow goes first

            pager_button("›", state["page"] + 1).pack(side="right", padx=2)

            first_page = max(1, state["page"] - 2)
            last_page = min(pages, first_page + 4)
            first_page = max(1, last_page - 4)

            for page in range(last_page, first_page - 1, -1):

                pager_button(str(page), page, active=(page == state["page"])).pack(
                    side="right", padx=2
                )

            pager_button("‹", state["page"] - 1).pack(side="right", padx=2)

            # Hover/press effects for the new buttons

            self.schedule_animations(holder, 20)

        search_entry.bind("<KeyRelease>", lambda event: render(True))

        role_filter.configure(command=lambda choice: render(True))

        render()

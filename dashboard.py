"""Dashboard screen: KPI cards, budget overview and recent expenses."""

from datetime import datetime
import customtkinter as ctk
import tkinter as tk
from database.connection import Error
from database.queries import TOTALS
from config.theme import (
    FONT,
    ACCENT_TEXT,
    BG,
    BORDER,
    BROWN,
    CARD,
    DARK,
    DOT_BLUE,
    DOT_GOLD,
    DOT_GREEN,
    DOT_GREY,
    DOT_RED,
    DOT_NAVY,
    GOLD_TEXT,
    GREEN,
    LIGHT,
    MUTED,
    NAV_ACTIVE,
    NAV_ACTIVE_TEXT,
    NAV_HOVER,
    NAV_LINE,
    NAV_MUTED,
    NAV_TEXT,
    NAV_TITLE,
    ON_PRIMARY,
    OUTLINE,
    PAGE_TITLES,
    PILL_GOLD_BG,
    PILL_GOLD_FG,
    PRIMARY,
    RED,
    SIDEBAR,
    SOLID,
    STATUS_GREEN,
    TRACK,
)
from core import finance, notifications
from ui.widgets.icons import load_nav_icon


#: Colour of each budget-utilization level (see core.finance.state).
UTILIZATION_COLORS = {
    "ok": STATUS_GREEN,
    "warning": GOLD_TEXT,
    "critical": RED,
    "full": RED,
}


class DashboardView:

    def handle_responsive_resize(self, event=None):
        """Switch to a compact layout when the window is narrow (mobile view)."""
        try:
            if event is not None and event.widget is not self.root:
                return
            width = self.root.winfo_width()
            mode = "mobile" if width < 850 else "desktop"
            if mode == self._responsive_mode:
                return
            self._responsive_mode = mode
            if mode == "mobile":
                if not self.sidebar_collapsed:
                    self.toggle_sidebar()
                if getattr(self, "content", None):
                    self.content.pack_configure(padx=5, pady=5)
                # Mobile-like compact spacing for the existing desktop widgets.
                if getattr(self, "main_area", None):
                    try:
                        self.main_area.pack_configure(padx=4, pady=4)
                    except tk.TclError:
                        pass
            else:
                if self.sidebar_collapsed:
                    self.toggle_sidebar()
                if getattr(self, "content", None):
                    self.content.pack_configure(padx=25, pady=22)
        except (tk.TclError, AttributeError):
            return

    def toggle_sidebar(self):
        """Expand/collapse the navigation sidebar without rebuilding pages."""
        if not getattr(self, "sidebar", None):
            return

        self.sidebar_collapsed = not self.sidebar_collapsed
        collapsed = self.sidebar_collapsed

        try:
            self.sidebar.configure(width=76 if collapsed else 270)

            for widget in (self.brand_text, self.profile_box):
                if collapsed:
                    widget.pack_forget()
            if not collapsed:
                self.brand_text.pack(side="left")
                self.profile_box.pack(side="left", fill="x", expand=True)

            for label, original_text in self.sidebar_group_labels:
                label.configure(
                    text="" if collapsed else original_text,
                    height=6 if collapsed else 22,
                )

            for key, button in self.nav_buttons.items():
                button.configure(
                    text="" if collapsed else self.nav_labels.get(key, ""),
                    anchor="center" if collapsed else "w",
                )

            self.calendar_button.configure(
                text="" if collapsed else "Calendar",
                anchor="center" if collapsed else "w",
            )

            # Collapsed: the avatar makes way so Sign out stays reachable.
            if collapsed:
                self.avatar.pack_forget()
                self.signout_button.pack_configure(side="top", padx=0)
            else:
                self.signout_button.pack_configure(side="right", padx=(6, 0))
                self.avatar.pack(side="left", padx=(0, 10), before=self.profile_box)

        except tk.TclError:
            return

    def toggle_fullscreen(self):
        try:
            full = not bool(self.root.attributes("-fullscreen"))
            self.root.attributes("-fullscreen", full)
        except tk.TclError:
            return
        self.fullscreen_button.configure(
            text="Exit full screen" if full else "Full screen"
        )

    def change_theme(self, mode):

        if mode == self.theme_mode:
            return

        page = self.current_page_key or "dashboard"
        self.set_theme(mode)
        self.show_dashboard()

        # Reopen the page that was active before the theme changed.
        command = self.nav_commands.get(page)
        if command is not None and page != "dashboard":
            self.root.after(80, command)

    def show_dashboard(self):

        self.sidebar_collapsed = False
        self.clear_screen()
        self.root.title("FundTrack | Marikina Polytechnic College")
        self.root.configure(fg_color=BG)
        self.reset_nav_state()

        # LAYOUT -----------------------------------------------------
        # A full-height white sidebar, and beside it a top bar above the page.
        body = ctk.CTkFrame(self.root, fg_color=BG, corner_radius=0)
        body.pack(fill="both", expand=True)

        sidebar = ctk.CTkFrame(body, fg_color=SIDEBAR, corner_radius=0, width=270)
        self.sidebar = sidebar
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        ctk.CTkFrame(body, width=1, fg_color=BORDER, corner_radius=0).pack(
            side="left", fill="y"
        )

        right = ctk.CTkFrame(body, fg_color=BG, corner_radius=0)
        right.pack(side="left", fill="both", expand=True)

        # TOP BAR ----------------------------------------------------
        header = ctk.CTkFrame(right, fg_color=CARD, corner_radius=0, height=68)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        ctk.CTkFrame(right, height=1, fg_color=BORDER, corner_radius=0).pack(fill="x")

        def bar_button(parent, text, command, width=40):
            return ctk.CTkButton(
                parent,
                text=text,
                command=command,
                width=width,
                height=40,
                corner_radius=10,
                fg_color=CARD,
                hover_color=LIGHT,
                text_color=DARK,
                border_width=1,
                border_color=BORDER,
                font=(FONT, 13, "bold"),
                cursor="hand2",
            )

        self.sidebar_toggle = bar_button(header, "☰", self.toggle_sidebar)
        self.sidebar_toggle.pack(side="left", padx=(22, 14))

        self.top_page_title = ctk.CTkLabel(
            header,
            text=PAGE_TITLES.get(self.current_page_key, "Dashboard"),
            font=(FONT, 15, "bold"),
            text_color=MUTED,
        )
        self.top_page_title.pack(side="left")

        bar_button(
            header,
            "Light" if self.theme_mode == "dark" else "Dark",
            lambda: self.change_theme(
                "light" if self.theme_mode == "dark" else "dark"
            ),
            68,
        ).pack(side="right", padx=(0, 22))

        full = bool(self.root.attributes("-fullscreen"))
        self.fullscreen_button = bar_button(
            header,
            "Exit full screen" if full else "Full screen",
            self.toggle_fullscreen,
            110,
        )
        self.fullscreen_button.pack(side="right", padx=(0, 12))

        # SIDEBAR BRAND ----------------------------------------------
        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=16, pady=(14, 8))
        self.add_college_logo(brand, size=44).pack(side="left", padx=(0, 12))
        self.brand_text = ctk.CTkFrame(brand, fg_color="transparent")
        self.brand_text.pack(side="left")
        ctk.CTkLabel(
            self.brand_text,
            text="FundTrack",
            font=(FONT, 17, "bold"),
            text_color=NAV_TITLE,
            height=21,
        ).pack(anchor="w")
        ctk.CTkLabel(
            self.brand_text,
            text="Budget Monitoring System",
            font=(FONT, 12),
            text_color=NAV_MUTED,
            height=17,
        ).pack(anchor="w")

        # SIDEBAR ACCOUNT --------------------------------------------
        # Packed before the menu so it keeps its place on a short window.
        bottom_area = ctk.CTkFrame(sidebar, fg_color="transparent", corner_radius=0)
        self.bottom_area = bottom_area
        bottom_area.pack(side="bottom", fill="x")
        ctk.CTkFrame(bottom_area, height=1, fg_color=NAV_LINE, corner_radius=0).pack(
            fill="x"
        )

        account_row = ctk.CTkFrame(bottom_area, fg_color="transparent")
        self.account_row = account_row
        account_row.pack(fill="x", padx=16, pady=12)

        avatar = ctk.CTkFrame(
            account_row, width=40, height=40, corner_radius=20, fg_color=NAV_ACTIVE
        )
        self.avatar = avatar
        avatar.pack(side="left", padx=(0, 10))
        avatar.pack_propagate(False)

        initial = (str(self.username or "U").strip()[:1] or "U").upper()
        ctk.CTkLabel(
            avatar, text=initial, font=(FONT, 15, "bold"), text_color=NAV_ACTIVE_TEXT
        ).place(relx=0.5, rely=0.5, anchor="center")

        full_name, role_name, department, course_year = self.dashboard_profile()

        self.signout_icon_image = load_nav_icon("signout", 17, NAV_TITLE)
        signout_button = ctk.CTkButton(
            account_row,
            text="",
            image=self.signout_icon_image,
            command=self.logout,
            width=38,
            height=38,
            corner_radius=10,
            fg_color=SIDEBAR,
            hover_color=NAV_HOVER,
            border_width=1,
            border_color=NAV_LINE,
            cursor="hand2",
        )
        self.signout_button = signout_button
        signout_button.pack(side="right", padx=(6, 0))

        self.profile_box = ctk.CTkFrame(account_row, fg_color="transparent")
        self.profile_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            self.profile_box,
            text=self.shorten(full_name, 21),
            font=(FONT, 13, "bold"),
            text_color=NAV_TITLE,
            height=19,
        ).pack(anchor="w")
        ctk.CTkLabel(
            self.profile_box,
            text=role_name,
            font=(FONT, 11),
            text_color=NAV_MUTED,
            height=16,
        ).pack(anchor="w")

        # SIDEBAR MENU -----------------------------------------------
        # Scrolls only when the window is too short to show every item.
        menu = ctk.CTkScrollableFrame(
            sidebar,
            fg_color=SIDEBAR,
            corner_radius=0,
            scrollbar_button_color=SIDEBAR,
            scrollbar_button_hover_color=NAV_LINE,
        )
        menu.pack(fill="both", expand=True, padx=(2, 0))

        self.nav_buttons = {}
        self.nav_labels = {}
        self.sidebar_group_labels = []
        self.nav_commands = {}
        self.nav_icon_images = {}

        main_items = [
            ("dashboard", "Dashboard", self.dashboard_content),
            ("budget", "Budget Planning", self.show_budget),
            ("allocations", "Budget Allocation", self.show_allocations),
            ("expenses", "Expense Records", self.show_expenses),
            ("budget_requests", "Budget Requests", self.show_budget_requests),
        ]

        # Reviewing requests belongs to the approver only, so the queue is
        # not offered to accounts that could not act on it.
        if self.is_admin():
            main_items.append(
                ("approvals", "Approval Workflow", self.show_approval_workflow)
            )
        main_items.append(("liquidations", "Liquidations", self.show_liquidations))

        groups = [
            ("MENU", main_items),
            (
                "REPORTS",
                [
                    ("reports", "Reports", self.show_reports),
                    ("transparency", "Transparency View", self.show_transparency),
                ],
            ),
        ]
        system_items = [("settings", "Settings", self.show_settings)]
        if self.is_admin():
            system_items = [
                ("users", "User Management", self.show_users),
                ("audit", "Audit Trail", self.show_audit_trail),
            ] + system_items
        groups.append(("SYSTEM", system_items))

        def menu_button(text, image, command):
            button = ctk.CTkButton(
                menu,
                text=text,
                image=image,
                compound="left",
                command=command,
                fg_color="transparent",
                hover_color=NAV_HOVER,
                text_color=NAV_TEXT,
                anchor="w",
                height=36,
                corner_radius=10,
                font=(FONT, 13, "bold"),
                cursor="hand2",
            )
            button.pack(fill="x", padx=(8, 4), pady=1)
            button._nav_item = True
            return button

        for group_title, items in groups:
            group_label = ctk.CTkLabel(
                menu,
                text=group_title,
                font=(FONT, 11, "bold"),
                text_color=NAV_MUTED,
                height=22,
            )
            group_label.pack(anchor="w", padx=18, pady=(8, 2))
            self.sidebar_group_labels.append((group_label, group_title))

            for key, label, command in items:
                images = (
                    load_nav_icon(key, 17, NAV_TEXT),
                    load_nav_icon(key, 17, NAV_ACTIVE_TEXT),
                )
                if images[0] is not None:
                    self.nav_icon_images[key] = images
                self.nav_buttons[key] = menu_button(
                    label, images[0], lambda k=key: self.nav_go(k)
                )
                self.nav_labels[key] = label
                self.nav_commands[key] = command

            if group_title == "REPORTS":
                # The calendar opens in its own window, so it never becomes
                # the highlighted page.
                self.calendar_icon_image = load_nav_icon("calendar", 17, NAV_TEXT)
                self.calendar_button = menu_button(
                    "Calendar", self.calendar_icon_image, self.show_calendar
                )

        # PENDING BUDGET REQUESTS BADGE -------------------------------
        # Shown to administrators beside the Budget Requests item and refreshed
        # from the database, never from a stored number.
        self.requests_badge = None
        if self.is_admin() and "budget_requests" in self.nav_buttons:
            self.requests_badge = ctk.CTkLabel(
                self.nav_buttons["budget_requests"],
                text="0",
                font=(FONT, 11, "bold"),
                fg_color=RED,
                text_color=ON_PRIMARY,
                corner_radius=9,
                width=22,
                height=18,
            )
            self.refresh_request_badge()

        # PAGE AREA --------------------------------------------------
        # Theme the scrollbar too: its default grey is very loud in dark mode.
        self.content = ctk.CTkScrollableFrame(
            right,
            fg_color=BG,
            corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=MUTED,
        )
        self.content.pack(fill="both", expand=True, padx=25, pady=22)

        self.nav_indicator = None
        self.nav_ind_y = None
        self.nav_job = None
        self.nav_glide = None
        self.nav_active_key = None
        self.current_page_key = "dashboard"
        self.dashboard_content()

    def dashboard_profile(self):
        """(display name, role, department, course/year) of the signed-in user."""
        name, department, course_year = str(self.username or "User"), "", ""
        try:
            rows = self.query(
                "SELECT full_name, department, course_year FROM users "
                "WHERE user_id=%s",
                (self.user_id,),
                True,
            )
            if rows:
                full_name, department, course_year = rows[0]
                name = (full_name or "").strip() or name
        except Error:
            pass
        return name, str(self.role or ""), department or "", course_year or ""

    def dashboard_content(self):

        self.clear_content()
        self.current_page_key = "dashboard"
        # The pending-request count is always read fresh from the database.
        self.refresh_request_badge()

        # Upcoming-event reminders go out once per session (there is no
        # background scheduler in a desktop client).
        if not getattr(self, "_reminders_sent", False):
            self._reminders_sent = True
            notifications.calendar_reminders()
        self.set_active("dashboard")

        try:
            totals = self.query(TOTALS, fetch=True)[0]
            # Decimal-safe totals: budget, allocation, recorded expenses.
            figures = finance.summary(*totals)
            budget = float(figures["budget"])
            allocated = float(figures["allocated"])
            expenses = float(figures["expenses"])
            # What is left of the money given to events and organizations.
            remaining = allocated - expenses
            utilization = float(figures["utilization_percent"])
            utilization_label, utilization_level = finance.state(utilization)

            # GREETING AND MAIN ACTIONS
            pending_requests = int(
                self.get_total(
                    "SELECT COUNT(*) FROM budget_requests WHERE status='Pending'"
                )
            )
            name, role, department, course_year = self.dashboard_profile()
            first_name = name.split()[0] if name.split() else "User"

            heading = self.hero_banner()

            buttons = ctk.CTkFrame(heading, fg_color="transparent")
            buttons.pack(side="right", anchor="n", padx=(10, 24), pady=(26, 0))
            self.make_button(
                buttons, "Expense records", self.show_expenses, SOLID, 150
            ).pack(side="left")
            self.make_button(
                buttons, "Budget requests", self.show_budget_requests, OUTLINE, 150
            ).pack(side="left", padx=(10, 0))

            title_box = ctk.CTkFrame(heading, fg_color="transparent")
            title_box.pack(side="left", padx=(24, 0), pady=16)
            ctk.CTkLabel(
                title_box,
                text=f"Hello, {first_name[:1].upper() + first_name[1:]}",
                font=(FONT, 28, "bold"),
                text_color=ACCENT_TEXT,
            ).pack(anchor="w")
            for line in (
                f"{pending_requests} pending request"
                f"{'' if pending_requests == 1 else 's'}. "
                f"Remaining balance: {self.money(remaining)}.",
                " · ".join(
                    (
                        role,
                        department or "Department not set",
                        course_year or "Course/year not set",
                        datetime.now().strftime("%b %d, %Y"),
                    )
                ),
            ):
                ctk.CTkLabel(
                    title_box,
                    text=line,
                    font=(FONT, 13),
                    text_color=MUTED,
                    height=22,
                ).pack(anchor="w")

            # SUMMARY CARDS
            self.dashboard_heading("Budget summary")
            cards = ctk.CTkFrame(self.content, fg_color="transparent")
            cards.pack(fill="x", pady=(0, 14))
            for col in range(6):
                cards.grid_columnconfigure(col, weight=1, uniform="summary")

            summary = [
                ("Total budget", self.money(budget), ACCENT_TEXT, DOT_NAVY),
                ("Allocated funds", self.money(allocated), ACCENT_TEXT, DOT_BLUE),
                ("Total expenses", self.money(expenses), ACCENT_TEXT, DOT_RED),
                ("Remaining balance", self.money(remaining), STATUS_GREEN, DOT_GREEN),
                ("Budget utilization", f"{utilization:.1f}%", ACCENT_TEXT, DOT_GOLD),
                ("Pending requests", str(pending_requests), ACCENT_TEXT, DOT_GREY),
            ]
            for col, (label, value, value_color, dot) in enumerate(summary):
                card = self.make_card(cards)
                card.grid(row=0, column=col, sticky="nsew", padx=5, pady=3)
                ctk.CTkLabel(
                    card, text=value, font=(FONT, 21, "bold"), text_color=value_color
                ).pack(anchor="w", padx=16, pady=(16, 0))
                self.dot_label(card, label, color=dot).pack(
                    anchor="w", padx=16, pady=(0, 14)
                )

            # BUDGET ALERTS ------------------------------------------
            alerts = []

            if pending_requests:
                alerts.append(
                    f"{pending_requests} budget request(s) are waiting for review "
                    "in the Approval Workflow."
                )

            if allocated > 0 and remaining <= allocated * 0.1:
                alerts.append(
                    f"Only {self.money(max(remaining, 0))} of the allocated "
                    "budget is left after expenses."
                )

            # Utilization thresholds (75% warning, 90% critical, 100% used).
            if utilization_level != "ok":
                alerts.append(
                    f"Budget utilization is {utilization:.1f}% "
                    f"({utilization_label}). Recorded expenses are "
                    f"{self.money(expenses)} of the {self.money(budget)} budget."
                )

            strained = self.query(
                """
                SELECT COALESCE(ev.event_name, b.category, 'Unassigned'),
                       b.budget_year,
                       b.total_budget,
                       COALESCE((
                           SELECT SUM(x.amount)
                           FROM expenses x
                           JOIN allocations xa ON x.allocation_id=xa.allocation_id
                           WHERE xa.budget_id=b.budget_id
                       ), 0)
                FROM budgets b
                LEFT JOIN events ev ON b.event_id=ev.event_id
                WHERE b.total_budget > 0
                  AND COALESCE((
                          SELECT SUM(x.amount)
                          FROM expenses x
                          JOIN allocations xa ON x.allocation_id=xa.allocation_id
                          WHERE xa.budget_id=b.budget_id
                      ), 0) >= b.total_budget * %s / 100.0
                ORDER BY 4 DESC
                LIMIT 3
                """,
                (finance.WARNING_PERCENT,),
                fetch=True,
            )

            for event, year, plan_total, plan_spent in strained:
                percent = finance.utilization(plan_spent, plan_total)
                label, _level = finance.state(percent)
                alerts.append(
                    f"{event} ({year}) budget is {percent:.0f}% utilized ({label})."
                )

            # Liquidation deadlines: overdue first, then due within a week.
            overdue = self.query(
                """
                SELECT COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       l.due_date
                FROM liquidations l
                JOIN allocations a ON l.allocation_id=a.allocation_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE l.status IN ('Pending', 'Under Review')
                  AND l.due_date IS NOT NULL AND l.due_date < CURRENT_DATE
                ORDER BY l.due_date
                LIMIT 5
                """,
                fetch=True,
            )

            for event, deadline in overdue:
                alerts.append(
                    f"Liquidation overdue: {event} (deadline "
                    f"{deadline.strftime('%b %d, %Y')})."
                )

            due_soon = self.query(
                """
                SELECT COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       l.due_date
                FROM liquidations l
                JOIN allocations a ON l.allocation_id=a.allocation_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                WHERE l.status IN ('Pending', 'Under Review')
                  AND l.due_date BETWEEN CURRENT_DATE
                      AND CURRENT_DATE + INTERVAL '7 days'
                ORDER BY l.due_date
                LIMIT 5
                """,
                fetch=True,
            )

            for event, deadline in due_soon:
                alerts.append(
                    f"Liquidation due soon: {event} by "
                    f"{deadline.strftime('%b %d, %Y')}."
                )

            overallocated = self.get_total(
                "SELECT COUNT(*) FROM budgets b WHERE "
                "(SELECT COALESCE(SUM(a.allocated_amount),0) FROM allocations a "
                "WHERE a.budget_id=b.budget_id) > b.total_budget"
            )
            if overallocated:
                alerts.append(f"{int(overallocated)} budget plan(s) have allocations exceeding their planned total.")

            low_rows = self.query(
                """
                SELECT COALESCE(ev.event_name, c.category_name, 'Unassigned'),
                       b.budget_year,
                       a.allocated_amount,
                       a.allocated_amount
                          - COALESCE((
                              SELECT SUM(e.amount)
                              FROM expenses e
                              WHERE e.allocation_id=a.allocation_id
                          ), 0)

                FROM allocations a
                JOIN budgets b ON a.budget_id=b.budget_id
                LEFT JOIN events ev ON a.event_id=ev.event_id
                LEFT JOIN categories c ON a.category_id=c.category_id
                ORDER BY 4
                """,
                fetch=True,
            )

            for event, year, given, left in low_rows:
                given, left = float(given or 0), float(left or 0)
                if left <= 0:
                    alerts.append(f"{event} ({year}) has no balance left to spend.")
                elif left <= given * 0.1:
                    alerts.append(
                        f"{event} ({year}) is running low: {self.money(left)} of "
                        f"{self.money(given)} left."
                    )

            alert_card = self.make_card(self.content)
            alert_card.pack(fill="x", padx=5, pady=(0, 12))

            self.card_heading(
                alert_card,
                "Budget Alert",
                "Conditions that need attention right now",
            )

            if alerts:
                for message in alerts[:9]:
                    line = ctk.CTkFrame(alert_card, fg_color="transparent")
                    line.pack(fill="x", padx=22, pady=3)
                    ctk.CTkLabel(
                        line,
                        text="●",
                        font=(FONT, 12),
                        text_color=GOLD_TEXT,
                    ).pack(side="left")
                    ctk.CTkLabel(
                        line,
                        text=message,
                        font=(FONT, 12),
                        text_color=DARK,
                        anchor="w",
                        justify="left",
                        wraplength=760,
                    ).pack(side="left", padx=(6, 0))
                ctk.CTkFrame(
                    alert_card, width=10, height=10, fg_color="transparent"
                ).pack(pady=(0, 2))
            else:
                ctk.CTkLabel(
                    alert_card,
                    text="No budget alerts. Every allocation still has a balance.",
                    font=(FONT, 12),
                    text_color=STATUS_GREEN,
                    anchor="w",
                ).pack(anchor="w", padx=22, pady=(0, 18))

            # TWO-COLUMN DASHBOARD CONTENT
            lower = ctk.CTkFrame(self.content, fg_color="transparent")
            lower.pack(fill="both", expand=True, pady=(0, 6))
            lower.grid_columnconfigure(0, weight=1, uniform="dashboard_lower")
            lower.grid_columnconfigure(1, weight=1, uniform="dashboard_lower")

            # BUDGET OVERVIEW CARD
            overview = self.make_card(lower)
            overview.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
            self.card_heading(
                overview, "Budget Overview", "Allocation status for all budget years"
            )

            percent = min((allocated / budget) * 100, 100) if budget > 0 else 0
            ctk.CTkLabel(
                overview,
                text=f"{percent:.1f}%",
                font=(FONT, 32, "bold"),
                text_color=ACCENT_TEXT,
            ).pack(anchor="w", padx=22, pady=(6, 0))
            ctk.CTkLabel(
                overview,
                text="of the total budget allocated",
                font=(FONT, 12),
                text_color=MUTED,
            ).pack(anchor="w", padx=22, pady=(0, 12))

            # One bar: remaining (navy) + spent (gold) = allocated; the rest of
            # the track is still unallocated.
            track = ctk.CTkFrame(
                overview, height=12, corner_radius=6, fg_color=TRACK
            )
            track.pack(fill="x", padx=22, pady=(0, 16))
            track.pack_propagate(False)
            if budget > 0:
                left_share = max(min(remaining / budget, 1), 0)
                spent_share = max(min(expenses / budget, 1 - left_share), 0)
                if left_share > 0:
                    ctk.CTkFrame(
                        track, corner_radius=6, fg_color=PRIMARY
                    ).place(relx=0, rely=0, relwidth=left_share, relheight=1)
                if spent_share > 0:
                    ctk.CTkFrame(
                        track, corner_radius=0, fg_color=DOT_BLUE
                    ).place(relx=left_share, rely=0, relwidth=spent_share, relheight=1)

            legend = [
                ("Allocated", allocated, ACCENT_TEXT, DOT_NAVY),
                ("Unallocated", max(budget - allocated, 0), ACCENT_TEXT, TRACK),
                ("Remaining after expenses", remaining, DOT_BLUE, DOT_BLUE),
            ]
            # Keep all separators and legend rows inside one shared-width
            # container. This guarantees identical left/right edges and avoids
            # small gaps caused by separately padded sibling widgets.
            legend_rows = ctk.CTkFrame(overview, fg_color="transparent")
            legend_rows.pack(fill="x", padx=22, pady=(0, 0))

            for number, (label, amount, color, dot) in enumerate(legend):
                divider = ctk.CTkFrame(
                    legend_rows, height=1, fg_color=BORDER, corner_radius=0
                )
                divider.pack(fill="x", padx=0, pady=0)
                divider.pack_propagate(False)

                line = ctk.CTkFrame(legend_rows, fg_color="transparent")
                line.pack(fill="x", padx=0, pady=(7, 7))
                line.grid_columnconfigure(1, weight=1)
                ctk.CTkLabel(
                    line, text="●", font=(FONT, 9), text_color=dot, width=12
                ).pack(side="left", padx=(0, 6))
                ctk.CTkLabel(
                    line, text=label, font=(FONT, 12), text_color=DARK
                ).pack(side="left")
                ctk.CTkLabel(
                    line,
                    text=self.money(amount),
                    font=(FONT, 12, "bold"),
                    text_color=color,
                ).pack(side="right")
            ctk.CTkFrame(overview, height=10, fg_color="transparent").pack()

            # RECENT EXPENSES CARD
            recent = self.make_card(lower)
            recent.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)
            self.card_heading(
                recent, "Recent Expense Records", "Latest spending logged in the system"
            )

            transactions = self.query(
                """
                SELECT expense_date, description, amount
                FROM expenses
                ORDER BY expense_date DESC, expense_id DESC
                LIMIT 6
            """,
                fetch=True,
            )

            expense_rows = [
                (
                    (
                        expense_date.strftime("%b %d, %Y")
                        if hasattr(expense_date, "strftime")
                        else str(expense_date)
                    ),
                    self.shorten(description, 30),
                    self.money(amount),
                    "Expense",
                )
                for expense_date, description, amount in transactions
            ]

            self.data_table(
                recent,
                ["Date", "Description", "Amount", "Type"],
                [2, 4, 2, 2],
                expense_rows,
                empty_text="No expense records available yet.",
                pill_cols=(3,),
            )

            footer = ctk.CTkFrame(recent, fg_color="transparent")
            footer.pack(fill="x", padx=14, pady=(0, 16))
            self.make_button(
                footer, "View all expenses", self.show_expenses, OUTLINE, 150
            ).pack(side="right")

            # UPCOMING EVENTS + RECENT ACTIVITY --------------------------
            extra = ctk.CTkFrame(self.content, fg_color="transparent")
            extra.pack(fill="x", pady=(0, 12))
            extra.grid_columnconfigure(0, weight=1, uniform="dashboard_extra")
            extra.grid_columnconfigure(1, weight=1, uniform="dashboard_extra")

            events_card = self.make_card(extra)
            events_card.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

            self.card_heading(
                events_card,
                "Upcoming Events & Allocations",
                f"{self.money(allocated)} of the budget is allocated so far",
            )
            ctk.CTkFrame(events_card, height=1, fg_color=BORDER, corner_radius=0).pack(
                fill="x", padx=22
            )

            upcoming = self.query(
                """
                SELECT event_date, title, details
                FROM calendar_events
                WHERE event_date >= CURRENT_DATE
                ORDER BY event_date, event_id
                LIMIT 4
                """,
                fetch=True,
            )

            if not upcoming:
                ctk.CTkLabel(
                    events_card,
                    text="No upcoming events on the calendar.",
                    font=(FONT, 12),
                    text_color=MUTED,
                    height=60,
                ).pack(fill="x")

            for when, title, details in upcoming:
                row = ctk.CTkFrame(events_card, fg_color="transparent")
                row.pack(fill="x", padx=22, pady=(12, 0))
                badge = ctk.CTkFrame(
                    row, width=46, height=46, corner_radius=10, fg_color=PILL_GOLD_BG
                )
                badge.pack(side="left")
                badge.pack_propagate(False)
                month = when.strftime("%b").upper() if hasattr(when, "strftime") else ""
                day = when.strftime("%d").lstrip("0") if hasattr(when, "strftime") else ""
                ctk.CTkLabel(
                    badge, text=month, font=(FONT, 9, "bold"), text_color=PILL_GOLD_FG,
                    height=12,
                ).pack(pady=(6, 0))
                ctk.CTkLabel(
                    badge, text=day, font=(FONT, 15, "bold"), text_color=DARK, height=18
                ).pack()
                text_col = ctk.CTkFrame(row, fg_color="transparent")
                text_col.pack(side="left", padx=(14, 0))
                ctk.CTkLabel(
                    text_col,
                    text=self.shorten(title, 36),
                    font=(FONT, 13, "bold"),
                    text_color=DARK,
                    height=20,
                ).pack(anchor="w")
                if details:
                    ctk.CTkLabel(
                        text_col,
                        text=self.shorten(details, 44),
                        font=(FONT, 11),
                        text_color=MUTED,
                        height=16,
                    ).pack(anchor="w")
            ctk.CTkFrame(events_card, height=14, fg_color="transparent").pack()

            activity_card = self.make_card(extra)
            activity_card.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)

            self.card_heading(
                activity_card, "Recent Activities", "The latest actions saved in FundTrack"
            )

            # Account and sign-in history is for administrators only.
            hidden = (
                ""
                if self.current_role() == "Admin"
                else "WHERE table_name NOT IN ('Users', 'Sessions')"
            )

            recent_actions = self.query(
                f"""
                SELECT changed_at, username, action
                FROM audit_logs
                {hidden}
                ORDER BY changed_at DESC, log_id DESC
                LIMIT 5
                """,
                fetch=True,
            )

            activity_rows = [
                (
                    (
                        when.strftime("%b %d, %Y")
                        if hasattr(when, "strftime")
                        else str(when)
                    ),
                    action,
                    self.shorten(username or "—", 18),
                )
                for when, username, action in recent_actions
            ]

            self.data_table(
                activity_card,
                ["Date", "Action", "By"],
                [3, 2, 3],
                activity_rows,
                empty_text="No activity recorded yet.",
                pill_cols=(1,),
            )

            ctk.CTkLabel(
                self.content,
                text="FundTrack: budget planning, allocation and expense "
                "monitoring for Marikina Polytechnic College.",
                font=(FONT, 12),
                text_color=MUTED,
            ).pack(anchor="w", padx=5, pady=(4, 8))

        except Error as error:
            self.db_error(error)

    def dashboard_heading(self, text):

        ctk.CTkLabel(
            self.content, text=text, font=(FONT, 15, "bold"), text_color=ACCENT_TEXT
        ).pack(anchor="w", padx=5, pady=(0, 6))

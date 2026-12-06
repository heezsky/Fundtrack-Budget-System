"""FundTrack desktop application entry point."""

from datetime import datetime, timedelta
import base64
import io
from tkinter import messagebox

from PIL import Image
from assets.logo import COLLEGE_LOGO_DATA
from config.theme import BG
from ui.widgets.visuals import VisualsMixin
from ui.navigation import NavigationMixin
from ui.widgets.components import ComponentsMixin
from ui.views.authentication import AuthenticationView
from ui.views.dashboard import DashboardView
from ui.views.calendar import CalendarView
from ui.views.budget_planning import BudgetPlanningView
from ui.views.budget_allocation import BudgetAllocationView
from ui.views.budget_requests import BudgetRequestView
from ui.views.approval_workflow import ApprovalWorkflowView
from ui.views.liquidations import LiquidationView
from ui.views.expenses import ExpensesView
from ui.views.reports import ReportsView
from ui.views.transparency import TransparencyView
from ui.views.audit_trail import AuditTrailView
from ui.views.users import UsersView
from ui.views.settings import SettingsView
from ui.widgets.records import RecordsMixin
from ui.widgets.attachments_ui import AttachmentsMixin
from ui.dialogs import DialogsMixin


class FundTrack(
    VisualsMixin,
    NavigationMixin,
    ComponentsMixin,
    AuthenticationView,
    DashboardView,
    CalendarView,
    BudgetPlanningView,
    BudgetAllocationView,
    BudgetRequestView,
    ApprovalWorkflowView,
    LiquidationView,
    ExpensesView,
    ReportsView,
    TransparencyView,
    AuditTrailView,
    UsersView,
    SettingsView,
    RecordsMixin,
    AttachmentsMixin,
    DialogsMixin,
):
    def __init__(self, root):

        self.root = root

        self.root.title("FundTrack | Marikina Polytechnic College")

        self.root.geometry("1200x800")
        # Allow a narrow window for a phone-sized/responsive preview.
        self.root.minsize(360, 600)
        self.root.configure(fg_color=BG)
        self.root.bind("<Configure>", self.handle_responsive_resize, add="+")
        # Activity tracking is bound once for the lifetime of the window; doing
        # it at sign-in would add a new handler on every login.
        self.root.bind("<Button-1>", lambda event: self.session_touch(), add="+")
        self.root.bind("<Key>", lambda event: self.session_touch(), add="+")
        self._responsive_last_width = 1200
        self._responsive_mode = "desktop"

        self.user_id = None
        self.username = None
        self.role = None

        self.content = None
        self.dashboard_clock = None
        self.clock_job = None

        # Session inactivity tracking: a forgotten open window must not stay
        # signed in with an administrator's rights indefinitely.
        self.session_last_activity = None
        self.session_timer = None

        # Animation state
        self.fade_job = None
        self.login_card = None
        self.page_cover = None

        # Sliding menu marker state
        self.nav_indicator = None
        self.nav_job = None
        self.nav_ind_y = None
        self.nav_active_key = None
        self.nav_commands = {}
        self.nav_glide = None

        self.login_button = None

        self.nav_buttons = {}
        self.sidebar_collapsed = False
        self.nav_labels = {}
        self.sidebar_group_labels = []
        self.profile_labels = []
        self.theme_mode = "light"
        self.nav_icon_images = {}
        self.current_page_key = "dashboard"

        # Load the exact MPC logo embedded in this file.
        self.college_logo = Image.open(
            io.BytesIO(base64.b64decode(COLLEGE_LOGO_DATA))
        ).convert("RGBA")

        self.show_login()

    # ------------------------------------------------------------------
    # Session lifetime
    # ------------------------------------------------------------------

    SESSION_IDLE_MINUTES = 30

    def session_touch(self):
        """Record activity, restarting the idle countdown."""

        self.session_last_activity = datetime.now()

    def session_watch(self):
        """Sign out after the idle limit. Re-arms itself while signed in."""

        self.session_timer = None

        if self.user_id is None:
            return

        last = self.session_last_activity or datetime.now()

        if datetime.now() - last >= timedelta(minutes=self.SESSION_IDLE_MINUTES):
            self.session_last_activity = None
            try:
                messagebox.showinfo(
                    "Signed out",
                    f"You were signed out after {self.SESSION_IDLE_MINUTES} "
                    "minutes without activity. Please sign in again.",
                )
            except Exception:  # noqa: BLE001 - the window may already be gone
                pass
            self.logout(confirm=False)
            return

        try:
            self.session_timer = self.root.after(60_000, self.session_watch)
        except Exception:  # noqa: BLE001
            self.session_timer = None

    def session_start(self):
        """Begin the idle countdown for a fresh sign-in."""

        self.session_touch()

        if self.session_timer is None:
            try:
                self.session_timer = self.root.after(60_000, self.session_watch)
            except Exception:  # noqa: BLE001
                self.session_timer = None

    def session_stop(self):
        """Cancel the idle countdown on sign-out."""

        if self.session_timer is not None:
            try:
                self.root.after_cancel(self.session_timer)
            except Exception:  # noqa: BLE001
                pass

            self.session_timer = None

        self.session_last_activity = None

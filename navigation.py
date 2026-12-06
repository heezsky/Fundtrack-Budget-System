"""Application shell: sidebar, header, page switching and responsive layout."""

import math
import time
import tkinter as tk
from config.theme import NAV_ACTIVE, NAV_ACTIVE_TEXT, NAV_HOVER, NAV_TEXT


class NavigationMixin:
    def nav_go(self, key):

        # A Main Menu item was clicked.
        #
        # The yellow marker glides FIRST (nothing else is running, so
        # it is perfectly smooth). The page is opened right after the
        # marker has arrived, so the page build can never freeze or
        # stutter the glide.

        command = self.nav_commands.get(key)

        if command is None:
            return

        # A glide is already running: ignore extra clicks

        if self.nav_job is not None:
            return

        # Clicking the active item simply reloads that page

        if key == self.nav_active_key:
            command()
            return

        self.set_active(key, on_done=command)

    def nav_hover(self, key, inside):

        # Soft hover fade for the menu items that are not active

        button = self.nav_buttons.get(key)

        if button is None or key == self.nav_active_key or self.nav_job is not None:
            return

        try:

            if inside:

                self.tween_button(button, NAV_HOVER, 0.15)

            else:

                self.tween_button(
                    button, self.parent_color(button), 0.20, finish_raw="transparent"
                )

        except tk.TclError:
            return

    def move_nav_indicator(self, key, tries=0, on_done=None, previous=None):

        # The yellow marker glides to the chosen menu item.
        #
        # It travels ONLY inside the empty strip at the left edge of
        # the sidebar (its size is worked out in real screen pixels,
        # so it always stays inside the strip, even on high-DPI
        # screens). It never touches or covers any menu item.
        #
        # One single timer drives everything, so it all stays in sync:
        #   first half  : the marker leaves, the old item fades out
        #   second half : the marker arrives, the new item fades in
        # Two items are never yellow at the same time.
        #
        # on_done is called when the marker has arrived. The page
        # is built only after that, so the glide is never frozen.

        indicator = self.nav_indicator
        button = self.nav_buttons.get(key)

        def done():

            if on_done is not None:
                on_done()

        if indicator is None or button is None:
            done()
            return

        # ---------- measure ----------

        try:

            width = button.winfo_width()
            height = button.winfo_height()

            # Menu not drawn yet (first load): try again in a moment

            if width <= 1 or height <= 1:

                if tries < 30:

                    self.root.after(
                        30,
                        lambda: (
                            self.nav_active_key == key
                            and self.move_nav_indicator(
                                key, tries + 1, on_done, previous
                            )
                        ),
                    )

                else:
                    done()

                return

            logical_h = self.px_to_logical(button, height) or height
            scale = height / logical_h if logical_h else 1.0

            # Empty strip on the left of the menu items (real pixels)

            strip = max(button.winfo_x(), 4)

            bar_logical_h = max(logical_h - 14, 10)
            bar_real_h = bar_logical_h * scale

            bar_logical_w = min(5, max((strip - 2) / scale, 2))
            bar_real_w = bar_logical_w * scale

            bar_x = int(round(max((strip - bar_real_w) / 2, 0)))

            target_y = button.winfo_y() + (height - bar_real_h) / 2

        except tk.TclError:
            done()
            return

        # ---------- stop a glide that is still running ----------

        if self.nav_job is not None:

            try:
                self.root.after_cancel(self.nav_job)
            except (tk.TclError, ValueError):
                pass

            self.nav_job = None

            glide = self.nav_glide

            if glide is not None:
                glide["snap"]()

            self.nav_glide = None

        try:

            indicator.configure(width=bar_logical_w, height=bar_logical_h)

            # First time: simply appear on the active item

            if self.nav_ind_y is None:

                indicator.place(x=bar_x, y=int(round(target_y)))

                self.nav_ind_y = float(target_y)

                self.fill_nav_item(button)

                done()
                return

            start_y = self.nav_ind_y

            # Same spot (page reloaded): nothing has to travel

            if abs(start_y - target_y) < 1:

                indicator.place_configure(x=bar_x, y=int(round(target_y)))

                self.nav_ind_y = float(target_y)

                if not getattr(button, "_nav_filled", False):
                    self.fill_nav_item(button)

                done()
                return

            indicator.place_configure(x=bar_x)

        except tk.TclError:
            done()
            return

        # ---------- glide ----------

        sidebar_color = self.parent_color(button)

        prev_button = None

        if previous is not None and previous != key:
            prev_button = self.nav_buttons.get(previous)

        self.cancel_tween(button)

        if prev_button is not None:
            self.cancel_tween(prev_button)

        # The new item starts from whatever color it has right now
        # (for example the hover color), so there is never a jump

        rise_bg = self.resolve_color(
            getattr(button, "_anim_cur", sidebar_color), sidebar_color
        )

        distance = abs(target_y - start_y)

        duration = min(0.24 + distance / 1800, 0.40)

        state = {"started": None, "prev_done": False}

        def finish_state():

            # Puts everything in its final position and color

            try:

                indicator.place_configure(y=int(round(target_y)))

                self.nav_ind_y = float(target_y)

                if prev_button is not None and prev_button.winfo_exists():

                    prev_button.configure(fg_color="transparent", text_color=NAV_TEXT)

                    prev_button._anim_cur = sidebar_color
                    prev_button._nav_text = NAV_TEXT
                    prev_button._nav_filled = False

                if button.winfo_exists():
                    self.fill_nav_item(button)

            except tk.TclError:
                return

        self.nav_glide = {"snap": finish_state}

        def tick():

            try:

                if not indicator.winfo_exists():
                    return

                if state["started"] is None:
                    state["started"] = time.perf_counter()

                progress = min((time.perf_counter() - state["started"]) / duration, 1.0)

                # Marker position

                current = start_y + ((target_y - start_y) * self.ease_in_out(progress))

                indicator.place_configure(y=int(round(current)))

                self.nav_ind_y = current

                # First half: old item fades out

                if prev_button is not None and not state["prev_done"]:

                    leave = self.ease_out(progress / 0.5)

                    bg = self.blend(NAV_ACTIVE, sidebar_color, leave)
                    fg = NAV_TEXT

                    prev_button.configure(fg_color=bg, text_color=fg)

                    prev_button._anim_cur = bg
                    prev_button._nav_text = fg

                    if progress >= 0.5:

                        state["prev_done"] = True

                        prev_button.configure(fg_color="transparent", text_color=NAV_TEXT)

                        prev_button._anim_cur = sidebar_color
                        prev_button._nav_text = NAV_TEXT
                        prev_button._nav_filled = False

                # Second half: new item fades in

                if progress > 0.5 and progress < 1.0:

                    arrive = self.ease_out((progress - 0.5) / 0.5)

                    bg = self.blend(rise_bg, NAV_ACTIVE, arrive)
                    fg = NAV_ACTIVE_TEXT

                    button.configure(fg_color=bg, text_color=fg)

                    button._anim_cur = bg
                    button._nav_text = fg

                if progress < 1.0:

                    self.nav_job = self.root.after(8, tick)

                else:

                    self.nav_job = None
                    self.nav_glide = None

                    finish_state()

                    # Marker has arrived: now open the page

                    done()

            except tk.TclError:
                return

        # Start on the next idle moment so the glide is time based
        # from its very first frame

        self.nav_job = self.root.after(1, tick)

    def nav_indicator_click(self):

        # Clicking the active item reloads that page
        # (kept so old calls never break)

        command = self.nav_commands.get(self.nav_active_key)

        if command is not None:
            command()

    def wiggle(self, widget, duration=0.60, amplitude=6.0, frequency=3.5):

        # Smooth side-to-side wiggle that fades out gradually

        if widget.winfo_manager() != "place":
            return

        job = getattr(widget, "_wiggle_job", None)

        if job is not None:
            try:
                self.root.after_cancel(job)
            except (tk.TclError, ValueError):
                pass

        started = time.perf_counter()

        def tick():

            try:

                if not widget.winfo_exists():
                    return

                elapsed = time.perf_counter() - started

                progress = min(elapsed / duration, 1.0)

                # Strength fades out smoothly toward the end

                fade = (1 - progress) ** 2

                angle = 2 * math.pi * frequency * elapsed

                dx = amplitude * math.sin(angle) * fade
                dy = 1.6 * math.sin(angle * 2) * fade

                if progress < 1.0:

                    widget.place_configure(x=int(round(dx)), y=int(round(dy)))

                    widget._wiggle_job = self.root.after(10, tick)

                else:

                    widget.place_configure(x=0, y=0)
                    widget._wiggle_job = None

            except tk.TclError:
                return

        tick()

    def press_login(self):

        # Enter key behaves exactly like tapping the LOGIN button

        button = self.login_button

        try:

            if (
                button is not None
                and button.winfo_exists()
                and getattr(button, "_anim_ready", False)
            ):

                button.invoke()
                return

        except tk.TclError:
            pass

        self.login()

    def scroll_to_top(self):

        # Every new page starts from the top

        try:
            self.content._parent_canvas.yview_moveto(0)
        except Exception:
            pass

    def clear_screen(self):

        # Stop the dashboard clock loop before widgets are destroyed

        if self.clock_job is not None:
            try:
                self.root.after_cancel(self.clock_job)
            except tk.TclError:
                pass
            self.clock_job = None

        self.dashboard_clock = None
        self.nav_buttons = {}
        self.login_card = None
        self.page_cover = None

        if self.nav_job is not None:
            try:
                self.root.after_cancel(self.nav_job)
            except (tk.TclError, ValueError):
                pass

        self.nav_job = None
        self.nav_glide = None
        self.nav_indicator = None
        self.nav_ind_y = None
        self.nav_active_key = None
        self.nav_commands = {}
        self.login_button = None

        for widget in self.root.winfo_children():
            widget.destroy()

        # Animation: fade the next screen in
        self.fade_in()

        # Animation: add hover/press effects once the screen is built
        self.schedule_animations()

    def clear_content(self):

        # Animation: hide the swap behind a cover, then reveal the page
        covered = self.cover_page()

        if self.content:
            for widget in self.content.winfo_children():
                widget.destroy()

        self.scroll_to_top()

        # Animation: hover/press effects for the new page
        # (when a cover is used, begin_reveal does this instead)
        if not covered:
            self.schedule_animations()

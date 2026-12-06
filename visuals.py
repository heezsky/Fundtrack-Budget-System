"""Animations, charts and logo rendering helpers."""

import customtkinter as ctk
import time
import tkinter as tk
from config.theme import (
    BG,
    BORDER,
    NAV_ACTIVE,
    NAV_ACTIVE_TEXT,
    NAV_TEXT,
    PRIMARY,
)


class VisualsMixin:
    def add_college_logo(self, parent, size=48):
        """Display the original MPC logo without altering the image."""

        logo_image = ctk.CTkImage(
            light_image=self.college_logo,
            dark_image=self.college_logo,
            size=(size, size),
        )

        logo_label = ctk.CTkLabel(
            parent,
            text="",
            image=logo_image,
            width=size,
            height=size,
            fg_color="transparent",
        )
        # Keep a reference so Tkinter does not discard the image.
        logo_label.logo_image = logo_image
        return logo_label

    def ease_out(self, t):

        # Smooth deceleration curve (0 -> 1)
        t = max(0.0, min(1.0, t))
        return 1 - (1 - t) ** 3

    def ease_in_out(self, t):

        # Gentle start and gentle finish (0 -> 1)
        t = max(0.0, min(1.0, t))
        return 3 * t * t - 2 * t * t * t

    def fade_in(self, duration=0.30):

        # Fades the whole window in after a screen change
        # (time based, so it stays smooth even on slower PCs)

        if self.fade_job is not None:
            try:
                self.root.after_cancel(self.fade_job)
            except (tk.TclError, ValueError):
                pass
            self.fade_job = None

        try:
            self.root.attributes("-alpha", 0.0)
        except tk.TclError:
            return

        started = time.perf_counter()

        def tick():

            try:

                progress = min((time.perf_counter() - started) / duration, 1.0)

                self.root.attributes("-alpha", self.ease_out(progress))

                if progress < 1.0:
                    self.fade_job = self.root.after(12, tick)
                else:
                    self.fade_job = None

            except tk.TclError:
                self.fade_job = None

        tick()

    def animate_money(self, label, target, duration=0):

        # Numbers no longer count up: the final value is shown directly

        try:

            if label.winfo_exists():
                label.configure(text=self.money(target))

        except tk.TclError:
            return

    def slide_in(self, widget, relx=0.5, start_rely=0.58, end_rely=0.5, duration=450):

        # Slides a placed widget upward into position (time based)

        total = duration / 1000
        started = time.perf_counter()

        def tick():

            try:

                if not widget.winfo_exists():
                    return

                progress = min((time.perf_counter() - started) / total, 1.0)

                rely = start_rely + ((end_rely - start_rely) * self.ease_out(progress))

                widget.place_configure(relx=relx, rely=rely, anchor="center")

                if progress < 1.0:
                    self.root.after(10, tick)

            except tk.TclError:
                return

        tick()

    def shake(self, widget, distance=12, rounds=3):

        # Damped left-right shake for a wrong login
        # (the movement gets smaller each time, like a real shake)

        offsets = []

        for i in range(rounds * 2):

            strength = distance * (1 - i / (rounds * 2))

            offsets.append(strength if i % 2 == 0 else -strength)

        offsets.append(0)

        def tick(index):

            try:

                if not widget.winfo_exists():
                    return

                widget.place_configure(x=int(offsets[index]))

                if index < len(offsets) - 1:
                    self.root.after(28, lambda: tick(index + 1))

            except tk.TclError:
                return

        tick(0)

    def resolve_color(self, value, fallback=BG):

        # Turns a CustomTkinter color value into a plain hex string

        if isinstance(value, (tuple, list)) and value:
            value = value[0]

        if isinstance(value, str) and value.startswith("#") and len(value) == 7:
            return value

        return fallback

    def parent_color(self, widget):

        # Finds the first solid background color above a widget

        parent = widget.master

        for _ in range(10):

            if parent is None:
                break

            try:

                color = self.resolve_color(parent.cget("fg_color"), None)

                if color:
                    return color

            except Exception:
                pass

            parent = getattr(parent, "master", None)

        return BG

    def blend(self, start, end, t):

        # Mixes two hex colors (t = 0 gives start, t = 1 gives end)

        s = start.lstrip("#")
        e = end.lstrip("#")

        channels = []

        for i in (0, 2, 4):

            a = int(s[i : i + 2], 16)
            b = int(e[i : i + 2], 16)

            channels.append(round(a + (b - a) * t))

        return "#{:02X}{:02X}{:02X}".format(*channels)

    def darken(self, color, amount=0.18):

        return self.blend(color, "#000000", amount)

    def px_to_logical(self, widget, value):

        # Converts real screen pixels back to CustomTkinter units
        # (so the menu marker is sized correctly on high-DPI screens)

        try:
            return widget._reverse_widget_scaling(value)
        except Exception:
            return value

    def tween_border(self, widget, target, duration=0.20):

        # Smoothly fades a widget's border color

        job = getattr(widget, "_bd_job", None)

        if job is not None:
            try:
                self.root.after_cancel(job)
            except (tk.TclError, ValueError):
                pass

        widget._bd_job = None

        start = getattr(widget, "_bd_cur", BORDER)
        started = time.perf_counter()

        def tick():

            try:

                if not widget.winfo_exists():
                    return

                progress = min((time.perf_counter() - started) / duration, 1.0)

                color = self.blend(start, target, self.ease_out(progress))

                widget.configure(border_color=color)
                widget._bd_cur = color

                if progress < 1.0:
                    widget._bd_job = self.root.after(12, tick)
                else:
                    widget._bd_job = None

            except tk.TclError:
                return

        tick()

    def animate_entry(self, entry):

        # Border picks up the accent while a field is focused

        if getattr(entry, "_anim_ready", False):
            return

        try:
            if int(entry.cget("border_width")) <= 0:
                return
        except Exception:
            return

        entry._anim_ready = True
        entry._bd_cur = BORDER

        entry.bind("<FocusIn>", lambda event: self.tween_border(entry, PRIMARY), add="+")

        entry.bind(
            "<FocusOut>", lambda event: self.tween_border(entry, BORDER, 0.25), add="+"
        )

    def cancel_tween(self, button):

        job = getattr(button, "_anim_job", None)

        if job is not None:
            try:
                self.root.after_cancel(job)
            except (tk.TclError, ValueError):
                pass

        button._anim_job = None

    def tween_button(self, button, target, duration=0.16, finish_raw=None):

        # Smoothly fades a button's background to a target color.
        # Time based: the fade always takes the same time, so it
        # never looks slow or choppy.

        self.cancel_tween(button)

        start = getattr(button, "_anim_cur", target)
        started = time.perf_counter()

        def tick():

            try:

                if not button.winfo_exists():
                    return

                progress = min((time.perf_counter() - started) / duration, 1.0)

                color = self.blend(start, target, self.ease_out(progress))

                button.configure(fg_color=color)
                button._anim_cur = color

                if progress < 1.0:

                    button._anim_job = self.root.after(12, tick)

                else:

                    button._anim_job = None

                    if finish_raw is not None:
                        button.configure(fg_color=finish_raw)

            except tk.TclError:
                return

        tick()

    def button_hover_target(self, button):

        base = self.resolve_color(button._anim_base, self.parent_color(button))

        return self.resolve_color(button.cget("hover_color"), self.darken(base))

    def button_base_target(self, button):

        raw = button._anim_base

        target = self.resolve_color(raw, self.parent_color(button))

        finish = "transparent" if raw == "transparent" else None

        return target, finish

    def reset_button_base(self, button, raw):

        # Called when a button's normal color is changed by the app

        self.cancel_tween(button)

        button._anim_base = raw

        button._anim_cur = self.resolve_color(raw, self.parent_color(button))

        if getattr(button, "_anim_inside", False):

            self.tween_button(button, self.button_hover_target(button))

    def press_visual(self, button):

        # Button sinks: darker color plus a light inner ring

        try:

            pressed = self.darken(self.button_hover_target(button), 0.20)

            ring = self.blend(pressed, "#FFFFFF", 0.40)

            button.configure(border_width=2, border_color=ring)

            self.tween_button(button, pressed, duration=0.08)

        except tk.TclError:
            return

    def release_visual(self, button):

        # Button springs back to its hover or normal color

        try:

            if not button.winfo_exists():
                return

            button.configure(border_width=button._anim_border)

            if button._anim_inside:

                self.tween_button(
                    button, self.button_hover_target(button), duration=0.22
                )

            else:

                target, finish = self.button_base_target(button)

                self.tween_button(button, target, duration=0.22, finish_raw=finish)

        except tk.TclError:
            return

    def tween_nav_item(self, button, active, duration=0.20):

        # Fades a menu item to the navy highlight (active) or back to the sidebar
        # color (not active). Background and text fade together, and
        # the menu item never sits under another widget.

        self.cancel_tween(button)

        try:

            if active:
                bg_target = NAV_ACTIVE
                text_target = NAV_ACTIVE_TEXT
                finish = None
            else:
                bg_target = self.parent_color(button)
                text_target = NAV_TEXT
                finish = "transparent"

            bg_start = getattr(button, "_anim_cur", bg_target)
            text_start = getattr(button, "_nav_text", NAV_TEXT)

            button._nav_filled = active

        except tk.TclError:
            return

        started = time.perf_counter()

        def tick():

            try:

                if not button.winfo_exists():
                    return

                progress = min((time.perf_counter() - started) / duration, 1.0)

                eased = self.ease_out(progress)

                bg = self.blend(bg_start, bg_target, eased)
                fg = self.blend(text_start, text_target, eased)

                button.configure(fg_color=bg, text_color=fg)

                button._anim_cur = bg
                button._nav_text = fg

                if progress < 1.0:

                    button._anim_job = self.root.after(12, tick)

                else:

                    button._anim_job = None
                    button._nav_text = text_target

                    if finish is not None:
                        button.configure(fg_color=finish)

            except tk.TclError:
                return

        tick()

    def fill_nav_item(self, button):

        # Menu item becomes the active (navy highlight) one right away

        self.cancel_tween(button)

        button.configure(fg_color=NAV_ACTIVE, text_color=NAV_ACTIVE_TEXT)

        button._anim_cur = NAV_ACTIVE
        button._nav_text = NAV_ACTIVE_TEXT
        button._nav_filled = True

    def animate_button(self, button):

        # Smooth hover fade + visible press animation for a button

        if getattr(button, "_anim_ready", False):
            return

        button._anim_ready = True
        button._anim_job = None
        button._anim_inside = False
        button._anim_busy = False

        try:
            button._anim_border = int(button.cget("border_width"))
        except Exception:
            button._anim_border = 0

        if not hasattr(button, "_anim_base"):

            button._anim_base = button.cget("fg_color")

            button._anim_cur = self.resolve_color(
                button._anim_base, self.parent_color(button)
            )

        # Turn off the instant built-in hover so our fade is smooth

        try:
            button.configure(hover=False)
        except Exception:
            try:
                button._hover = False
            except Exception:
                pass

        # HOVER

        def on_enter(event=None):

            try:

                button._anim_inside = True

                if button._anim_busy:
                    return

                self.tween_button(
                    button, self.button_hover_target(button), duration=0.16
                )

            except tk.TclError:
                return

        def on_leave(event=None):

            try:

                button._anim_inside = False

                if button._anim_busy:
                    return

                target, finish = self.button_base_target(button)

                self.tween_button(button, target, duration=0.24, finish_raw=finish)

            except tk.TclError:
                return

        button.bind("<Enter>", on_enter, add="+")
        button.bind("<Leave>", on_leave, add="+")

        # CLICK: show the press first, then run the real action

        original = getattr(button, "_command", None)

        if original is None:
            return

        def wrapped():

            if button._anim_busy:
                return

            button._anim_busy = True

            self.press_visual(button)

            # Animation: flagged buttons (LOGIN) wiggle when tapped
            if getattr(button, "_wiggle", False):
                self.wiggle(button)

            def run():

                try:

                    # The screen can change while the press animation runs;
                    # never fire a stale action against destroyed widgets.

                    if not button.winfo_exists():
                        return

                    self.release_visual(button)

                    original()

                except tk.TclError:
                    return

                finally:

                    try:
                        button._anim_busy = False
                    except Exception:
                        pass

            self.root.after(170 if getattr(button, "_wiggle", False) else 120, run)

        button.configure(command=wrapped)

    def apply_animations(self, widget=None):

        # Walks the widget tree and animates new buttons and entries

        if widget is None:
            widget = self.root

        try:
            children = widget.winfo_children()
        except tk.TclError:
            return

        for child in children:

            try:

                if isinstance(child, ctk.CTkButton):

                    # Main Menu items have their own animation
                    # (the sliding yellow marker), so they are skipped here
                    if not getattr(child, "_nav_item", False):
                        self.animate_button(child)

                elif isinstance(child, ctk.CTkEntry):
                    self.animate_entry(child)

            except tk.TclError:
                continue

            self.apply_animations(child)

    def schedule_animations(self, widget=None, delay=40):

        self.root.after(delay, lambda: self.apply_animations(widget))

    def cover_page(self):

        # The old page is hidden behind a cover at the same moment
        # it is removed, so there is never a flicker or half-built page
        # Returns True when a cover was placed (the reveal will then
        # also take care of the hover/press animations)

        try:

            if self.page_cover is not None:
                try:
                    self.page_cover.destroy()
                except tk.TclError:
                    pass
                self.page_cover = None

            if not self.content or not self.content.winfo_exists():
                return False

            parent = getattr(self.content, "_parent_frame", None) or self.content.master

            full = parent.winfo_height()

            if full < 50:
                return False

            cover = tk.Frame(parent, bg=BG)

            cover.place(x=0, rely=1.0, anchor="sw", relwidth=1.0, height=full)

            cover.lift()

            self.page_cover = cover

            # Start the reveal once the new page has been built
            # (the page is built right after this call returns)

            self.root.after(1, lambda: self.begin_reveal(cover, full))

            return True

        except tk.TclError:
            return False

    def begin_reveal(self, cover, full):

        # The heavy work (layout + animation setup) is finished while
        # the page is still hidden, so the slide itself never stutters

        try:

            if not cover.winfo_exists() or self.page_cover is not cover:
                return

            self.root.update_idletasks()

            self.apply_animations(self.content)

            self.root.update_idletasks()

        except tk.TclError:
            return

        self.reveal_page(cover, full)

    def reveal_page(self, cover, full, duration=0.30):

        # The cover glides away downward and the new page appears

        started = time.perf_counter()

        def tick():

            try:

                if not cover.winfo_exists():
                    return

                progress = min((time.perf_counter() - started) / duration, 1.0)

                height = int(full * (1 - self.ease_in_out(progress)))

                if progress >= 1.0 or height <= 0:

                    cover.destroy()

                    if self.page_cover is cover:
                        self.page_cover = None

                    return

                cover.place_configure(height=height)

                self.root.after(8, tick)

            except tk.TclError:
                return

        tick()

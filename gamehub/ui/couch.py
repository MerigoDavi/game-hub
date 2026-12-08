"""Couch mode: fullscreen, bigger cards, and the whole hub driven by a game pad."""
from __future__ import annotations

from gi.repository import GLib, Gtk

DIRECTIONS = {
    "up": Gtk.DirectionType.UP, "down": Gtk.DirectionType.DOWN,
    "left": Gtk.DirectionType.LEFT, "right": Gtk.DirectionType.RIGHT,
}


class Couch:
    def __init__(self, window, shelf, on_change=None):
        self.window, self.shelf = window, shelf
        self.on_change = on_change
        self.active = False

    def set_active(self, on: bool) -> None:
        if on == self.active:
            return
        self.active = on
        if on:
            self.window.add_css_class("couch")
            self.window.fullscreen()
        else:
            self.window.remove_css_class("couch")
            self.window.unfullscreen()
        self.shelf.couch = on
        if self.on_change:
            self.on_change(on)  # the window rebuilds the shelf at the new card size
        if on:
            GLib.idle_add(self._focus_first)  # after the shelf's own refocus

    def toggle(self) -> None:
        self.set_active(not self.active)

    def _focus_first(self) -> bool:
        focus = self.window.get_focus()
        if focus is None or not focus.is_visible() or not focus.get_mapped():
            self.window.child_focus(Gtk.DirectionType.TAB_FORWARD)
        return False

    def handle(self, action: str) -> None:
        """One pad action (see padmap). Dialogs take priority over the shelf."""
        dialog = self.window.get_visible_dialog()
        if getattr(dialog, "owns_pad", False):
            return  # the pad test needs every button; the dialog closes by mouse/Escape
        if action == "menu":
            if dialog is None:
                self.toggle()
        elif action == "back":
            if dialog is not None:
                dialog.close()
            elif self.active:
                self.set_active(False)
        elif action == "activate":
            self._press()
        elif action in DIRECTIONS:
            target = dialog if dialog is not None else self.window
            if self.window.get_focus() is None:
                target.child_focus(Gtk.DirectionType.TAB_FORWARD)
            else:
                target.child_focus(DIRECTIONS[action])

    def _press(self) -> None:
        focus = self.window.get_focus()
        if focus is not None:
            focus.activate()
        else:
            self._focus_first()

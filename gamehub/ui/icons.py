from __future__ import annotations

from pathlib import Path

from gi.repository import Gdk, Gtk

TROPHY = "gamehub-trophy-symbolic"
FALLBACK = "emoji-flags-symbolic"


def setup() -> None:
    """Let the theme find our icons when running from the repo (installed copies are in hicolor)."""
    display = Gdk.Display.get_default()
    if display is None:
        return
    theme = Gtk.IconTheme.get_for_display(display)
    repo = Path(__file__).resolve().parents[2] / "data" / "icons"
    if repo.is_dir():
        theme.add_search_path(str(repo))


def trophy() -> str:
    display = Gdk.Display.get_default()
    if display is not None and Gtk.IconTheme.get_for_display(display).has_icon(TROPHY):
        return TROPHY
    return FALLBACK

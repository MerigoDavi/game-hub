from __future__ import annotations

import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk

from gamehub import __version__
from gamehub.config import load_config
from gamehub.core.bottles import Bottles
from gamehub.core.library import Library
from gamehub.ui import icons
from gamehub.ui.window import MainWindow


class GameHubApp(Adw.Application):
    def __init__(self, home: str | Path | None = None):
        super().__init__(application_id="io.github.gamehub")
        self.home = home
        self.window: MainWindow | None = None
        self.restart_requested = False  # set by the language menu

    def do_startup(self):
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        icons.setup()
        css = Gtk.CssProvider()
        css.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", self._about)
        self.add_action(about)
        prefs = Gio.SimpleAction.new("bottle-prefs", None)
        prefs.connect("activate", lambda *_: self.window and self.window.open_bottle_prefs())
        self.add_action(prefs)

    def do_activate(self):
        if self.window is None:
            problems: list[str] = []
            cfg = load_config(Path(self.home) if self.home else None, problems)
            lib = Library(cfg.library_file)
            msg = lib.load_or_recover()
            if msg:
                problems.append(msg)
            self.window = MainWindow(self, cfg, lib, Bottles(cfg))
            self.window.start_background()
            for text in problems:
                self.window.toast(text)
            if not cfg.bottle_yml.is_file():
                self.window.offer_setup()
        self.window.present()

    def _about(self, *_):
        Adw.AboutDialog(application_name="Game Hub", application_icon="input-gaming-symbolic",
                        version=__version__, developer_name="Game Hub").present(self.window)


def main(home: str | Path | None = None) -> int:
    app = GameHubApp(home)
    rc = app.run(sys.argv[:1])
    if app.restart_requested:
        _relaunch()
    return rc


def _relaunch() -> None:
    """Start over in this process (the D-Bus name goes away with the old image)."""
    import gamehub
    pkg_parent = str(Path(gamehub.__file__).resolve().parents[1])
    path = os.environ.get("PYTHONPATH", "")
    if pkg_parent not in path.split(os.pathsep):
        os.environ["PYTHONPATH"] = pkg_parent + (os.pathsep + path if path else "")
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, "-m", "gamehub"])

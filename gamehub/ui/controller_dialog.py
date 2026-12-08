from __future__ import annotations

import subprocess

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from gamehub.i18n import N_, _

# (event name, label) rows of the live button grid
GRID = [
    [("lefttrigger", "LT"), ("leftshoulder", "LB"), ("rightshoulder", "RB"), ("righttrigger", "RT")],
    [("dpad-up", "↑"), ("north", "Y"), ("select", "Select"), ("start", "Start"), ("mode", "Home")],
    [("dpad-left", "←"), ("dpad-right", "→"), ("west", "X"), ("east", "B")],
    [("dpad-down", "↓"), ("south", "A"), ("leftstick", "L3"), ("rightstick", "R3")],
    [("stick-left", N_("◀ Analógico")), ("stick-up", N_("▲ Analógico")), ("stick-down", N_("▼ Analógico")),
     ("stick-right", N_("▶ Analógico"))],
]


class ControllerDialog(Adw.Dialog):
    """Shows connected pads and lights up each button live; can also open Wine's own test."""

    def __init__(self, watcher, bottles, toast):
        super().__init__(title=_("Testar controle"), content_width=460)
        self._watcher, self._bottles, self._toast = watcher, bottles, toast
        self.owns_pad = True  # Couch ignores pad actions while this dialog is up
        self._lit: dict[str, Gtk.Widget] = {}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                      margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)
        if watcher is not None:
            self._pads = Gtk.Label(xalign=0, wrap=True)
            box.append(self._pads)
            for row in GRID:
                line = Gtk.Box(spacing=8, homogeneous=True)
                for name, label in row:
                    cell = Gtk.Label(label=_(label), css_classes=["pad-btn"])
                    self._lit[name] = cell
                    line.append(cell)
                box.append(line)
            box.append(Gtk.Label(label=_("Aperte os botões do controle: eles acendem aqui."),
                                 xalign=0, css_classes=["dim-label", "caption"]))
            self._show_pads(watcher.device_names())
            watcher.on_event = self._on_event
            watcher.on_devices = self._show_pads
            self._cbs = (self._on_event, self._show_pads)
            self.connect("closed", self._release)
        else:
            box.append(Gtk.Label(label=_("Instale a libmanette para testar aqui"), xalign=0,
                                 wrap=True))
        wine = Gtk.Button(label=_("Testar no Wine"), css_classes=["pill"], halign=Gtk.Align.CENTER)
        wine.connect("clicked", self._open_wine)
        box.append(wine)
        box.set_focusable(True)  # initial focus: never the Wine button
        self.set_focus(box)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def _show_pads(self, names: list[str]) -> None:
        self._pads.set_label("\n".join(names) if names else _("Nenhum controle conectado"))

    def _on_event(self, name: str, state: str) -> None:
        cell = self._lit.get(name)
        if cell is None:
            return
        if state == "down":
            cell.add_css_class("lit")
        else:
            cell.remove_css_class("lit")

    def _release(self, *_) -> None:
        w = self._watcher
        if w.on_event == self._cbs[0]:
            w.on_event = None
        if w.on_devices == self._cbs[1]:
            w.on_devices = None

    def _open_wine(self, *_args) -> None:
        try:
            subprocess.Popen(self._bottles.shell_argv("control joy.cpl"),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self._toast(_("Não consegui abrir o teste do Wine"))

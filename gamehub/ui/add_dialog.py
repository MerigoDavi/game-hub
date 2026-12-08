from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from gamehub.core.art import fetch_art
from gamehub.ui.hero import KenBurnsPicture, load_texture
from gamehub.i18n import _

CARD_W, CARD_H = 150, 225


class ArtFetch:
    """Fetches Steam art on a daemon thread; callbacks run on the main loop."""

    def __init__(self, name: str, dest: Path, sgdb_key: str | None = None):
        self._key = sgdb_key
        self.dest = Path(dest)
        self.result = None  # (appid, steam_name, Art) once done
        self._callbacks: list[Callable] = []
        threading.Thread(target=self._work, args=(name,), daemon=True).start()

    def _work(self, name: str) -> None:
        try:
            res = fetch_art(name, self.dest, sgdb_key=self._key)
        except Exception:
            from gamehub.core.library import Art
            res = (None, None, Art())
        GLib.idle_add(self._done, res)

    def _done(self, res) -> bool:
        self.result = res
        callbacks, self._callbacks = self._callbacks, []
        for cb in callbacks:
            cb(res)
        return False

    def on_done(self, cb: Callable) -> None:
        if self.result is not None:
            cb(self.result)
        else:
            self._callbacks.append(cb)


class AddDialog(Adw.Dialog):
    """Confirm a dropped/picked game. on_confirm(name, fetch) / on_cancel(fetch)."""

    def __init__(self, source, fetch: ArtFetch, on_confirm: Callable, on_cancel: Callable):
        super().__init__(title=_("Adicionar jogo"), content_width=420)
        self._fetch, self._on_confirm, self._on_cancel = fetch, on_confirm, on_cancel
        self._edited = False
        self._setting = False
        self._confirmed = False

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=28,
                      margin_bottom=24, margin_start=24, margin_end=24)

        self._cover = Gtk.Overlay(halign=Gtk.Align.CENTER)
        self._cover.add_css_class("card")
        self._cover.set_overflow(Gtk.Overflow.HIDDEN)
        self._cover.set_size_request(CARD_W, CARD_H)
        self._tile = Gtk.Label(label=source.suggested_name, wrap=True,
                               justify=Gtk.Justification.CENTER, margin_start=14,
                               margin_end=14, max_width_chars=12)
        self._tile.add_css_class("card-name")
        self._spinner = Gtk.Spinner(spinning=True, halign=Gtk.Align.CENTER,
                                    valign=Gtk.Align.END, margin_bottom=14)
        self._cover.set_child(self._tile)
        self._cover.add_overlay(self._spinner)
        box.append(self._cover)

        self._row = Adw.EntryRow(title=_("Nome"), text=source.suggested_name)
        self._row.connect("changed", self._on_changed)
        self._row.connect("entry-activated", lambda *_: self._install())
        group = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        group.add_css_class("boxed-list")
        group.append(self._row)
        box.append(group)

        caption = (_("Instalador detectado") if source.kind == "installer"
                   else _("Jogo pronto para jogar"))
        box.append(Gtk.Label(label=caption, css_classes=["caption", "dim-label"]))

        buttons = Gtk.Box(spacing=12, homogeneous=True)
        cancel = Gtk.Button(label=_("Cancelar"))
        cancel.connect("clicked", lambda *_: self.close())
        self._install_btn = Gtk.Button(label=_("Instalar"), css_classes=["suggested-action"])
        self._install_btn.connect("clicked", lambda *_: self._install())
        buttons.append(cancel)
        buttons.append(self._install_btn)
        box.append(buttons)

        self.set_child(box)
        self.set_default_widget(self._install_btn)
        self.connect("closed", self._closed)
        fetch.on_done(self._art_ready)

    def _on_changed(self, row) -> None:
        if not self._setting:
            self._edited = True
        text = row.get_text().strip()
        self._tile.set_label(text)
        self._install_btn.set_sensitive(bool(text))

    def _art_ready(self, res) -> None:
        if self._confirmed:
            return
        _appid, steam_name, art = res
        self._spinner.set_spinning(False)
        self._spinner.set_visible(False)
        tex = load_texture(art.cover)
        if tex is not None:
            self._cover.set_child(KenBurnsPicture(tex, animate=False))
        if steam_name and not self._edited:
            self._setting = True
            self._row.set_text(steam_name)
            self._setting = False

    def _install(self) -> None:
        name = self._row.get_text().strip()
        if not name:
            return
        self._confirmed = True
        self.close()
        self._on_confirm(name, self._fetch)

    def _closed(self, *_) -> None:
        if not self._confirmed:
            self._on_cancel(self._fetch)

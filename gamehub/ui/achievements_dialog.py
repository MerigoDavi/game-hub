from __future__ import annotations

from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from gamehub.core import fmt
from gamehub.core.achievements import Row, row_icon_url
from gamehub.core.steamschema import icon_path
from gamehub.i18n import N_, _, ngettext
from gamehub.ui import icons

EMPTY = N_("Este jogo não grava conquistas que o Game Hub consiga ler.")


class AchievementsDialog(Adw.Dialog):
    """Read-only list of a game's achievements, unlocked first. All text is plain."""

    def __init__(self, game_name: str, cache_dir):
        super().__init__(title=_("Conquistas"), content_width=520, content_height=640)
        self._cache_dir = cache_dir  # the achievements cache; icons live under it
        self.closed = False
        self.connect("closed", lambda *_: setattr(self, "closed", True))
        self._rows: list[Adw.ActionRow] = []

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=12,
                       margin_start=18, margin_end=18, margin_bottom=6)
        title = Gtk.Label(label=game_name, xalign=0, use_markup=False,
                          ellipsize=Pango.EllipsizeMode.END)
        title.add_css_class("title-3")
        self._count = Gtk.Label(xalign=0, use_markup=False)
        self._count.add_css_class("dim-label")
        self._bar = Gtk.ProgressBar()
        for w in (title, self._count, self._bar):
            head.append(w)
        self._head = head

        self._page = Adw.PreferencesPage()
        self._list = Adw.PreferencesGroup()
        self._page.add(self._list)
        self._page.set_vexpand(True)
        self._status = Adw.StatusPage(icon_name=icons.trophy(), title=_("Sem conquistas"),
                                      description=_(EMPTY), visible=False, vexpand=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for w in (head, self._page, self._status):
            box.append(w)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def set_rows(self, rows: list[Row], counts: tuple[int, int] | None = None) -> None:
        if self.closed:
            return
        for r in self._rows:
            self._list.remove(r)
        self._rows = []
        empty = not rows
        for w in (self._head, self._page):
            w.set_visible(not empty)
        self._status.set_visible(empty)
        if empty:
            return
        done, total = counts or (sum(r.unlocked for r in rows), len(rows))
        self._count.set_label(
            ngettext("{done} desbloqueada de {total}", "{done} desbloqueadas de {total}",
                     done).format(done=done, total=total) if total
            else ngettext("{done} desbloqueada", "{done} desbloqueadas", done).format(done=done))
        self._bar.set_fraction(done / total if total else 0.0)
        now = datetime.now()
        for r in rows:
            extra = []
            if r.unlocked and r.unlocked_at:
                extra.append(_("Desbloqueada {when}").format(
                    when=fmt.when(r.unlocked_at.isoformat(), now)))
            if r.percent is not None:
                extra.append(_("{percent}% dos jogadores").format(
                    percent=f"{r.percent:.1f}".replace(".", _(","))))
            subtitle = "\n".join(x for x in (r.description, " · ".join(extra)) if x)
            row = Adw.ActionRow(title=r.name, subtitle=subtitle, title_lines=0,
                                subtitle_lines=0, use_markup=False)
            path = icon_path(row_icon_url(r), self._cache_dir)
            img = Gtk.Image(pixel_size=48)
            if path is not None:
                img.set_from_file(str(path))
            else:
                img.set_from_icon_name(icons.trophy())
            if not r.unlocked and r.lock_known:
                img.set_opacity(0.45)
                row.set_opacity(0.75)
            row.add_prefix(img)
            self._list.add(row)
            self._rows.append(row)

from __future__ import annotations

from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from gamehub.core import fmt
from gamehub.core.achievements import Row
from gamehub.core.steamschema import icon_path

EMPTY = "Este jogo não grava conquistas que o Game Hub consiga ler."


class AchievementsDialog(Adw.Dialog):
    """Read-only list of a game's achievements, unlocked first."""

    def __init__(self, game_name: str, icon_dir):
        super().__init__(title="Conquistas", content_width=520, content_height=640)
        self._icon_dir = icon_dir
        self._rows: list[Adw.ActionRow] = []
        self._page = Adw.PreferencesPage()
        self._head = Adw.PreferencesGroup(title=game_name)
        self._bar = Gtk.ProgressBar(margin_top=6)
        self._head.add(self._bar)
        self._page.add(self._head)
        self._list = Adw.PreferencesGroup()
        self._page.add(self._list)
        self._status = Adw.StatusPage(icon_name="starred-symbolic", title="Sem conquistas",
                                      description=EMPTY, visible=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self._page)
        box.append(self._status)
        self._page.set_vexpand(True)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def set_rows(self, rows: list[Row], counts: tuple[int, int] | None = None) -> None:
        for r in self._rows:
            self._list.remove(r)
        self._rows = []
        empty = not rows
        self._page.set_visible(not empty)
        self._status.set_visible(empty)
        if empty:
            return
        done, total = counts or (sum(r.unlocked for r in rows), len(rows))
        self._head.set_description(f"{done} de {total}" if total else f"{done} desbloqueadas")
        self._bar.set_fraction(done / total if total else 0.0)
        now = datetime.now()
        for r in rows:
            subtitle = r.description
            extra = []
            if r.unlocked and r.unlocked_at:
                extra.append("Desbloqueada " + fmt.when(r.unlocked_at.isoformat(), now))
            if r.percent is not None:
                extra.append(f"{r.percent:.1f}% dos jogadores".replace(".", ","))
            row = Adw.ActionRow(title=r.name, title_lines=0, subtitle_lines=0,
                                subtitle="\n".join(x for x in (subtitle, " · ".join(extra)) if x))
            path = icon_path(r.icon if r.unlocked or not r.icon_gray else r.icon_gray,
                             self._icon_dir)
            img = Gtk.Image(pixel_size=48)
            if path is not None:
                img.set_from_file(str(path))
            else:
                img.set_from_icon_name("starred-symbolic")
            if not r.unlocked:
                img.set_opacity(0.45)
                row.set_opacity(0.75)
            row.add_prefix(img)
            self._list.add(row)
            self._rows.append(row)

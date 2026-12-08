from __future__ import annotations

import threading
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango

from gamehub.core import fmt
from gamehub.core.achievements import Row, icon_file, rarity, row_icon_url
from gamehub.i18n import N_, _, ngettext
from gamehub.ui import icons

EMPTY = N_("Este jogo não grava conquistas que o Game Hub consiga ler.")
FILTERS = (("all", N_("Todas")), ("done", N_("Desbloqueadas")), ("todo", N_("Bloqueadas")))
ICON = 56
TILE = 72


def _percent(value: float) -> str:
    return _("{percent}% dos jogadores").format(percent=f"{value:.1f}".replace(".", _(",")))


class AchievementsDialog(Adw.Dialog):
    """Read-only view of a game's achievements, unlocked first: a list or a grid of
    pictures, filtered by state, with rarity badges. All text is plain (no markup)."""

    def __init__(self, game_name: str, cache_dir):
        super().__init__(title=_("Conquistas"), content_width=560, content_height=680)
        self._cache_dir = cache_dir  # the achievements cache; icons live under it
        self.closed = False
        self.connect("closed", lambda *_: setattr(self, "closed", True))
        self._data: list[Row] = []
        self._filter = "all"
        self._grid = False
        self._reveal = False
        self._images: list[tuple[Gtk.Image, str]] = []
        self._load_gen = 0

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=12,
                       margin_start=18, margin_end=18, margin_bottom=6)
        title = Gtk.Label(label=game_name, xalign=0, use_markup=False,
                          ellipsize=Pango.EllipsizeMode.END)
        title.add_css_class("title-3")
        self._count = Gtk.Label(xalign=0, use_markup=False)
        self._count.add_css_class("dim-label")
        self._bar = Gtk.ProgressBar()
        self._bar.add_css_class("ach-dialog-bar")
        for w in (title, self._count, self._bar):
            head.append(w)

        tools = Gtk.Box(spacing=8, margin_top=6)
        seg = Gtk.Box()
        seg.add_css_class("linked")
        first = None
        self._filter_buttons = {}
        for key, label in FILTERS:
            b = Gtk.ToggleButton(label=_(label), group=first)
            first = first or b
            b.connect("toggled", self._on_filter, key)
            seg.append(b)
            self._filter_buttons[key] = b
        first.set_active(True)
        tools.append(seg)
        tools.append(Gtk.Box(hexpand=True))
        self._secret_btn = Gtk.ToggleButton(icon_name="view-reveal-symbolic",
                                            tooltip_text=_("Mostrar descrições secretas"))
        self._secret_btn.connect("toggled", self._on_reveal)
        tools.append(self._secret_btn)
        self._view_btn = Gtk.ToggleButton(icon_name="view-grid-symbolic",
                                          tooltip_text=_("Ver em grade"))
        self._view_btn.connect("toggled", self._on_view)
        tools.append(self._view_btn)
        head.append(tools)
        self._head = head

        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START,
                                 margin_start=12, margin_end=12, margin_bottom=12)
        self._list.add_css_class("boxed-list")
        self._flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                 min_children_per_line=4, max_children_per_line=8,
                                 row_spacing=12, column_spacing=12, valign=Gtk.Align.START,
                                 margin_start=18, margin_end=18, margin_bottom=18,
                                 visible=False)
        self._none = Gtk.Label(label=_("Nada aqui com esse filtro."), visible=False,
                               margin_top=24)
        self._none.add_css_class("dim-label")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for w in (self._list, self._flow, self._none):
            body.append(w)
        self._scroll = Gtk.ScrolledWindow(child=body, vexpand=True,
                                          hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._status = Adw.StatusPage(icon_name=icons.trophy(), title=_("Sem conquistas"),
                                      description=_(EMPTY), visible=False, vexpand=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for w in (head, self._scroll, self._status):
            box.append(w)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    # ---- data ---------------------------------------------------------
    def set_rows(self, rows: list[Row], counts: tuple[int, int] | None = None) -> None:
        if self.closed:
            return
        if rows == self._data and counts == getattr(self, "_counts", None):
            return  # the fresh fetch changed nothing: keep the widgets (and the scroll)
        self._data, self._counts = list(rows), counts
        empty = not rows
        for w in (self._head, self._scroll):
            w.set_visible(not empty)
        self._status.set_visible(empty)
        if empty:
            return
        done, total = counts or (sum(r.unlocked for r in rows), len(rows))
        self._count.set_label(
            ngettext("{done} desbloqueada de {total}", "{done} desbloqueadas de {total}",
                     done).format(done=done, total=total) if total
            else ngettext("{done} desbloqueada", "{done} desbloqueadas", done).format(done=done))
        self._bar.set_fraction(min(1.0, done / total) if total else 0.0)
        self._secret_btn.set_visible(any(r.hidden_text for r in rows))
        self._render()

    def _shown(self) -> list[Row]:
        if self._filter == "done":
            return [r for r in self._data if r.unlocked]
        if self._filter == "todo":
            return [r for r in self._data if not r.unlocked]
        return self._data

    # ---- controls -----------------------------------------------------
    def _on_filter(self, button: Gtk.ToggleButton, key: str) -> None:
        if button.get_active() and key != self._filter:
            self._filter = key
            self._render()

    def _on_view(self, button: Gtk.ToggleButton) -> None:
        self._grid = button.get_active()
        button.set_icon_name("view-list-symbolic" if self._grid else "view-grid-symbolic")
        button.set_tooltip_text(_("Ver em lista") if self._grid else _("Ver em grade"))
        self._render()

    def _on_reveal(self, button: Gtk.ToggleButton) -> None:
        self._reveal = button.get_active()
        self._render()

    # ---- drawing ------------------------------------------------------
    def _description(self, r: Row) -> str:
        return r.hidden_text if (self._reveal and r.hidden_text) else r.description

    def _details(self, r: Row, now: datetime) -> list[str]:
        out = []
        if r.unlocked and r.unlocked_at:
            out.append(_("Desbloqueada {when}").format(
                when=fmt.when(r.unlocked_at.isoformat(), now)))
        if r.percent is not None:
            out.append(_percent(r.percent))
        return out

    def _image(self, r: Row, size: int) -> Gtk.Image:
        img = Gtk.Image(icon_name=icons.trophy(), pixel_size=size)
        img.add_css_class("ach-image")
        img.set_overflow(Gtk.Overflow.HIDDEN)
        path = icon_file(row_icon_url(r), self._cache_dir)
        if path is not None:
            self._images.append((img, str(path)))
        if not r.unlocked and r.lock_known:
            img.set_opacity(0.45)
        return img

    def _badge(self, r: Row) -> Gtk.Widget | None:
        got = rarity(r.percent)
        if got is None:
            return None
        css, label = got
        badge = Gtk.Label(label=_(label), valign=Gtk.Align.CENTER)
        badge.add_css_class("rarity")
        badge.add_css_class(f"rarity-{css}")
        return badge

    def _render(self) -> None:
        for container in (self._list, self._flow):
            child = container.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                container.remove(child)
                child = nxt
        self._images = []
        rows = self._shown()
        now = datetime.now()
        self._none.set_visible(not rows)
        self._list.set_visible(bool(rows) and not self._grid)
        self._flow.set_visible(bool(rows) and self._grid)
        for r in rows:
            if self._grid:
                self._flow.append(self._tile(r, now))
            else:
                self._list.append(self._row(r, now))
        self._load_images()

    def _row(self, r: Row, now: datetime) -> Gtk.Widget:
        subtitle = "\n".join(x for x in (self._description(r), " · ".join(self._details(r, now)))
                             if x)
        row = Adw.ActionRow(title=r.name, subtitle=subtitle, title_lines=0,
                            subtitle_lines=0, use_markup=False)
        row.add_prefix(self._image(r, ICON))
        badge = self._badge(r)
        if badge is not None:
            row.add_suffix(badge)
        if not r.unlocked and r.lock_known:
            row.add_css_class("ach-locked")
        return row

    def _tile(self, r: Row, now: datetime) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
        box.add_css_class("ach-tile")
        overlay = Gtk.Overlay(halign=Gtk.Align.CENTER)
        overlay.set_child(self._image(r, TILE))
        if r.unlocked:
            check = Gtk.Image(icon_name="object-select-symbolic", pixel_size=14,
                              halign=Gtk.Align.END, valign=Gtk.Align.END)
            check.add_css_class("ach-check")
            overlay.add_overlay(check)
        box.append(overlay)
        name = Gtk.Label(label=r.name, use_markup=False, wrap=True, lines=2,
                         ellipsize=Pango.EllipsizeMode.END, max_width_chars=10,
                         justify=Gtk.Justification.CENTER)
        name.add_css_class("caption")
        box.append(name)
        tip = "\n".join(x for x in (r.name, self._description(r),
                                    " · ".join(self._details(r, now))) if x)
        box.set_tooltip_text(tip)
        if not r.unlocked and r.lock_known:
            box.add_css_class("ach-locked")
        return box

    def _load_images(self) -> None:
        """Decode the pictures off the UI thread, then hand them to their widgets."""
        self._load_gen += 1
        gen, todo = self._load_gen, list(self._images)
        if not todo:
            return

        def work() -> None:
            done = []
            for img, path in todo:
                try:
                    done.append((img, Gdk.Texture.new_from_filename(path)))
                except Exception:
                    continue
                if len(done) >= 12:  # show them in batches while the rest decode
                    GLib.idle_add(apply, done)
                    done = []
            if done:
                GLib.idle_add(apply, done)

        def apply(batch) -> bool:
            if gen == self._load_gen and not self.closed:
                for img, tex in batch:
                    img.set_from_paintable(tex)
            return False
        threading.Thread(target=work, daemon=True).start()

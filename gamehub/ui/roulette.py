"""The random pick as a spinning reel of covers, filtered by tags (only / never / any)."""
from __future__ import annotations

import random

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Adw, Gdk, Graphene, Gsk, Gtk, Pango

from gamehub.core import filtering
from gamehub.i18n import N_, _, ngettext
from gamehub.ui.hero import load_texture

TILE_W, TILE_H, GAP = 150, 225, 14
SPIN_MS = 5200
REEL_LEN = 56     # tiles in one spin
WIN_AT = 46       # where the winner sits in the reel
TAG_LABELS = {
    "favorito": N_("Favoritos"),
    "jogando": N_("Jogando"),
    "quero-jogar": N_("Quero jogar"),
    "terminados": N_("Terminados"),
    "sem-categoria": N_("Sem categoria"),
    "nunca-jogado": N_("Nunca jogados"),
}
STATES = ("any", "only", "never")


def _rgba(spec: str) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(spec)
    return c


def _stop(offset: float, color: Gdk.RGBA) -> Gsk.ColorStop:
    stop = Gsk.ColorStop()
    stop.offset, stop.color = offset, color
    return stop


GOLD = _rgba("#e8c36a")
TILE_BG = _rgba("#2a2a2a")
TEXT = _rgba("rgba(242,240,232,0.85)")
SHADE = _rgba("#1e1e1e")
CLEAR = _rgba("rgba(30,30,30,0)")


class Reel(Gtk.Widget):
    """A horizontal strip of covers drawn at an offset; the tile under the center
    marker is the pick."""

    def __init__(self):
        super().__init__(hexpand=True)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self._items: list[tuple[Gdk.Texture | None, str]] = []
        self.offset = 0.0
        self.winner: int | None = None

    def set_items(self, items) -> None:
        self._items = list(items)
        self.queue_draw()

    def set_offset(self, value: float) -> None:
        self.offset = value
        self.queue_draw()

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 320, 3 * (TILE_W + GAP) * 2, -1, -1
        h = TILE_H + 40
        return h, h, -1, -1

    def _tile(self, snapshot, x: float, y: float, item, highlight: bool) -> None:
        tex, name = item
        rect = Graphene.Rect().init(x, y, TILE_W, TILE_H)
        rounded = Gsk.RoundedRect()
        rounded.init_from_rect(rect, 10)
        snapshot.push_rounded_clip(rounded)
        snapshot.append_color(TILE_BG, rect)
        if tex is not None:
            tw, th = tex.get_width(), tex.get_height()
            if tw and th:
                fit = max(TILE_W / tw, TILE_H / th)
                dw, dh = tw * fit, th * fit
                snapshot.append_texture(tex, Graphene.Rect().init(
                    x + (TILE_W - dw) / 2, y + (TILE_H - dh) / 2, dw, dh))
        else:
            layout = self.create_pango_layout(name)
            layout.set_width((TILE_W - 24) * Pango.SCALE)
            layout.set_alignment(Pango.Alignment.CENTER)
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
            _w, lh = layout.get_pixel_size()
            snapshot.save()
            point = Graphene.Point()
            point.init(x + 12, y + (TILE_H - lh) / 2)
            snapshot.translate(point)
            snapshot.append_layout(layout, TEXT)
            snapshot.restore()
        snapshot.pop()
        if highlight:
            snapshot.append_border(rounded, [3, 3, 3, 3], [GOLD] * 4)

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        if not (w and h):
            return
        y = (h - TILE_H) / 2
        step = TILE_W + GAP
        center = w / 2
        first = max(0, int((self.offset - center) // step) - 1)
        last = min(len(self._items), int((self.offset + center) // step) + 2)
        for i in range(first, last):
            x = i * step - self.offset + center - TILE_W / 2
            self._tile(snapshot, x, y, self._items[i], i == self.winner)
        fade = min(140.0, w / 4)
        for x0, x1, a, b in ((0, fade, SHADE, CLEAR), (w - fade, w, CLEAR, SHADE)):
            snapshot.append_linear_gradient(
                Graphene.Rect().init(x0, 0, x1 - x0, h),
                Graphene.Point().init(x0, 0), Graphene.Point().init(x1, 0),
                [_stop(0.0, a), _stop(1.0, b)])
        snapshot.append_color(GOLD, Graphene.Rect().init(center - 1.5, 0, 3, y - 4))
        snapshot.append_color(GOLD, Graphene.Rect().init(center - 1.5, y + TILE_H + 4, 3,
                                                         h - y - TILE_H - 4))


class RouletteDialog(Adw.Dialog):
    """Pick a game at random with a spin. `filters` (tag -> state) is kept by the caller
    between openings; `on_play` / `on_show` receive the winner's id."""

    def __init__(self, games, filters: dict[str, str], on_play, on_show):
        super().__init__(title=_("Roleta"), content_width=760)
        self._games = games
        self._filters = filters
        self._on_play, self._on_show = on_play, on_show
        self._pick = None
        self._anim: Adw.TimedAnimation | None = None

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_top=8,
                      margin_bottom=20, margin_start=20, margin_end=20)
        self.reel = Reel()
        self.reel.add_css_class("roulette-reel")
        box.append(self.reel)

        self._result = Gtk.Label(label="", wrap=True, justify=Gtk.Justification.CENTER,
                                 use_markup=False)
        self._result.add_css_class("title-2")
        box.append(self._result)

        actions = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        self._spin_btn = Gtk.Button(label=_("Girar"))
        self._spin_btn.add_css_class("suggested-action")
        self._spin_btn.add_css_class("pill")
        self._spin_btn.connect("clicked", lambda *_: self.spin())
        self._play_btn = Gtk.Button(label=_("Jogar"), visible=False)
        self._play_btn.add_css_class("pill")
        self._play_btn.connect("clicked", lambda *_: self._finish(self._on_play))
        self._show_btn = Gtk.Button(label=_("Ver na biblioteca"), visible=False)
        self._show_btn.add_css_class("pill")
        self._show_btn.connect("clicked", lambda *_: self._finish(self._on_show))
        for b in (self._play_btn, self._show_btn, self._spin_btn):
            actions.append(b)
        box.append(actions)

        heading = Gtk.Label(label=_("Sortear entre"), xalign=0)
        heading.add_css_class("heading")
        box.append(heading)
        hint = Gtk.Label(label=_("Clique numa marcação: só esses → menos esses → tanto faz."),
                         xalign=0, wrap=True)
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")
        box.append(hint)
        chips = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8,
                            row_spacing=8, max_children_per_line=6)
        self._chips: dict[str, Gtk.Button] = {}
        for tag in filtering.ROULETTE_TAGS:
            b = Gtk.Button()
            b.add_css_class("chip")
            b.connect("clicked", self._cycle, tag)
            self._chips[tag] = b
            chips.append(b)
            self._paint_chip(tag)
        box.append(chips)
        self._count = Gtk.Label(xalign=0)
        self._count.add_css_class("dim-label")
        box.append(self._count)

        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self.connect("closed", lambda *_: self._anim and self._anim.skip())
        self._refresh_pool()

    # ---- filters ------------------------------------------------------
    def _paint_chip(self, tag: str) -> None:
        b, state = self._chips[tag], self._filters.get(tag, "any")
        mark = {"only": "✓ ", "never": "✕ "}.get(state, "")
        b.set_label(mark + _(TAG_LABELS[tag]))
        for s in STATES:
            b.remove_css_class(f"chip-{s}")
        b.add_css_class(f"chip-{state}")

    def _cycle(self, _button, tag: str) -> None:
        state = self._filters.get(tag, "any")
        self._filters[tag] = STATES[(STATES.index(state) + 1) % len(STATES)]
        self._paint_chip(tag)
        self._refresh_pool()

    def _pool(self):
        inc = {t for t, s in self._filters.items() if s == "only"}
        exc = {t for t, s in self._filters.items() if s == "never"}
        return filtering.roulette_pool(self._games, inc, exc)

    def _refresh_pool(self) -> None:
        pool = self._pool()
        n = len(pool)
        self._count.set_label(ngettext("{n} jogo na roleta", "{n} jogos na roleta", n)
                              .format(n=n) if n else _("Nenhum jogo com essas marcações."))
        self._spin_btn.set_sensitive(n > 0)
        if self._anim is None or self._anim.get_state() != Adw.AnimationState.PLAYING:
            self.reel.winner = None
            items = [self._item(g) for g in pool] * max(1, 8 // max(1, n))
            self.reel.set_items(items)
            self.reel.set_offset(min(2, len(items) - 1) * (TILE_W + GAP) if items else 0)

    @staticmethod
    def _item(game):
        return load_texture(game.art.cover), game.name

    # ---- spin ---------------------------------------------------------
    def spin(self) -> None:
        pool = self._pool()
        if not pool:
            return
        winner = random.choice(pool)
        reel, prev = [], None
        for _i in range(REEL_LEN):
            choices = [g for g in pool if g is not prev] or pool
            prev = random.choice(choices)
            reel.append(prev)
        reel[WIN_AT] = winner
        if WIN_AT > 0 and len(pool) > 1 and reel[WIN_AT - 1] is winner:
            reel[WIN_AT - 1] = random.choice([g for g in pool if g is not winner])
        if len(pool) > 1 and reel[WIN_AT + 1] is winner:
            reel[WIN_AT + 1] = random.choice([g for g in pool if g is not winner])
        self._pick = winner
        self.reel.winner = None
        self.reel.set_items([self._item(g) for g in reel])
        step = TILE_W + GAP
        jitter = random.uniform(-0.38, 0.38) * TILE_W  # not always dead center
        self._set_busy(True)
        self._anim = Adw.TimedAnimation(
            widget=self.reel, value_from=step, value_to=WIN_AT * step + jitter,
            duration=SPIN_MS, easing=Adw.Easing.EASE_OUT_QUART,
            target=Adw.CallbackAnimationTarget.new(self.reel.set_offset))
        self._anim.connect("done", self._landed)
        self._anim.play()

    def _landed(self, *_a) -> None:
        self.reel.winner = WIN_AT
        self.reel.queue_draw()
        self._result.set_label(self._pick.name if self._pick else "")
        self._set_busy(False)
        self._play_btn.set_visible(True)
        self._show_btn.set_visible(True)
        self._spin_btn.set_label(_("Girar de novo"))
        self._spin_btn.remove_css_class("suggested-action")
        self._play_btn.add_css_class("suggested-action")
        self._play_btn.grab_focus()

    def _set_busy(self, busy: bool) -> None:
        self._spin_btn.set_sensitive(not busy)
        for b in self._chips.values():
            b.set_sensitive(not busy)
        if busy:
            self._result.set_label("")
            self._play_btn.set_visible(False)
            self._show_btn.set_visible(False)
            self._play_btn.remove_css_class("suggested-action")

    def _finish(self, callback) -> None:
        if self._pick is not None:
            gid = self._pick.id
            self.close()
            callback(gid)

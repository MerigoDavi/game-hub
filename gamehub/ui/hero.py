from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, GObject, Gdk, Graphene, Gtk
from gamehub.i18n import _
from gamehub.ui import icons

KEN_BURNS_SECONDS = 20_000
KEN_BURNS_MAX = 1.08


def load_texture(path: str | None) -> Gdk.Texture | None:
    if not path:
        return None
    try:
        return Gdk.Texture.new_from_filename(path)
    except Exception:
        return None


class KenBurnsPicture(Gtk.Widget):
    """Draws a texture cover-fitted and slowly scaled around its center."""

    def __init__(self, texture: Gdk.Texture, animate: bool = True, contain: bool = False):
        super().__init__(hexpand=animate, vexpand=animate)
        self._contain = contain
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self._texture = texture
        self._scale = 1.0
        self._anim = Adw.TimedAnimation(
            widget=self, value_from=1.0, value_to=KEN_BURNS_MAX, duration=KEN_BURNS_SECONDS,
            easing=Adw.Easing.EASE_IN_OUT_SINE, repeat_count=0, alternate=True,
            target=Adw.CallbackAnimationTarget.new(self._set_scale),
        )
        if animate:
            self.connect("map", lambda *_: self._anim.play())
            self.connect("unmap", lambda *_: self._anim.pause())

    def _set_scale(self, value: float) -> None:
        self._scale = value
        self.queue_draw()

    def do_measure(self, orientation, for_size):
        return 0, 0, -1, -1

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        tw, th = self._texture.get_width(), self._texture.get_height()
        if not (w and h and tw and th):
            return
        fit = (min if self._contain else max)(w / tw, h / th) * self._scale
        dw, dh = tw * fit, th * fit
        snapshot.push_clip(Graphene.Rect().init(0, 0, w, h))
        snapshot.append_texture(self._texture, Graphene.Rect().init((w - dw) / 2, (h - dh) / 2, dw, dh))
        snapshot.pop()

    def do_dispose(self):
        self._anim.pause()
        Gtk.Widget.do_dispose(self)


class Hero(Gtk.Overlay):
    __gsignals__ = {"play-requested": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
                    "force-requested": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
                    "achievements-requested": (GObject.SignalFlags.RUN_FIRST, None, (str,))}

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True)
        self.add_css_class("hero-bg")
        self.set_size_request(-1, 280)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self._stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=300,
            hexpand=True, vexpand=True,
        )
        self.set_child(self._stack)
        self._counter = 0
        self._game = None
        self._button: Gtk.Button | None = None
        self._running = False
        self._blocked: str | None = None
        self._ach_button: Gtk.Button | None = None
        self._ach_label: Gtk.Label | None = None

    def show_game(self, game, last_played: bool, running: bool = False,
                  info: str = "", achievements: tuple[int, int] | None = None) -> None:
        self._running = running
        self._game = game
        self._counter += 1
        page = self._build_page(game, last_played, info)
        self.set_achievements(achievements, achievements is not None)
        name = f"p{self._counter}"
        old = self._stack.get_visible_child()
        self._stack.add_named(page, name)
        self._stack.set_visible_child_name(name)
        if old is not None:
            # drop the previous page once the crossfade is over
            from gi.repository import GLib
            GLib.timeout_add(450, lambda: (self._stack.remove(old), False)[1])
        self._apply_running()

    def set_running(self, running: bool) -> None:
        self._running = running
        self._apply_running()

    def set_achievements(self, got: tuple[int, int] | None, available: bool = True) -> None:
        """(unlocked, total) for the shown game. The button shows when the game has a
        Steam app id (opening the list can fetch it) or when progress is known."""
        if self._ach_button is None:
            return
        self._ach_button.set_visible(available or got is not None)
        self._ach_label.set_visible(got is not None)
        if got is not None:
            unlocked, total = got
            self._ach_label.set_label(f"{unlocked}/{total}" if total else str(unlocked))

    def set_blocked(self, blocked: str | None) -> None:
        """While an install/uninstall runs, Play is visibly disabled with this label."""
        self._blocked = blocked
        self._apply_running()

    def _apply_running(self) -> None:
        if self._button is not None and self._blocked:
            self._button.set_sensitive(False)
            self._button.set_label(self._blocked)
            return
        if self._button is not None:
            self._button.set_sensitive(True)
            # while running the button offers "Forçar abrir" (a hung game shows nothing)
            self._button.set_label(_("Jogando… · Forçar abrir") if self._running else _("Jogar"))
            if self._running:
                self._button.add_css_class("running")
            else:
                self._button.remove_css_class("running")

    def _build_page(self, game, last_played: bool, info: str = "") -> Gtk.Widget:
        page = Gtk.Overlay(hexpand=True, vexpand=True)
        tex = load_texture(game.art.hero)
        if tex is not None:
            page.set_child(KenBurnsPicture(tex))
            shade = Gtk.Box(hexpand=True, vexpand=True)
            shade.add_css_class("hero-shade")
            page.add_overlay(shade)
        else:
            page.set_child(Gtk.Box(hexpand=True, vexpand=True))

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      halign=Gtk.Align.START, valign=Gtk.Align.END,
                      margin_start=32, margin_bottom=28, margin_end=32)
        logo = load_texture(game.art.logo)
        if logo is not None:
            pic = KenBurnsPicture(logo, animate=False, contain=True)
            pic.set_size_request(320, 120)
            pic.set_halign(Gtk.Align.START)
            col.append(pic)
        else:
            title = Gtk.Label(label=game.name, xalign=0, wrap=True, max_width_chars=22)
            title.add_css_class("hero-title")
            col.append(title)
        if last_played:
            eyebrow = Gtk.Label(label=_("Continuar jogando"), xalign=0)
            eyebrow.add_css_class("hero-eyebrow")
            col.append(eyebrow)
        if info:
            col.append(Gtk.Label(label=info, xalign=0, css_classes=["hero-info"]))
        btn = Gtk.Button(label=_("Jogar"), halign=Gtk.Align.START)
        btn.add_css_class("play")
        btn.connect("clicked", lambda *_: self.emit(
            "force-requested" if self._running else "play-requested", game.id))
        ach_label = Gtk.Label()
        ach_box = Gtk.Box(spacing=8)
        ach_box.append(Gtk.Image(icon_name=icons.trophy()))
        ach_box.append(Gtk.Label(label=_("Conquistas")))
        ach_box.append(ach_label)
        ach_label.add_css_class("ach-count")
        ach = Gtk.Button(child=ach_box, visible=False, valign=Gtk.Align.CENTER)
        ach.add_css_class("hero-secondary")
        ach.connect("clicked", lambda *_: self.emit("achievements-requested", game.id))
        actions = Gtk.Box(spacing=12, halign=Gtk.Align.START)
        actions.append(btn)
        actions.append(ach)
        col.append(actions)
        self._button = btn
        self._ach_button, self._ach_label = ach, ach_label
        page.add_overlay(col)
        return page

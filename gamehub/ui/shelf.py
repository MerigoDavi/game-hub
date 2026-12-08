from __future__ import annotations

import os

from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gio, GLib, GObject, Gtk, Pango

from gamehub.core import fmt
from gamehub.core.monitor import is_unity
from gamehub.ui import icons
from gamehub.ui.hero import KenBurnsPicture, load_texture
from gamehub.i18n import _

CARD_W, CARD_H = 150, 225
LAYOUTS = ("shelf", "grid", "compact", "list")
_SCALE = {"grid": 1.75, "compact": 0.75}
ADD_KEY = "\0add"  # _focus_gid value while "+ Adicionar" holds focus
SIG = (GObject.SignalFlags.RUN_FIRST, None, (str,))


class AspectBin(Gtk.Box):
    """Holds one child at a fixed aspect ratio, as wide as it is given: grid tiles fill
    their column exactly, so covers sit edge to edge with no gaps. (A Box, so GTK owns
    the child's lifetime.)"""

    def __init__(self, child: Gtk.Widget, min_width: int, ratio: float = 1.5):
        super().__init__(hexpand=True)
        self._child, self._min, self._ratio = child, min_width, ratio
        self.append(child)
        self.set_layout_manager(None)  # our measure/allocate below, not the box layout

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return self._min, self._min, -1, -1
        h = int((for_size if for_size > 0 else self._min) * self._ratio)
        return h, h, -1, -1

    def do_size_allocate(self, width, height, baseline):
        self._child.allocate(width, height, baseline, None)


def art_mtime(path) -> int:
    """A replaced cover keeps its path: its mtime tells the card to redraw."""
    try:
        return os.stat(path).st_mtime_ns if path else 0
    except OSError:
        return 0


class Shelf(Gtk.ScrolledWindow):
    __gsignals__ = {
        "select": SIG,
        "play-requested": SIG,
        "change-cover": SIG,
        "refetch-cover": SIG,
        "uninstall": SIG,
        "remove": SIG,
        "add-requested": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "set-monitor": (GObject.SignalFlags.RUN_FIRST, None, (str, int)),
        "force-play": SIG,
        "properties": SIG,
        "diagnose": SIG,
        "achievements": SIG,
        "toggle-favorite": SIG,
        "set-category": (GObject.SignalFlags.RUN_FIRST, None, (str, str)),
        "cancel-queued": SIG,
        "cancel-install": SIG,
        "saves-export": SIG,
        "saves-import-file": SIG,
        "saves-import-folder": SIG,
        "saves-restore": SIG,
    }

    def __init__(self):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                         vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        self.layout = "shelf"  # set by the window; couch mode always uses the shelf
        self._box: Gtk.Widget = Gtk.Box()
        self._slots: dict[str, Gtk.Widget] = {}  # what to hide per game (its row/child)
        self._cards: dict[str, Gtk.Widget] = {}
        self._selected: str | None = None
        self._progress: dict[str, str] = {}
        self._progress_labels: dict[str, Gtk.Label] = {}
        self.monitors: list[tuple[int, str]] = []  # (unity number, label), set by the window
        self.play_blocked = False  # set by the window while an install runs
        self.couch = False  # couch mode: bigger cards, no menu buttons in the focus path
        self._plays: dict[str, Gtk.Widget] = {}
        self._add_btn: Gtk.Widget | None = None
        self._focus_gid: str | None = None  # last card that had keyboard/pad focus
        self._ach: dict[str, tuple[int, int]] = {}
        self._ach_boxes: dict[str, Gtk.Widget] = {}

    def _size(self) -> tuple[int, int]:
        k = 1.4 if self.couch else _SCALE.get(self.layout, 1.0)
        return int(CARD_W * k), int(CARD_H * k)

    def set_progress(self, game_id: str, text: str) -> None:
        self._progress[game_id] = text
        label = self._progress_labels.get(game_id)
        if label is not None:
            label.set_label(text)

    def fade_out(self, game_id: str, on_done) -> None:
        card = self._cards.get(game_id)
        if card is None:
            on_done()
            return
        card.set_sensitive(False)
        anim = Adw.TimedAnimation(
            widget=card, value_from=1.0, value_to=0.0, duration=250,
            target=Adw.CallbackAnimationTarget.new(card.set_opacity))
        self._anim = anim  # keep alive until it finishes
        fired = []

        def finish(*_):
            if not fired:  # frame clock may be stalled; the timeout is a fallback
                fired.append(1)
                on_done()
            return False
        anim.connect("done", finish)
        GLib.timeout_add(500, finish)
        anim.play()

    def _key(self, games) -> tuple:
        """Everything a card is drawn from: same key, same widgets."""
        return (tuple((repr(g), art_mtime(g.art.cover)) for g in games), self.couch,
                self.layout, self.play_blocked,
                tuple(self.monitors), datetime.now().date())

    def set_games(self, games, selected: str | None, visible: set[str] | None = None) -> None:
        """Cards for `games`; only those in `visible` are shown. A search or view change
        just hides cards, so typing never rebuilds widgets or reloads covers."""
        key = self._key(games)
        if key != getattr(self, "_built_key", None):
            self._rebuild(games, selected)
            self._built_key = key
        else:
            self.select(selected, emit=False)
        for gid, slot in self._slots.items():
            slot.set_visible(visible is None or gid in visible)

    def _container(self) -> Gtk.Widget:
        """The widget the cards live in, and how this window scrolls, per layout."""
        lay = self.layout
        if lay == "list":
            box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE,
                              activate_on_single_click=False, valign=Gtk.Align.START)
            box.add_css_class("game-list")
            box.connect("row-selected", self._on_row_selected)
            box.connect("row-activated", self._on_row_activated)
        elif lay in ("grid", "compact"):
            box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                              min_children_per_line=2, max_children_per_line=40,
                              column_spacing=0, row_spacing=0, valign=Gtk.Align.START)
            box.add_css_class("shelf")
            box.add_css_class(f"shelf-{lay}")
        else:
            box = Gtk.Box(spacing=16)
            box.add_css_class("shelf")
        tall = lay != "shelf"
        self.set_policy(Gtk.PolicyType.NEVER if tall else Gtk.PolicyType.AUTOMATIC,
                        Gtk.PolicyType.AUTOMATIC if tall else Gtk.PolicyType.NEVER)
        self.set_propagate_natural_height(not tall)
        self.set_vexpand(tall)
        return box

    def _rebuild(self, games, selected: str | None) -> None:
        self._box = self._container()
        self.set_child(self._box)
        self._cards = {}
        self._slots = {}
        self._plays = {}
        self._progress_labels = {}
        self._ach_boxes = {}
        lay = self.layout
        for game in games:
            if lay == "list":
                card = slot = self._make_row(game)
            elif lay in ("grid", "compact"):
                card = self._make_tile(game)
                slot = Gtk.FlowBoxChild(child=card, focusable=False)
            else:
                card = slot = self._make_card(game)
            self._cards[game.id] = card
            self._slots[game.id] = slot
            self._box.append(slot)
        add = self._make_add_row() if lay == "list" else self._make_add()
        if lay in ("grid", "compact"):
            add.set_size_request(-1, -1)
            add.set_margin_top(0)
            add.set_valign(Gtk.Align.FILL)
            add = Gtk.FlowBoxChild(child=AspectBin(add, self._size()[0]), focusable=False)
        self._box.append(add)
        self.select(selected, emit=False)
        keep = self._focus_gid
        if self.couch and (keep in self._plays or keep == ADD_KEY):  # a rebuild must not drop the pad's place
            GLib.idle_add(self._refocus, keep)

    # ---- grid layouts: covers edge to edge, details on hover -----------
    def _make_tile(self, game) -> Gtk.Widget:
        overlay = Gtk.Overlay()
        overlay.add_css_class("tile-cover")
        overlay.set_overflow(Gtk.Overflow.HIDDEN)
        tex = load_texture(game.art.cover)
        if tex is not None:
            overlay.set_child(KenBurnsPicture(tex, animate=False))
        else:
            name = Gtk.Label(label=game.name, wrap=True, justify=Gtk.Justification.CENTER,
                             margin_start=14, margin_end=14, max_width_chars=12)
            name.add_css_class("card-name")
            overlay.set_child(name)
        if game.status == "ok":
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3,
                           valign=Gtk.Align.END, can_target=False)
            info.add_css_class("tile-info")
            title = Gtk.Label(label=game.name, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                              use_markup=False, max_width_chars=1, hexpand=True)
            title.add_css_class("tile-name")
            info.append(title)
            text = fmt.summary(game.playtime_s, game.last_played, datetime.now())
            if game.size_bytes > 0:
                text = f"{text} · {fmt.size(game.size_bytes)}"
            line = Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                             max_width_chars=1, hexpand=True)
            line.add_css_class("card-info")
            info.append(line)
            ach = self._make_ach(game.id)
            ach.set_margin_start(0)
            info.append(ach)
            overlay.add_overlay(info)
            click = Gtk.GestureClick()
            click.connect("released", lambda *_: self.select(game.id))
            overlay.add_controller(click)
            play = Gtk.Button(icon_name="media-playback-start-symbolic",
                              halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            play.add_css_class("card-play")
            play.add_css_class("circular")
            play.connect("clicked", lambda *_: self.emit("play-requested", game.id))
            focus = Gtk.EventControllerFocus()
            focus.connect("enter", lambda *_: self._card_focused(game.id))
            play.add_controller(focus)
            self._plays[game.id] = play
            if self.play_blocked:
                play.set_sensitive(False)
                play.set_tooltip_text(_("Aguarde a instalação terminar"))
            overlay.add_overlay(play)
            overlay.add_overlay(self._make_menu(game))
            if game.favorite:
                star = Gtk.Image(icon_name="starred-symbolic", halign=Gtk.Align.START,
                                 valign=Gtk.Align.START, margin_top=8, margin_start=8,
                                 can_target=False)
                star.add_css_class("card-star")
                overlay.add_overlay(star)
        else:
            overlay.add_overlay(self._make_status(game))
        tile = AspectBin(overlay, self._size()[0])
        tile.add_css_class("tile")
        return tile

    # ---- list layout (Steam-like) -------------------------------------
    def _on_row_selected(self, _box, row) -> None:
        gid = getattr(row, "game_id", None)
        if gid and gid != self._selected:
            self.select(gid)

    def _on_row_activated(self, _box, row) -> None:
        gid = getattr(row, "game_id", None)
        if gid == ADD_KEY:
            self.emit("add-requested")
        elif gid and not self.play_blocked and getattr(row, "playable", False):
            self.emit("play-requested", gid)  # double click or Enter, like Steam

    def _make_row(self, game) -> Gtk.Widget:
        row = Gtk.ListBoxRow()
        row.game_id = game.id
        row.playable = game.status == "ok"
        row.add_css_class("game-row")
        box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=10, margin_end=6)
        thumb = Gtk.Overlay()
        thumb.add_css_class("row-thumb")
        thumb.set_overflow(Gtk.Overflow.HIDDEN)
        thumb.set_size_request(32, 48)
        thumb.set_valign(Gtk.Align.CENTER)
        tex = load_texture(game.art.cover)
        if tex is not None:
            thumb.set_child(KenBurnsPicture(tex, animate=False))
        else:
            thumb.set_child(Gtk.Image(icon_name="input-gaming-symbolic", pixel_size=20))
        box.append(thumb)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True,
                       valign=Gtk.Align.CENTER)
        top = Gtk.Box(spacing=6)
        name = Gtk.Label(label=game.name, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                         use_markup=False)
        name.add_css_class("row-name")
        top.append(name)
        if game.favorite:
            star = Gtk.Image(icon_name="starred-symbolic", pixel_size=12)
            star.add_css_class("card-star")
            top.append(star)
        text.append(top)
        line = Gtk.Box(spacing=8)
        if game.status == "ok":
            info = fmt.summary(game.playtime_s, game.last_played, datetime.now())
            if game.size_bytes > 0:
                info = f"{info} · {fmt.size(game.size_bytes)}"
            label = Gtk.Label(label=info, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            label.add_css_class("card-info")
            line.append(label)
            ach = self._make_ach(game.id)
            ach.set_margin_start(0)
            line.append(ach)
        else:
            line.append(self._row_status(game))
        text.append(line)
        box.append(text)
        if game.status == "ok":
            play = Gtk.Button(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER,
                              tooltip_text=_("Jogar"))
            play.add_css_class("row-play")
            play.add_css_class("circular")
            play.connect("clicked", lambda *_: self.emit("play-requested", game.id))
            if self.play_blocked:
                play.set_sensitive(False)
                play.set_tooltip_text(_("Aguarde a instalação terminar"))
            self._plays[game.id] = play
            box.append(play)
            menu = self._make_menu(game)
            menu.set_valign(Gtk.Align.CENTER)
            menu.set_margin_top(0)
            menu.set_margin_end(0)
            box.append(menu)
        row.set_child(box)
        return row

    def _row_status(self, game) -> Gtk.Widget:
        box = Gtk.Box(spacing=8)
        if game.status == "queued":
            text, signal, action = _("Na fila"), "cancel-queued", _("Cancelar")
        elif game.status == "installing":
            text, signal, action = (self._progress.get(game.id, _("Instalando…")),
                                    "cancel-install", _("Cancelar"))
            box.append(Gtk.Spinner(spinning=True))
        else:
            text, signal, action = _("Falhou"), "remove", _("Remover")
        label = Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        label.add_css_class("card-info")
        if game.status == "installing":
            self._progress_labels[game.id] = label
        box.append(label)
        btn = Gtk.Button(label=action, css_classes=["flat", "small-pill"])
        btn.connect("clicked", lambda *_: self.emit(signal, game.id))
        box.append(btn)
        return box

    def _make_add_row(self) -> Gtk.Widget:
        row = Gtk.ListBoxRow()
        row.game_id = ADD_KEY
        row.add_css_class("game-row")
        label = Gtk.Label(label=_("+ Adicionar"), xalign=0, margin_top=12, margin_bottom=12,
                          margin_start=14)
        label.add_css_class("card-info")
        row.set_child(label)
        self._add_btn = row
        return row

    def select(self, game_id: str | None, emit: bool = True) -> None:
        if self._selected in self._cards:
            self._cards[self._selected].remove_css_class("selected")
        self._selected = game_id
        if game_id in self._cards:
            card = self._cards[game_id]
            card.add_css_class("selected")
            if isinstance(card, Gtk.ListBoxRow) and isinstance(self._box, Gtk.ListBox):
                self._box.select_row(card)
        if emit and game_id:
            self.emit("select", game_id)

    def _make_add(self) -> Gtk.Widget:
        btn = Gtk.Button(valign=Gtk.Align.START, margin_top=6)
        btn.add_css_class("card-add")
        btn.set_size_request(*self._size())
        label = Gtk.Label(label=_("+ Adicionar"))
        btn.set_child(label)
        btn.connect("clicked", lambda *_: self.emit("add-requested"))
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_: setattr(self, "_focus_gid", ADD_KEY))
        btn.add_controller(focus)
        self._add_btn = btn
        return btn

    def _make_card(self, game) -> Gtk.Widget:
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                       valign=Gtk.Align.START, margin_top=6)
        wrap.add_css_class("card-wrap")
        overlay = Gtk.Overlay()
        overlay.add_css_class("card")
        overlay.set_overflow(Gtk.Overflow.HIDDEN)
        overlay.set_size_request(*self._size())
        overlay.set_halign(Gtk.Align.START)
        overlay.set_valign(Gtk.Align.START)
        wrap.append(overlay)
        if game.status == "ok":
            text = fmt.summary(game.playtime_s, game.last_played, datetime.now())
            if game.size_bytes > 0:
                text = f"{text} · {fmt.size(game.size_bytes)}"
            info = Gtk.Label(label=text,
                             xalign=0, ellipsize=Pango.EllipsizeMode.END,
                             max_width_chars=1, margin_start=2)
            info.add_css_class("card-info")
            wrap.append(info)
            wrap.append(self._make_ach(game.id))

        tex = load_texture(game.art.cover)
        if tex is not None:
            overlay.set_child(KenBurnsPicture(tex, animate=False))
        else:
            name = Gtk.Label(label=game.name, wrap=True, justify=Gtk.Justification.CENTER,
                             margin_start=14, margin_end=14, max_width_chars=12)
            name.add_css_class("card-name")
            overlay.set_child(name)

        if game.status == "ok":
            click = Gtk.GestureClick()
            click.connect("released", lambda *_: self.select(game.id))
            overlay.add_controller(click)
            play = Gtk.Button(icon_name="media-playback-start-symbolic",
                              halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            play.add_css_class("card-play")
            play.add_css_class("circular")
            play.connect("clicked", lambda *_: self.emit("play-requested", game.id))
            focus = Gtk.EventControllerFocus()
            focus.connect("enter", lambda *_: self._card_focused(game.id))
            play.add_controller(focus)
            self._plays[game.id] = play
            if self.play_blocked:
                play.set_sensitive(False)
                play.set_tooltip_text(_("Aguarde a instalação terminar"))
            overlay.add_overlay(play)
            overlay.add_overlay(self._make_menu(game))
            if game.favorite:
                star = Gtk.Image(icon_name="starred-symbolic", halign=Gtk.Align.START,
                                 valign=Gtk.Align.START, margin_top=8, margin_start=8,
                                 can_target=False)
                star.add_css_class("card-star")
                overlay.add_overlay(star)
        else:
            overlay.add_overlay(self._make_status(game))
        return wrap

    def _make_ach(self, game_id: str) -> Gtk.Widget:
        box = Gtk.Box(spacing=4, margin_start=2, visible=False)
        icon = Gtk.Image(icon_name=icons.trophy(), pixel_size=12)
        icon.add_css_class("card-info")
        label = Gtk.Label(xalign=0)
        label.add_css_class("card-info")
        box.append(icon)
        box.append(label)
        self._ach_boxes[game_id] = box
        self._show_ach(game_id)
        return box

    def _show_ach(self, game_id: str) -> None:
        box = self._ach_boxes.get(game_id)
        got = self._ach.get(game_id)
        if box is None:
            return
        box.set_visible(got is not None)
        if got is not None:
            unlocked, total = got
            box.get_last_child().set_label(f"{unlocked}/{total}" if total else str(unlocked))

    def set_achievements(self, summaries: dict[str, tuple[int, int]]) -> None:
        """Progress per game id, from cache only. Updates the cards in place."""
        self._ach = dict(summaries)
        for gid in self._ach_boxes:
            self._show_ach(gid)

    def scroll_to(self, game_id: str) -> None:
        """Smoothly scroll so the game's card sits in the middle of the view. Waits for a
        closing dialog to give focus back first, so that cannot scroll it away again."""
        GLib.timeout_add(260, self._scroll_to, game_id)

    def _scroll_to(self, game_id: str) -> bool:
        card = self._cards.get(game_id)
        if card is None or not card.get_mapped():
            return False
        ok, rect = card.compute_bounds(self._box)
        if not ok:
            return False
        if self.layout == "shelf":
            adj, pos, size = self.get_hadjustment(), rect.get_x(), rect.get_width()
        else:
            adj, pos, size = self.get_vadjustment(), rect.get_y(), rect.get_height()
        page = adj.get_page_size()
        target = max(adj.get_lower(),
                     min(pos + size / 2 - page / 2, adj.get_upper() - page))
        self._scroll_anim = Adw.TimedAnimation(
            widget=self, value_from=adj.get_value(), value_to=target, duration=450,
            easing=Adw.Easing.EASE_OUT_CUBIC,
            target=Adw.PropertyAnimationTarget.new(adj, "value"))
        self._scroll_anim.play()
        return False

    def _refocus(self, game_id: str) -> bool:
        play = self._add_btn if game_id == ADD_KEY else self._plays.get(game_id)
        if play is not None:
            play.grab_focus()
        return False

    def _card_focused(self, game_id: str) -> None:
        self._focus_gid = game_id
        if self.couch and game_id != self._selected:
            self.select(game_id)

    def _make_menu(self, game) -> Gtk.Widget:
        group = Gio.SimpleActionGroup()
        for action, signal in (("cover", "change-cover"), ("recover", "refetch-cover"), ("uninstall", "uninstall"),
                               ("force", "force-play"),
                               ("properties", "properties"),
                               ("diagnose", "diagnose"),
                               ("achievements", "achievements"),
                               ("saves-export", "saves-export"),
                               ("saves-import-file", "saves-import-file"),
                               ("saves-import-folder", "saves-import-folder"),
                               ("saves-restore", "saves-restore")):
            act = Gio.SimpleAction.new(action, None)
            act.connect("activate", lambda *_a, s=signal: self.emit(s, game.id))
            group.add_action(act)
        fav = Gio.SimpleAction.new_stateful("favorite", None, GLib.Variant("b", game.favorite))
        fav.connect("activate", lambda *_a: self.emit("toggle-favorite", game.id))
        group.add_action(fav)
        cat = Gio.SimpleAction.new_stateful("category", GLib.VariantType.new("s"),
                                            GLib.Variant("s", game.category or ""))
        cat.connect("change-state",
                    lambda _a, value: self.emit("set-category", game.id, value.get_string()))
        group.add_action(cat)
        menu = Gio.Menu()
        menu.append(_("Favorito"), "card.favorite")
        categories = Gio.Menu()
        for label, value in ((_("Nenhuma"), ""), (_("Jogando"), "jogando"),
                             (_("Quero jogar"), "quero-jogar"), (_("Terminado"), "terminados")):
            categories.append(label, f"card.category('{value}')")
        menu.append_submenu(_("Categoria"), categories)
        menu.append(_("Forçar abrir"), "card.force")
        if self.monitors and is_unity(game):
            mon = Gio.SimpleAction.new_stateful("monitor", GLib.VariantType.new("i"),
                                                GLib.Variant("i", game.monitor or 0))

            def on_monitor(action, value, gid=game.id):
                action.set_state(value)
                self.emit("set-monitor", gid, value.get_int32())
            mon.connect("change-state", on_monitor)
            group.add_action(mon)
            sub = Gio.Menu()
            sub.append(_("Automático"), "card.monitor(0)")
            for number, label in self.monitors:
                sub.append(label, f"card.monitor({number})")
            menu.append_submenu(_("Monitor"), sub)
        saves = Gio.Menu()
        saves.append(_("Exportar…"), "card.saves-export")
        saves.append(_("Importar arquivo…"), "card.saves-import-file")
        saves.append(_("Importar pasta…"), "card.saves-import-folder")
        saves.append(_("Restaurar backup…"), "card.saves-restore")
        menu.append_submenu(_("Saves"), saves)
        menu.append(_("Conquistas"), "card.achievements")
        menu.append(_("Propriedades"), "card.properties")
        menu.append(_("Diagnóstico"), "card.diagnose")
        menu.append(_("Trocar capa…"), "card.cover")
        menu.append(_("Buscar capa de novo"), "card.recover")
        menu.append(_("Desinstalar"), "card.uninstall")
        btn = Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu,
                             halign=Gtk.Align.END, valign=Gtk.Align.START,
                             margin_top=6, margin_end=6)
        btn.add_css_class("card-menu")
        btn.add_css_class("circular")
        btn.set_focusable(not self.couch)
        btn.insert_action_group("card", group)
        return btn

    def _make_status(self, game) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.END,
                      margin_bottom=0)
        box.add_css_class("card-status")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12,
                        margin_bottom=12, margin_start=10, margin_end=10)
        box.append(inner)
        if game.status == "queued":
            inner.append(Gtk.Label(label=_("Na fila"), css_classes=["caption-heading"]))
            btn = Gtk.Button(label=_("Cancelar"), css_classes=["pill"])
            btn.connect("clicked", lambda *_: self.emit("cancel-queued", game.id))
            inner.append(btn)
        elif game.status == "installing":
            inner.append(Gtk.Spinner(spinning=True))
            label = Gtk.Label(label=self._progress.get(game.id, _("Instalando…")),
                              css_classes=["caption"])
            self._progress_labels[game.id] = label
            inner.append(label)
            btn = Gtk.Button(label=_("Cancelar"), css_classes=["pill"])
            btn.connect("clicked", lambda *_: self.emit("cancel-install", game.id))
            inner.append(btn)
        else:
            inner.append(Gtk.Label(label=_("Falhou"), css_classes=["caption-heading"]))
            btn = Gtk.Button(label=_("Remover"), css_classes=["pill"])
            btn.connect("clicked", lambda *_: self.emit("remove", game.id))
            inner.append(btn)
        return box

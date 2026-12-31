from __future__ import annotations

import dataclasses
import logging
from datetime import datetime
import shutil
import random
import threading
import zipfile
import uuid
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from gamehub.core.saves import SaveImportError
from gamehub.i18n import _, ngettext
from gamehub.core import achievements, desktop, diagnose, filtering, fmt, perf, saves, steamschema
from gamehub.core.art import fetch_art, is_custom_cover, remove_custom_cover, set_custom_cover
from gamehub.core import disk, updates
from gamehub import __version__
from gamehub.core.detect import ArchiveError, classify
from gamehub.core.gamesettings import program_options, settings_from_program
from gamehub.core.install import (InstallCancelled, InstallFailed, finish_install,
                                  plan_install, retry_plan, run_install)
from gamehub.core.library import Game, GameSettings, Library
from gamehub.core.queue import InstallQueue
from gamehub.config import save_overrides
from gamehub.core.running import game_process_running, windows_program_running
from gamehub.core.safety import safe_rmtree
from gamehub.core.uninstall import uninstall
from gamehub.ui.controller_dialog import ControllerDialog
from gamehub.ui.couch import Couch
from gamehub.ui.gamepad import GamepadWatcher
from gamehub.ui.add_dialog import AddDialog, ArtFetch
from gamehub.ui.hero import Hero, KenBurnsPicture
from gamehub.ui.bottle_dialog import BottleDialog
from gamehub.ui.achievements_dialog import AchievementsDialog
from gamehub.ui.steam_unlock_dialog import SteamUnlockDialog
from gamehub.ui.diagnose_dialog import DiagnoseDialog
from gamehub.ui.properties_dialog import PropertiesDialog
from gamehub.core import monitor
from gamehub.ui.runner import GameRunner
from gamehub.ui.roulette import RouletteDialog
from gamehub.ui.shelf import LAYOUTS, Shelf, art_mtime
from gamehub.ui.uninstall_dialog import UninstallDialog

log = logging.getLogger(__name__)

IMAGE_EXTS = ("png", "jpg", "jpeg", "webp")


class _DoneFetch:
    """A cover that finished before the hub was closed (stands in for ArtFetch)."""

    def __init__(self, dest: Path, result) -> None:
        self.dest, self.result = Path(dest), result

    def on_done(self, cb) -> None:
        cb(self.result)


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, cfg, lib, bottles):
        super().__init__(application=app, title="Game Hub", default_width=1100, default_height=720)
        self.add_css_class("gamehub")
        self.cfg, self.lib, self.bottles = cfg, lib, bottles
        self._saves_busy: set[str] = set()
        self._refetching: set[str] = set()
        self.selected: str | None = None
        self._busy = False  # a worker owns the library file (private copy) right now
        self._deferred: list = []
        self._cancels: dict[str, threading.Event] = {}  # game id -> cancel flag of its install
        self._add_open = False
        self._pending_paths: list[Path] = []  # picked/dropped, waiting for their add dialog
        self.queue = InstallQueue()
        # load before anything can save, so an early add never overwrites the old queue
        self._restore_msgs = self.queue.load(self.cfg.data_dir / "queue.json", self.cfg.art_dir)
        for item in self.queue:
            item.payload = self._rebuild_fetch(item)
        self._queue_wait = False  # queue paused until a running game closes
        self._busy_label = ""
        self._bottle_busy = False  # the bottle dialog owns _busy right now
        self._closing_ok = False
        self._sizing: set[tuple[Path, Path | None]] = set()  # (root, exe) being sized or awaiting the space alert
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", lambda *_: self.gamepad and self.gamepad.close())
        self.runner = GameRunner(lib, bottles, self.refresh, self.toast, self._mutate,
                                 on_already_open=self._offer_force,
                                 on_finished=self._game_finished)

        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        add_menu = Gio.Menu()
        add_menu.append(_("Escolher pasta…"), "win.add-folder")
        add_menu.append(_("Escolher .exe…"), "win.add-exe")
        self.add_button = Gtk.MenuButton(icon_name="list-add-symbolic", tooltip_text=_("Adicionar jogo"),
                                         menu_model=add_menu)
        header.pack_start(self.add_button)
        self.title_widget = Adw.WindowTitle(title="Game Hub", subtitle="")
        header.set_title_widget(self.title_widget)
        for name, fn in (("add-folder", self.pick_folder), ("add-exe", self.pick_exe)):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", lambda *_a, f=fn: f())
            self.add_action(act)
        sort_action = Gio.SimpleAction.new_stateful(
            "sort", GLib.VariantType.new("s"), GLib.Variant("s", lib.sort))
        sort_action.connect("change-state", self._on_sort)
        self.add_action(sort_action)
        sort_menu = Gio.Menu()
        for label, value in ((_("Jogados recentemente"), "recent"), (_("Nome"), "name"),
                             (_("Tempo de jogo"), "playtime")):
            sort_menu.append(label, f"win.sort('{value}')")
        layout = lib.meta.get("layout")
        layout_action = Gio.SimpleAction.new_stateful(
            "layout", GLib.VariantType.new("s"),
            GLib.Variant("s", layout if layout in LAYOUTS else "shelf"))
        layout_action.connect("change-state", self._on_layout)
        self.add_action(layout_action)
        self._layout_action = layout_action
        lang_action = Gio.SimpleAction.new_stateful(
            "language", GLib.VariantType.new("s"),
            GLib.Variant("s", cfg.language or "system"))
        lang_action.connect("change-state", self._on_language)
        self.add_action(lang_action)
        lang_menu = Gio.Menu()
        for label, value in ((_("Automático (sistema)"), "system"),
                             ("Português", "pt"), ("English", "en")):
            lang_menu.append(label, f"win.language('{value}')")
        menu = Gio.Menu()
        menu.append_submenu(_("Idioma"), lang_menu)
        menu.append(_("Desbloquear conquistas Steam"), "win.steam-unlock")
        menu.append(_("Testar controle"), "win.test-controller")
        menu.append(_("Preferências da garrafa"), "app.bottle-prefs")
        menu.append(_("Sobre"), "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                       tooltip_text=_("Menu")))
        # the everyday choices get their own buttons: layout, order, a random pick
        layouts = Gtk.Box()
        layouts.add_css_class("linked")
        for n, (value, icon, label) in enumerate((
                ("shelf", "view-paged-symbolic", _("Prateleira")),
                ("grid", "view-grid-symbolic", _("Grade")),
                ("compact", "view-app-grid-symbolic", _("Grade compacta")),
                ("list", "view-list-symbolic", _("Lista"))), start=1):
            layouts.append(Gtk.ToggleButton(
                icon_name=icon, action_name="win.layout",
                action_target=GLib.Variant("s", value),
                tooltip_text=f"{label} (Ctrl+{n})"))
        header.pack_start(layouts)
        sort_btn = Gtk.MenuButton(icon_name="view-sort-descending-symbolic",
                                  menu_model=sort_menu, tooltip_text=_("Ordenar por"))
        header.pack_end(sort_btn)
        shuffle = Gtk.Button(icon_name="media-playlist-shuffle-symbolic",
                             tooltip_text=_("Roleta: sortear um jogo"))
        shuffle.connect("clicked", lambda *_: self.open_roulette())
        header.pack_end(shuffle)
        couch_btn = Gtk.Button(icon_name="view-fullscreen-symbolic",
                               tooltip_text=_("Modo sofá (F11)"))
        couch_btn.connect("clicked", lambda *_: self.couch.toggle())
        header.pack_end(couch_btn)
        steam_unlock = Gio.SimpleAction.new("steam-unlock", None)
        steam_unlock.connect("activate", lambda *_: SteamUnlockDialog(
            self.cfg, self.toast, self._earned_in_hub).present(self))
        self.add_action(steam_unlock)
        test_pad = Gio.SimpleAction.new("test-controller", None)
        test_pad.connect("activate", lambda *_: self.open_controller_test())
        self.add_action(test_pad)
        view.add_top_bar(header)
        self.view = "todos"
        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Buscar jogos"), hexpand=True)
        self.search_entry.connect("search-changed", lambda *_: self.refresh())
        self.search_bar = Gtk.SearchBar(child=self.search_entry, show_close_button=False)
        self.search_bar.connect_entry(self.search_entry)
        self.search_bar.connect("notify::search-mode-enabled", self._on_search_mode)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_type_to_search)
        self.add_controller(keys)
        search_btn = Gtk.ToggleButton(icon_name="system-search-symbolic",
                                      tooltip_text=_("Buscar (Ctrl+F)"))
        search_btn.bind_property("active", self.search_bar, "search-mode-enabled",
                                 GObject.BindingFlags.BIDIRECTIONAL)
        header.pack_end(search_btn)
        view.add_top_bar(self.search_bar)
        shortcuts = Gtk.ShortcutController()
        shortcuts.set_scope(Gtk.ShortcutScope.GLOBAL)
        shortcuts.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("<Control>f"),
            Gtk.CallbackAction.new(lambda *_: search_btn.set_active(True) or
                                   self.search_entry.grab_focus() or True)))
        for n, value in enumerate(LAYOUTS, start=1):
            sc = Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string(f"<Control>{n}"),
                                  Gtk.NamedAction.new("win.layout"))
            sc.set_arguments(GLib.Variant("s", value))
            shortcuts.add_shortcut(sc)
        shortcuts.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("F11"),
            Gtk.CallbackAction.new(self._f11)))
        shortcuts.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("Escape"),
            Gtk.CallbackAction.new(self._escape_couch)))
        self.add_controller(shortcuts)
        views = Gtk.Box(spacing=0, halign=Gtk.Align.CENTER, margin_top=6, margin_bottom=6)
        views.add_css_class("linked")
        first = None
        for value, label in (("todos", _("Todos")), ("favoritos", _("Favoritos")),
                             ("jogando", _("Jogando")), ("quero-jogar", _("Quero jogar")),
                             ("terminados", _("Terminados"))):
            btn = Gtk.ToggleButton(label=label, active=value == "todos")
            if first is None:
                first = btn
            else:
                btn.set_group(first)
            btn.connect("toggled", self._on_view, value)
            views.append(btn)
        view.add_top_bar(views)

        self.hero = Hero()
        self.hero.connect("play-requested", lambda _w, gid: self.play(gid))
        self.shelf = Shelf()
        self.shelf.connect("select", lambda _w, gid: self.select(gid))
        self.shelf.connect("play-requested", lambda _w, gid: self.play(gid))
        self.shelf.connect("refetch-cover", lambda _w, gid: self.refetch_cover(gid))
        self.shelf.connect("change-cover", lambda _w, gid: self.change_cover(gid))
        self.shelf.connect("uninstall", lambda _w, gid: self.ask_uninstall(gid))
        self.shelf.connect("remove", lambda _w, gid: self.remove_failed(gid))
        self.shelf.connect("add-requested", lambda *_: self.add_button.popup())
        self.shelf.connect("set-monitor", lambda _w, gid, n: self.set_monitor(gid, n))
        self.shelf.connect("force-play", lambda _w, gid: self.force_play(gid))
        self.shelf.connect("properties", lambda _w, gid: self.open_properties(gid))
        self.shelf.connect("diagnose", lambda _w, gid: self.open_diagnose(gid))
        self.shelf.connect("achievements", lambda _w, gid: self.open_achievements(gid))
        self.shelf.connect("saves-export", lambda _w, gid: self.saves_export(gid))
        self.shelf.connect("saves-import-file", lambda _w, gid: self.saves_import(gid, False))
        self.shelf.connect("saves-import-folder", lambda _w, gid: self.saves_import(gid, True))
        self.shelf.connect("saves-restore", lambda _w, gid: self.saves_restore(gid))
        self.shelf.connect("toggle-favorite", lambda _w, gid: self.toggle_favorite(gid))
        self.shelf.connect("set-category", lambda _w, gid, c: self.set_category(gid, c))
        self.shelf.connect("cancel-queued", lambda _w, key: self.cancel_queued(key))
        self.shelf.connect("cancel-install", lambda _w, gid: self._confirm_cancel_install(gid))
        self.hero.connect("force-requested", lambda _w, gid: self.force_play(gid))
        self.hero.connect("achievements-requested", lambda _w, gid: self.open_achievements(gid))
        self.connect("notify::is-active", lambda *_: self._update_motion())
        self._ach_found: dict[str, achievements.Progress] = {}
        self._ach_ids: set[str] = set()
        self._ach_prefetched: set[int] = set()
        self._ach_icon_tried: set[str] = set()
        self._ach_games: list = []
        self._ach_timer = 0
        self.couch = Couch(self, self.shelf, on_change=lambda _on: self.refresh())
        self.gamepad = (GamepadWatcher(self.couch.handle, None, self._pad_allowed)
                        if GamepadWatcher.available() else None)
        self.shelf.monitors = self._monitor_choices()
        main = Gtk.Stack()  # hero over the cards, or (list layout) list beside the hero
        self._main_v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._main_h = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=360,
                                 shrink_start_child=False, resize_start_child=False)
        self._main_h.add_css_class("library-split")
        main.add_named(self._main_v, "v")
        main.add_named(self._main_h, "h")
        self._main = main
        self._shown_layout = None
        empty = Adw.StatusPage(title=_("Nenhum jogo ainda"),
                               description=_("Arraste um jogo aqui ou clique em +"),
                               icon_name="input-gaming-symbolic")
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(main, "main")
        self.stack.add_named(empty, "empty")
        self.stack.add_named(Adw.StatusPage(title=_("Nenhum jogo encontrado"),
                                            description=_("Tente outra busca ou outra lista"),
                                            icon_name="system-search-symbolic"), "nofound")
        self.toasts.set_child(self.stack)
        self.drop_hint = Gtk.Box(can_target=False, can_focus=False)
        self.drop_hint.add_css_class("drop-hint")
        zone = Gtk.Overlay(child=self.toasts)
        zone.add_overlay(self.drop_hint)
        view.set_content(zone)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("enter", self._drop_enter)
        drop.connect("leave", lambda *_: self.drop_hint.remove_css_class("active"))
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)
        self.set_content(view)
        self.refresh()

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=text))

    # ---- library mutation gate ----------------------------------------
    def _mutate(self, fn, refresh: bool = True) -> None:
        """Run fn on the main thread then save; deferred while a worker owns the file."""
        if self._busy:
            self._deferred.append((fn, refresh))
            return
        fn()
        self.lib.save()
        if refresh:
            self.refresh()

    def _reload_and_flush(self) -> None:
        """lib.load() from disk then flush; _busy is always cleared."""
        try:
            self.lib.load()
        except Exception:
            self.toast(_("Não foi possível ler a biblioteca."))
        finally:
            self._flush()

    def _flush(self) -> None:
        self._busy = False
        deferred, self._deferred = self._deferred, []
        for fn, _refresh in deferred:
            fn()
        if deferred:
            self.lib.save()
        self.refresh()
        GLib.idle_add(self._kick_queue)

    def _refuse_if_busy(self) -> bool:
        if self._busy:
            self.toast(_("Aguarde a operação atual terminar"))
        return self._busy

    def _refuse_if_game_running(self, action: str) -> bool:
        """Installs/uninstalls must not run next to a game (see windows_program_running)."""
        name = None
        if self.runner.running:
            g = self.lib.get(next(iter(self.runner.running)))
            name = g.name if g else _("o jogo")
        else:
            exe = windows_program_running()
            if exe:
                name = next((g.name for g in self.lib.games()
                             if Path(g.exe_path).name.casefold() == exe.casefold()), exe)
        if name:
            self.toast(_("Feche {name} antes de {action}").format(name=name, action=action))
        return name is not None

    def _write_desktop(self, game: Game) -> None:
        """Rewrite the .desktop entry (spawns update-desktop-database) off the main thread."""
        snap = dataclasses.replace(game)
        exec_line = desktop.launcher_exec(snap.id)

        def work() -> None:
            try:
                desktop.write_entry(snap, exec_line, snap.art.cover, self.cfg.apps_dir)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    # ---- add flow -------------------------------------------------------
    def _drop_enter(self, *_):
        self.drop_hint.add_css_class("active")
        return Gdk.DragAction.COPY

    def _on_drop(self, _target, value, _x, _y) -> bool:
        self.drop_hint.remove_css_class("active")
        paths = [Path(f.get_path()) for f in value.get_files() if f.get_path()]
        if not paths:
            return False
        GLib.idle_add(self._handle_paths, paths)
        return True

    def _handle_paths(self, paths: list[Path]) -> bool:
        for p in paths:
            self.handle_path(p)
        return False

    def pick_folder(self) -> None:
        dlg = Gtk.FileDialog(title=_("Escolher pasta(s) do jogo"))
        dlg.select_multiple_folders(
            self, None, lambda d, r: self._picked(d.select_multiple_folders_finish, r))

    def pick_exe(self) -> None:
        flt = Gtk.FileFilter(name=_("Executáveis (.exe)"))
        flt.add_pattern("*.exe")
        flt.add_pattern("*.EXE")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dlg = Gtk.FileDialog(title=_("Escolher executável(is)"), filters=filters, default_filter=flt)
        dlg.open_multiple(self, None, lambda d, r: self._picked(d.open_multiple_finish, r))

    def _picked(self, finish, result) -> None:
        try:
            files = finish(result)
        except GLib.Error:
            return  # dismissed
        paths = [Path(f.get_path()) for f in files if f.get_path()] if files else []
        self._handle_paths(paths)

    def handle_path(self, path: Path) -> bool:
        """Confirm one game (name/cover) and put it in the install queue."""
        if self._add_open:  # one add dialog at a time; the rest wait their turn
            self._pending_paths.append(path)
            return False
        if self.queue.has_source(path) or any(path in k for k in self._sizing):
            self.toast(_("Esse jogo já está na fila"))
            return self._next_pending()
        try:
            src = classify(path)
        except (ArchiveError, ValueError, OSError) as exc:
            self.toast(str(exc))
            return self._next_pending()
        # unique scratch folder: several queued games may share a name
        fetch = ArtFetch(src.suggested_name, self.cfg.art_dir / f".fila-{uuid.uuid4().hex}",
                         self.cfg.steamgriddb_key)
        self._add_open = True

        def confirm(name, f):
            self._add_open = False
            self._check_space(src, name, f)
            self._next_pending()

        def cancel(f):
            self._add_open = False
            self._discard_art(f)
            self._next_pending()
        AddDialog(src, fetch, confirm, cancel).present(self)
        return False

    def _next_pending(self) -> bool:
        if self._pending_paths and not self._add_open:
            self.handle_path(self._pending_paths.pop(0))
        return False

    def _on_language(self, action, value) -> None:
        choice = value.get_string()
        if choice == action.get_state().get_string():
            return
        try:
            save_overrides(self.cfg.config_file,
                           language=None if choice == "system" else choice)
        except (ValueError, OSError):
            self.toast(_("Não foi possível salvar o idioma"))
            return
        action.set_state(value)
        can_restart = not (self.runner.running or len(self.queue) or self._busy or self._sizing)
        dlg = Adw.AlertDialog(
            heading=_("Reabrir o Game Hub?"),
            body=_("O novo idioma aparece quando o Game Hub é reaberto.") if can_restart else
            _("O novo idioma aparece na próxima vez que você abrir o Game Hub "
              "(agora há um jogo ou uma instalação em andamento)."))
        dlg.add_response("later", _("Depois"))
        if can_restart:
            dlg.add_response("restart", _("Reabrir agora"))
            dlg.set_response_appearance("restart", Adw.ResponseAppearance.SUGGESTED)
            dlg.set_default_response("restart")
        dlg.set_close_response("later")
        dlg.connect("response", lambda _d, r: r == "restart" and self._restart())
        dlg.present(self)

    def _restart(self) -> None:
        app = self.get_application()
        app.restart_requested = True
        self._closing_ok = True
        app.quit()

    def _on_close_request(self, *_args) -> bool:
        """Confirm before closing with work pending (the queue itself is saved)."""
        if self._closing_ok or not (len(self.queue) or self._busy or self._sizing):
            return False
        dlg = Adw.AlertDialog(
            heading=_("Fechar o Game Hub?"),
            body=_("A fila continua na próxima vez que você abrir o Game Hub. "
                   "A instalação em andamento será cancelada."))
        dlg.add_response("cancel", _("Continuar aberto"))
        dlg.add_response("close", _("Fechar mesmo assim"))
        dlg.set_response_appearance("close", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")

        def on_response(_d, resp) -> None:
            if resp == "close":
                self._closing_ok = True
                self.close()
        dlg.connect("response", on_response)
        dlg.present(self)
        return True

    # ---- install queue ----------------------------------------------------
    def _check_space(self, src, name: str, fetch: ArtFetch) -> None:
        """Size the source off the UI thread; warn only when it will not fit."""
        key = (Path(src.root), Path(src.exe) if src.exe else None)
        self._sizing.add(key)

        def work() -> None:
            ok, need, free = True, 0, 0  # sizing failed: queue without a warning
            try:
                ok, need, free = disk.check(src, self.cfg.drive_c)
            except Exception:
                pass
            finally:
                GLib.idle_add(self._space_checked, src, name, fetch, ok, need, free)
        threading.Thread(target=work, daemon=True).start()

    def _space_checked(self, src, name, fetch, ok, need, free) -> bool:
        key = (Path(src.root), Path(src.exe) if src.exe else None)
        if self._closing_ok or not self.get_visible():
            self._sizing.discard(key)
            self._discard_art(fetch)
            return False
        if ok:
            self._sizing.discard(key)
            self._enqueue(src, name, fetch)
            return False
        dlg = Adw.AlertDialog(
            heading=_("Pode faltar espaço"),
            body=_("Precisa de ~{need}, livre {free}.").format(need=fmt.size(need), free=fmt.size(free)))
        dlg.add_response("cancel", _("Cancelar"))
        dlg.add_response("go", _("Instalar mesmo assim"))
        dlg.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")

        def on_response(_d, resp) -> None:
            self._sizing.discard(key)
            if resp == "go":
                self._enqueue(src, name, fetch)
            else:
                self._discard_art(fetch)
        dlg.connect("response", on_response)
        dlg.present(self)
        return False

    def _enqueue(self, src, name: str, fetch: ArtFetch) -> None:
        self.queue.add(src, name, fetch)
        self._save_queue()
        if self._busy or len(self.queue) > 1:
            self.toast(_("{name} entrou na fila").format(name=name))
        self.refresh()
        self._kick_queue()

    def _kick_queue(self) -> bool:
        """Start the next queued install when nothing else is running."""
        if self._busy or not len(self.queue) or self._queue_wait:
            return False
        if self._refuse_if_game_running(_("instalar (a fila continua sozinha depois)")):
            self._queue_wait = True

            def retry() -> bool:
                self._queue_wait = False
                self._kick_queue_quiet()
                return False
            GLib.timeout_add_seconds(5, retry)
            return False
        item = self.queue.pop()
        self._save_queue()
        plan = plan_install(item.source, item.name, self.cfg, self.lib)
        self._run_install(plan, item.payload, interactive=False)
        return False

    def _save_queue(self) -> None:
        try:
            self.queue.save(self.cfg.data_dir / "queue.json")
        except OSError:
            pass

    def _restore_queue(self) -> None:
        """Announce (and start) the games that were waiting when the hub was closed."""
        msgs, self._restore_msgs = self._restore_msgs, []
        n = len(self.queue)
        if n:
            self.toast(ngettext("Continuando a fila: {n} jogo", "Continuando a fila: {n} jogos", n).format(n=n))
        for msg in msgs:
            self.toast(msg)
        self._save_queue()
        if n:
            self.refresh()
            self._kick_queue()

    def _rebuild_fetch(self, item):
        """A finished cover is reused; otherwise the art is fetched again."""
        if item.cover:
            from gamehub.core.library import Art
            return _DoneFetch(Path(item.cover).parent, (None, None, Art(cover=item.cover)))
        return ArtFetch(item.source.suggested_name,
                        self.cfg.art_dir / f".fila-{uuid.uuid4().hex}",
                        self.cfg.steamgriddb_key)

    def _kick_queue_quiet(self) -> None:
        """Retry after waiting for a game to close, without repeating the toast."""
        if self._busy or not len(self.queue):
            return
        if self.runner.running or windows_program_running():
            self._queue_wait = True

            def retry() -> bool:
                self._queue_wait = False
                self._kick_queue_quiet()
                return False
            GLib.timeout_add_seconds(5, retry)
            return
        self._kick_queue()

    def cancel_queued(self, key: str) -> None:
        item = self.queue.cancel(key)
        if item is not None:
            self._save_queue()
            self._discard_art(item.payload)
            self.toast(_("{name} saiu da fila").format(name=item.name))
            self.refresh()

    def _confirm_cancel_install(self, gid: str) -> None:
        cancel = self._cancels.get(gid)
        game = self.lib.get(gid)
        if cancel is None or game is None:
            return
        dlg = Adw.AlertDialog(
            heading=_("Cancelar a instalação de {name}?").format(name=game.name),
            body=_("O que já foi copiado será apagado. Seus arquivos originais ficam como estão."))
        dlg.add_response("keep", _("Continuar instalando"))
        dlg.add_response("cancel", _("Cancelar instalação"))
        dlg.set_response_appearance("cancel", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("keep")

        def on_response(_d, resp) -> None:
            if resp != "cancel":
                return
            if self._cancels.get(gid) is not cancel:
                self.toast(_("A instalação já terminou"))
            else:
                cancel.set()
                self.shelf.set_progress(gid, _("Cancelando…"))
        dlg.connect("response", on_response)
        dlg.present(self)

    def _install_cancelled(self, plan, fetch) -> bool:
        self._cancels.pop(plan.game_id, None)
        self._reload_and_flush()
        self._discard_art(fetch)
        self.toast(_("Instalação de {name} cancelada").format(name=plan.name))
        return False

    def _discard_art(self, fetch: ArtFetch) -> None:
        def clean(_res) -> None:
            try:
                safe_rmtree(fetch.dest, self.cfg)
            except Exception:
                pass
        fetch.on_done(clean)

    def _set_progress(self, gid: str, text: str, size: int | None) -> bool:
        self.shelf.set_progress(gid, f"{text} {fmt.size(size)}" if size else text)
        return False

    def _run_install(self, plan, fetch: ArtFetch, interactive: bool) -> None:
        self._busy = True
        self._busy_label = _("Instalando… aguarde")
        if self.lib.get(plan.game_id) is None or interactive:
            self.lib.add(Game(id=plan.game_id, name=plan.name, bottle=self.cfg.bottle,
                              program_name=plan.name, exe_path="",
                              install_dir=str(plan.target_dir), kind=plan.source.kind,
                              status="installing"))
        self.refresh()

        cancel = threading.Event()
        self._cancels[plan.game_id] = cancel

        def progress(text, size):
            GLib.idle_add(self._set_progress, plan.game_id, text, size)

        def work() -> None:
            private = Library(self.cfg.library_file)
            staged = None
            try:
                private.load()
                result = run_install(plan, cfg=self.cfg, lib=private, bottles=self.bottles,
                                     progress=progress, interactive=interactive, cancel=cancel)
                GLib.idle_add(self._install_result, plan, fetch, result, interactive)
            except InstallCancelled:
                GLib.idle_add(self._install_cancelled, plan, fetch)
            except Exception as exc:
                g = private.get(plan.game_id)
                staged = g.staged_installer if g else None
                GLib.idle_add(self._install_error, plan, fetch, exc, staged, interactive)
        threading.Thread(target=work, daemon=True).start()

    def _install_result(self, plan, fetch, result, interactive) -> bool:
        self._cancels.pop(plan.game_id, None)
        if isinstance(result, list):
            self._ask_exe(plan, fetch, result)
        else:
            self._install_ok(plan, fetch, result)
        return False

    def _install_ok(self, plan, fetch, game) -> None:
        self._reload_and_flush()
        self._apply_fetched(plan.game_id, fetch)
        self.toast(_("{name} instalado").format(name=game.name))

    def _install_error(self, plan, fetch, exc, staged, interactive) -> bool:
        self._cancels.pop(plan.game_id, None)
        if (isinstance(exc, InstallFailed) and not interactive
                and plan.source.kind == "installer"):
            self._ask_interactive(plan, fetch, staged)
            return False
        self._reload_and_flush()
        self._discard_art(fetch)
        if plan.source.kind == "portable":
            self.toast(_("Não foi possível copiar o jogo."))
        else:
            self.toast(_("A instalação falhou: {error}").format(error=exc))
        return False

    def _fail_quietly(self, fetch) -> None:
        self._reload_and_flush()  # on-disk status of an interrupted install is "failed"
        self._discard_art(fetch)

    def _ask_interactive(self, plan, fetch, staged: str | None) -> None:
        dlg = Adw.AlertDialog(heading=_("A instalação automática não funcionou"),
                              body=_("Você pode abrir o instalador normal e seguir as telas."))
        dlg.add_response("cancel", _("Cancelar"))
        dlg.add_response("open", _("Abrir instalador"))
        dlg.set_response_appearance("open", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("open")
        dlg.set_close_response("cancel")

        def on_response(_d, resp) -> None:
            if resp != "open" or self._refuse_if_game_running(_("instalar")):
                self._fail_quietly(fetch)
                return
            # reuse (and keep tracking) the staged copy; finishing deletes it
            self._run_install(retry_plan(plan, staged), fetch, interactive=True)
        dlg.connect("response", on_response)
        dlg.present(self)

    def _rm_quiet(self, path: Path, staged=frozenset()) -> None:
        try:
            safe_rmtree(path, self.cfg, staged=staged)
        except Exception:
            pass

    def _ask_exe(self, plan, fetch, candidates: list[Path]) -> None:
        names = [p.name for p in candidates]
        labels = [p.name if names.count(p.name) == 1 else str(p.relative_to(plan.target_dir))
                  if p.is_relative_to(plan.target_dir) else str(p) for p in candidates]
        dlg = Adw.AlertDialog(heading=_("Qual é o executável do jogo?"))
        dlg.add_response("cancel", _("Cancelar"))
        for i, label in enumerate(labels):
            dlg.add_response(f"c{i}", label)
        dlg.set_close_response("cancel")

        def on_response(_d, resp) -> None:
            if not resp.startswith("c") or resp == "cancel":
                self._fail_quietly(fetch)
                return
            self._finish(plan, fetch, candidates[int(resp[1:])])
        dlg.connect("response", on_response)
        dlg.present(self)

    def _finish(self, plan, fetch, exe: Path) -> None:
        def work() -> None:
            private = Library(self.cfg.library_file)
            try:
                private.load()
                game = finish_install(plan, exe, cfg=self.cfg, lib=private, bottles=self.bottles)
                GLib.idle_add(self._finish_done, plan, fetch, game, None)
            except Exception as exc:
                GLib.idle_add(self._finish_done, plan, fetch, None, exc)
        threading.Thread(target=work, daemon=True).start()

    def _finish_done(self, plan, fetch, game, exc) -> bool:
        if exc is not None:
            self._install_error(plan, fetch, exc, None, True)
        else:
            self._install_ok(plan, fetch, game)
        return False

    def _apply_fetched(self, gid: str, fetch: ArtFetch) -> None:
        def apply(res) -> None:
            appid, _name, art = res
            dest = Path(fetch.dest)
            target = self.cfg.art_dir / gid
            if not dest.exists() or dest.resolve() == target.resolve():
                self._apply_art(gid, appid, art)
                return

            def work() -> None:
                new_art = art
                try:
                    if target.exists():
                        safe_rmtree(target, self.cfg)
                    shutil.move(str(dest), str(target))
                    old, new = str(dest.resolve()), str(target.resolve())
                    new_art = type(art)(*(p.replace(old, new, 1) if p else p
                                          for p in (art.cover, art.hero, art.logo)))
                except Exception:
                    pass
                GLib.idle_add(self._apply_art, gid, appid, new_art)
            threading.Thread(target=work, daemon=True).start()
        fetch.on_done(apply)

    # ---- art ------------------------------------------------------------
    def _apply_art(self, gid, appid, art, force: bool = False) -> bool:
        """Store fetched art. A custom cover survives unless force (explicit refetch)."""
        def apply() -> None:
            game = self.lib.get(gid)
            if game and (art.cover or art.hero or art.logo):
                new = dataclasses.replace(art)
                if force:
                    if new.cover and is_custom_cover(game.art.cover):
                        remove_custom_cover(gid, self.cfg.art_dir)
                    new.hero = new.hero or game.art.hero
                    new.logo = new.logo or game.art.logo
                elif is_custom_cover(game.art.cover):
                    new.cover = game.art.cover
                game.art = new
                if game.steam_appid is None:
                    game.steam_appid = appid
                self.lib.update(game)
                self._write_desktop(game)
        self._mutate(apply)
        return False

    def _refetch_done(self, gid, appid, art) -> bool:
        self._refetching.discard(gid)
        if art is None or not art.cover:
            self.toast(_("Não achei capa"))
        else:
            self._apply_art(gid, appid, art, True)
        return False

    def refetch_cover(self, gid: str) -> None:
        game = self.lib.get(gid)
        if game is None or self._refuse_if_busy():
            return
        if gid in self._refetching:
            return
        self._refetching.add(gid)
        name, key = game.name, self.cfg.steamgriddb_key
        self.toast(_("Buscando capa…"))

        def work() -> None:
            appid = None
            try:
                appid, _n, art = fetch_art(name, self.cfg.art_dir / gid, sgdb_key=key)
            except Exception:
                art = None
            GLib.idle_add(self._refetch_done, gid, appid, art)
        threading.Thread(target=work, daemon=True).start()

    def change_cover(self, gid: str) -> None:
        if self._refuse_if_busy():
            return
        flt = Gtk.FileFilter(name=_("Imagens"))
        for ext in IMAGE_EXTS:
            flt.add_suffix(ext)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dlg = Gtk.FileDialog(title=_("Escolher capa"), filters=filters, default_filter=flt)

        def done(d, res) -> None:
            try:
                gfile = d.open_finish(res)
            except GLib.Error:
                return
            if gfile and gfile.get_path():
                self._set_cover(gid, Path(gfile.get_path()))
        dlg.open(self, None, done)

    def _set_cover(self, gid: str, src: Path) -> None:
        game = self.lib.get(gid)
        if game is None or self._refuse_if_busy():
            return
        try:
            dest = set_custom_cover(gid, src, self.cfg.art_dir)
        except ValueError as exc:
            self.toast(str(exc))
            return
        except OSError as exc:
            self.toast(_("Não foi possível trocar a capa: {error}").format(error=exc))
            return
        game.art.cover = str(dest.resolve())
        self._mutate(lambda: (self.lib.update(game), self._write_desktop(game)))

    # ---- uninstall / remove --------------------------------------------
    def ask_uninstall(self, gid: str) -> None:
        game = self.lib.get(gid)
        if game is None or self._refuse_if_busy():
            return
        if self._refuse_if_game_running(_("desinstalar")):
            return
        UninstallDialog(game, lambda delete_saves: self._do_uninstall(gid, delete_saves)).present(self)

    def _do_uninstall(self, gid: str, delete_saves: bool) -> None:
        if self._refuse_if_busy() or self._refuse_if_game_running(_("desinstalar")):
            return
        self._busy = True
        self._busy_label = _("Desinstalando… aguarde")
        self.shelf.fade_out(gid, lambda: self._uninstall_start(gid, delete_saves))

    def _uninstall_start(self, gid: str, delete_saves: bool) -> None:
        self.lib.remove(gid)  # in memory only; the worker owns the file
        self.refresh()

        def work() -> None:
            warnings: list[str] = []
            try:
                private = Library(self.cfg.library_file)
                private.load()
                game = private.get(gid)
                if game is not None:
                    own = self.bottles.for_game(game)  # its bottle: drive_c, program entry
                    warnings = uninstall(game, cfg=own.cfg, lib=private, bottles=own,
                                         delete_saves=delete_saves)
            except Exception as exc:
                warnings = [_("Falha ao desinstalar: {error}").format(error=exc)]
            GLib.idle_add(self._uninstall_done, warnings)
        threading.Thread(target=work, daemon=True).start()

    def _uninstall_done(self, warnings: list[str]) -> bool:
        self._reload_and_flush()
        for w in warnings:
            self.toast(w)
        return False

    def remove_failed(self, gid: str) -> None:
        game = self.lib.get(gid)
        if game is None or self._refuse_if_busy():
            return
        paths = []
        if game.install_dir and self.lib.overlapping(gid, game.install_dir) is None:
            paths.append((Path(game.install_dir), frozenset()))
        if game.staged_installer:
            paths.append((Path(game.staged_installer), {Path(game.staged_installer)}))
        paths.append((self.cfg.art_dir / gid, frozenset()))
        self._mutate(lambda: self.lib.remove(gid))

        def work() -> None:
            for p, staged in paths:
                self._rm_quiet(p, staged)
        threading.Thread(target=work, daemon=True).start()

    def _monitor_choices(self) -> list[tuple[int, str]]:
        """Monitors numbered the way Wine numbers them (RandR output order)."""
        import subprocess
        try:
            out = subprocess.run(["xrandr", "--query"], capture_output=True, text=True,
                                 timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        outputs = monitor.xrandr_outputs(out)
        return monitor.monitor_choices(outputs) if len(outputs) >= 2 else []

    def set_monitor(self, game_id: str, number: int) -> None:
        game = self.lib.get(game_id)
        if game is None:
            return
        value = number or None

        def apply() -> None:
            g = self.lib.get(game_id)
            if g:
                g.monitor = value
                self.lib.update(g)
        self._mutate(apply, refresh=False)
        label = dict(self.shelf.monitors).get(number, _("monitor automático"))
        self.toast(_("{name} vai abrir em: {monitor}").format(name=game.name, monitor=label))

    def _bottle_task(self, label: str | None) -> bool:
        """label: try to start a bottle task (False if another operation owns the window);
        None: the dialog's task ended. Only the task that set busy may clear it."""
        if label is None:
            if self._bottle_busy:
                self._bottle_busy = False
                self._flush()
                GLib.idle_add(self._kick_queue)  # queued installs waited for us
            return True
        if self._busy:
            self.toast(_("Aguarde a operação atual terminar"))
            return False
        self._busy, self._busy_label, self._bottle_busy = True, label, True
        self.refresh()
        return True

    def open_bottle_prefs(self) -> None:
        if self._busy or self.runner.running:
            self.toast(_("Feche os jogos e espere as tarefas terminarem para mexer na garrafa"))
            return
        BottleDialog(self.bottles, self.toast, self._bottle_task,
                     sync_dir=self.cfg.saves_sync_dir,
                     on_sync_dir=self._set_sync_dir,
                     sgdb_key=self.cfg.steamgriddb_key,
                     on_sgdb_key=self._set_sgdb_key,
                     check_updates=self.cfg.check_updates,
                     on_check_updates=self._set_check_updates,
                     steam_key=self.cfg.steam_api_key,
                     on_steam_key=self._set_steam_key).present(self)

    def _set_sgdb_key(self, key: str | None) -> bool:
        try:
            save_overrides(self.cfg.config_file, steamgriddb_key=key)
        except (OSError, ValueError):
            self.toast(_("Não deu para guardar a chave do SteamGridDB"))
            return False
        self.cfg = dataclasses.replace(self.cfg, steamgriddb_key=key)
        self.bottles.cfg = self.cfg
        return True

    def _set_steam_key(self, key: str | None) -> bool:
        try:
            save_overrides(self.cfg.config_file, steam_api_key=key)
        except (OSError, ValueError):
            self.toast(_("Não deu para guardar a chave da Steam"))
            return False
        self.cfg = dataclasses.replace(self.cfg, steam_api_key=key)
        self.bottles.cfg = self.cfg
        return True

    def _set_sync_dir(self, path: Path | None) -> None:
        try:
            save_overrides(self.cfg.config_file, saves_sync_dir=path)
        except (OSError, ValueError):
            self.toast(_("Não deu para guardar a pasta de backup"))
            return
        self.cfg = dataclasses.replace(self.cfg, saves_sync_dir=path)
        self.bottles.cfg = self.cfg

    # ---- save backups ---------------------------------------------------
    def _saves_run(self, work, ok_text, gid: str | None = None) -> None:
        if gid is not None:
            self._saves_busy.add(gid)

        def thread() -> None:
            try:
                text = ok_text(work())
            except SaveImportError as exc:
                log.exception("save import failed after backup")
                text = str(exc)
            except (ValueError, zipfile.BadZipFile) as exc:
                text = str(exc) or _("Não deu certo")
            except Exception:
                log.exception("save operation failed")
                text = _("Não deu certo. Seus saves não foram apagados.")
            GLib.idle_add(self._saves_done, gid, text)
        threading.Thread(target=thread, daemon=True).start()

    def _saves_done(self, gid: str | None, text: str) -> bool:
        self._saves_busy.discard(gid)
        self.toast(text)
        return False

    def saves_export(self, gid: str) -> None:
        game = self.lib.get(gid)
        if game is None:
            return
        dirs = saves.guess_save_dirs(game, self._cfg_for(game))
        if not dirs:
            self.toast(_("Nenhum save encontrado"))
            return
        dlg = Gtk.FileDialog(title=_("Exportar saves"),
                             initial_name=f"{game.id}-saves.zip")

        def done(d, res) -> None:
            try:
                gfile = d.save_finish(res)
            except GLib.Error:
                return
            if gfile and gfile.get_path():
                dest, cfg = Path(gfile.get_path()), self._cfg_for(game)
                self._saves_run(lambda: saves.export_zip(dirs, dest, cfg.drive_c, game),
                                lambda n: ngettext("Saves exportados ({n} arquivo)",
                                                 "Saves exportados ({n} arquivos)", n).format(n=n))
        dlg.save(self, None, done)

    def _import_blocked(self, gid: str, game) -> bool:
        if gid in self._saves_busy:
            self.toast(_("Aguarde a importação terminar"))
            return True
        if self.runner.is_running(gid) or game_process_running(game.exe_path, self._cfg_for(game)):
            self.toast(_("Feche o jogo antes de importar"))
            return True
        return self._refuse_if_busy()

    def _start_import(self, gid: str, game, src) -> None:
        if self._import_blocked(gid, game):
            return
        cfg = self._cfg_for(game)
        self._saves_run(
            lambda: saves.import_any(src, game, cfg, saves.backup_dir_for(game, cfg)),
            lambda r: _("Saves importados. Backup do anterior guardado."), gid)

    def _start_restore(self, gid: str, game, backup) -> None:
        if self._import_blocked(gid, game):
            return
        cfg = self._cfg_for(game)
        self._saves_run(lambda: saves.restore_backup(backup, game, cfg),
                        lambda r: _("Backup restaurado. O estado anterior ficou guardado."), gid)

    def saves_import(self, gid: str, folder: bool) -> None:
        game = self.lib.get(gid)
        if game is None or self._import_blocked(gid, game):
            return
        dlg = Gtk.FileDialog(title=_("Importar pasta de saves") if folder else _("Importar saves"))

        def done(d, res) -> None:
            try:
                if folder:
                    gfile = d.select_folder_finish(res)
                    paths = [gfile.get_path()] if gfile else []
                else:
                    files = d.open_multiple_finish(res)
                    paths = [files.get_item(i).get_path() for i in range(files.get_n_items())]
            except GLib.Error:
                return
            paths = [Path(p) for p in paths if p]
            if paths:
                self._start_import(gid, game, paths[0] if folder or len(paths) == 1 else paths)
        if folder:
            dlg.select_folder(self, None, done)
        else:
            dlg.open_multiple(self, None, done)

    def saves_restore(self, gid: str) -> None:
        game = self.lib.get(gid)
        if game is None or self._import_blocked(gid, game):
            return
        backups = saves.list_backups(game, self._cfg_for(game))
        if not backups:
            self.toast(_("Ainda não há backup deste jogo"))
            return
        drop = Gtk.DropDown(model=Gtk.StringList.new([saves.backup_label(p) for p in backups]))
        drop.set_selected(0)
        alert = Adw.AlertDialog(
            heading=_("Restaurar backup"),
            body=_("Escolha o backup. Os saves voltam exatamente ao estado dele. "
                   "Antes disso, o estado atual também é guardado em backup."))
        alert.set_extra_child(drop)
        alert.add_response("cancel", _("Cancelar"))
        alert.add_response("restore", _("Restaurar"))
        alert.set_default_response("cancel")
        alert.set_close_response("cancel")
        alert.connect("response", lambda _a, r: self._start_restore(
            gid, game, backups[drop.get_selected()]) if r == "restore" else None)
        alert.present(self)

    def _cfg_for(self, game):
        """Config pointing at the game's own bottle (its drive_c); the default when None."""
        return self.bottles.for_game(game).cfg if game is not None else self.cfg

    def open_properties(self, game_id: str) -> None:
        game = self.lib.get(game_id)
        if game is None:
            return
        if self.runner.is_running(game_id):
            self.toast(_("Feche o jogo para mudar as propriedades"))
            return
        if game.settings == GameSettings():  # never saved here: show what Bottles has
            entry = next((e for e in self.bottles.for_game(game).programs().values()
                          if isinstance(e, dict) and e.get("name") == game.program_name), None)
            if entry is not None:
                game = dataclasses.replace(game, settings=settings_from_program(entry))
        PropertiesDialog(
            game, lambda s: self._save_properties(game_id, s),
            on_invalid_env=lambda: self.toast(
                _("Variáveis de ambiente inválidas; mantive as anteriores."))).present(self)

    def _save_properties(self, game_id: str, settings) -> None:
        if self._busy:  # a worker owns the library file and maybe bottle.yml: wait for it
            self._deferred.append((lambda: self._apply_properties(game_id, settings), False))
            self.toast(_("Será aplicado quando terminar"))
            return
        self._apply_properties(game_id, settings)

    def _apply_properties(self, game_id: str, settings) -> None:
        game = self.lib.update_game(game_id, lambda g: setattr(g, "settings", settings))
        if game is None:
            return
        name, opts = game.program_name, program_options(settings)
        own = self.bottles.for_game(game)

        def work() -> None:
            try:
                ok = own.set_program_options(name, opts)
            except Exception:
                ok = False
            if not ok:
                GLib.idle_add(self.toast, _("Não deu para aplicar as propriedades no Bottles"))
        threading.Thread(target=work, daemon=True).start()

    # ---- first run: prepare Bottles and the games bottle ----------------
    def offer_setup(self) -> None:
        toast = Adw.Toast(title=_("Falta preparar o Bottles e a garrafa \"{bottle}\"").format(bottle=self.cfg.bottle),
                          button_label=_("Preparar"), timeout=0)
        toast.connect("button-clicked", lambda *_: self.run_setup())
        self.toasts.add_toast(toast)

    def run_setup(self) -> None:
        if self._busy:
            self.toast(_("Aguarde a operação atual terminar"))
            return
        self._busy, self._busy_label = True, _("Preparando o Bottles… aguarde")
        self.refresh()
        threading.Thread(target=self._setup_worker, daemon=True).start()

    def _setup_worker(self) -> None:
        import os
        import subprocess
        script = Path(__file__).resolve().parents[1] / "setup.sh"
        env = dict(os.environ, GAMEHUB_BOTTLE=self.cfg.bottle)
        try:
            r = subprocess.run(["bash", str(script), "--yes"], env=env, text=True,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=3600)
            ok = r.returncode == 0 and self.cfg.bottle_yml.is_file()
            lines = [ln.removeprefix("[erro]").strip()
                     for ln in (r.stderr or r.stdout).splitlines() if ln.strip()]
            detail = lines[0] if lines else _("erro desconhecido")
        except (OSError, subprocess.SubprocessError) as exc:
            ok, detail = False, str(exc)
        GLib.idle_add(self._setup_done, ok, detail)

    def _setup_done(self, ok: bool, detail: str) -> bool:
        self._busy, self._busy_label = False, ""
        self._reload_and_flush()
        if ok:
            self.toast(_("Tudo pronto! Arraste um jogo para cá para instalar."))
        else:
            self.toast(_("Não deu para preparar: {detail}").format(detail=detail))
            self.offer_setup()
        return False

    def _game_finished(self, game_id: str, result, error) -> None:
        if error:
            self.toast(_("Não foi possível iniciar o jogo: {error}").format(error=error))
            return
        game = self.lib.get(game_id)
        if result is not None and result.quick_exit and game is not None:
            toast = Adw.Toast(title=_("{name} fechou logo depois de abrir").format(name=game.name),
                              button_label=_("Ver diagnóstico"), timeout=10)
            toast.connect("button-clicked", lambda *_: self.open_diagnose(game_id))
            self.toasts.add_toast(toast)

    def _load_achievement_cards(self, games) -> None:
        """Card progress, debounced: a burst of refreshes reads the bottle once."""
        self._ach_games = [g for g in games if g.status == "ok"]
        if getattr(self, "_ach_timer", 0):
            return
        self._ach_timer = GLib.timeout_add(250, self._run_achievement_cards)

    def _run_achievement_cards(self) -> bool:
        self._ach_timer = 0
        ok = self._ach_games
        cfg = self.cfg
        self._ach_gen = gen = getattr(self, "_ach_gen", 0) + 1
        tried = self._ach_prefetched  # app ids whose Steam list we asked for this session

        def scan(games):
            found, ids = {}, set()
            for g in games:
                try:
                    if achievements.trackable(g, self._cfg_for(g), achievements.find_appid(g)):
                        ids.add(g.id)
                    got = achievements.progress(g, self._cfg_for(g))
                except Exception:
                    got = None
                if got is not None:
                    found[g.id] = got
            return found, ids

        def work() -> None:
            found, ids = scan(ok)
            GLib.idle_add(apply, found, ids)
            # games with an emulator but no total yet: ask Steam once per session
            fetched = False
            for g in ok:
                appid = achievements.find_appid(g)
                if g.id not in ids or appid is None or appid in tried:
                    continue
                if steamschema.cached(appid, cfg.achievements_dir):
                    continue
                tried.add(appid)
                infos = steamschema.fetch(appid, key=cfg.steam_api_key,
                                          fetch=steamschema.urlopen_get,
                                          cache_dir=cfg.achievements_dir)
                fetched = fetched or bool(infos)
            for g in ok:  # the hero shows the latest unlock's picture: make sure it is here
                p = found.get(g.id)
                if (p is not None and p.unlocked and p.last_icon is None
                        and g.id not in self._ach_icon_tried):
                    self._ach_icon_tried.add(g.id)
                    self._fetch_last_icon(g)
                    fetched = True
            if fetched:
                found, ids = scan(ok)
                GLib.idle_add(apply, found, ids)

        def apply(found, ids) -> bool:
            if gen == self._ach_gen:  # a newer rebuild superseded this one
                self._ach_found, self._ach_ids = found, ids
                self.shelf.set_achievements(
                    {gid: (p.unlocked, p.total) for gid, p in found.items()})
                self._hero_achievements()
            return False
        if ok:
            threading.Thread(target=work, daemon=True).start()
        return False

    def _fetch_last_icon(self, game) -> None:
        """Download the Steam icon of the most recent unlock (worker thread)."""
        cfg = self._cfg_for(game)
        appid = achievements.find_appid(game)
        if appid is None:
            return
        infos = achievements.schema(game, cfg, appid)
        rows = achievements.build_rows(infos, achievements.read_unlocks(game, cfg, appid))
        for r in rows[:1]:
            if r.unlocked and r.icon:
                steamschema.download_icon(r.icon, cfg.achievements_dir, steamschema.icon_fetch)

    def _hero_achievements(self) -> None:
        gid = self.selected
        if gid:
            self.hero.set_achievements(self._ach_found.get(gid), gid in self._ach_ids)

    def open_achievements(self, game_id: str) -> None:
        game = self.lib.get(game_id)
        if game is None:
            return
        cfg = self._cfg_for(game)
        appid = achievements.find_appid(game)
        dialog = AchievementsDialog(game.name, cfg.achievements_dir)
        dialog.present(self)

        def load(steam) -> tuple[list, tuple[int, int]]:
            infos = achievements.schema(game, cfg, appid, steam)
            unlocks = achievements.read_unlocks(game, cfg, appid) if appid else {}
            return achievements.build_rows(infos, unlocks), achievements.summary(infos, unlocks)

        def work() -> None:
            if appid is None:
                GLib.idle_add(show, [], None)
                return
            rows, counts = load(steamschema.cached(appid, cfg.achievements_dir))
            GLib.idle_add(show, rows, counts)
            infos = steamschema.fetch(appid, key=cfg.steam_api_key,
                                      fetch=steamschema.urlopen_get,
                                      cache_dir=cfg.achievements_dir)
            if not infos:
                return
            if dialog.closed:
                return
            rows, counts = load(infos)
            for r in rows:  # lazily fetch the icon each row actually shows
                if dialog.closed:
                    return
                if achievements.icon_file(achievements.row_icon_url(r), cfg.achievements_dir):
                    continue  # shipped with the game or already downloaded
                steamschema.download_icon(achievements.row_icon_url(r), cfg.achievements_dir,
                                          steamschema.icon_fetch)
            GLib.idle_add(show, rows, counts)
            GLib.idle_add(refresh_counts)

        def refresh_counts() -> bool:
            self._load_achievement_cards(self.lib.games())  # the schema may now give totals
            return False

        def show(rows, counts) -> bool:
            dialog.set_rows(rows, counts)
            return False
        threading.Thread(target=work, daemon=True).start()

    def open_diagnose(self, game_id: str) -> None:
        game = self.lib.get(game_id)
        if game is None:
            return

        def work() -> None:
            try:
                logs = diagnose.collect(game, self.cfg)
            except Exception:
                GLib.idle_add(self.toast, _("Não deu para ler os registros"))
                return
            GLib.idle_add(show, logs)

        def show(logs) -> bool:
            DiagnoseDialog(game.name, diagnose.hints([text for _l, text in logs]),
                           logs).present(self)
            return False
        threading.Thread(target=work, daemon=True).start()

    def _offer_force(self, game) -> None:
        toast = Adw.Toast(title=_("{name} já está aberto (ou travou)").format(name=game.name),
                          button_label=_("Forçar abrir"), timeout=8)
        toast.connect("button-clicked", lambda *_: self.force_play(game.id))
        self.toasts.add_toast(toast)

    def force_play(self, game_id: str) -> None:
        game = self.lib.get(game_id)
        if game is None:
            return
        if game_id in self._saves_busy:
            self.toast(_("Aguarde a importação terminar"))
            return
        if self._busy:
            self.toast(_("Aguarde a operação atual terminar para jogar"))
            return
        self.toast(_("Fechando os jogos abertos…"))
        self.runner.force_play(game)

    def play(self, game_id: str) -> None:
        game = self.lib.get(game_id)
        if game and game_id in self._saves_busy:
            self.toast(_("Aguarde a importação terminar"))
        elif game and self._busy:
            self.toast(_("Aguarde a operação atual terminar para jogar"))
        elif game:
            self.runner.play(game)

    def open_roulette(self) -> None:
        games = [g for g in self.lib.games() if g.status == "ok"]
        if not games:
            return
        if not hasattr(self, "_roulette_filters"):
            self._roulette_filters: dict[str, str] = {}  # kept while the app runs
        RouletteDialog(games, self._roulette_filters, on_play=self.play,
                       on_show=self.show_game).present(self)

    def show_game(self, gid: str) -> None:
        """Select a game and bring its card into view."""
        self.shelf.select(gid, emit=False)
        self.select(gid)
        self.shelf.scroll_to(gid)

    def pick_random(self) -> None:
        """Select a random installed game (one not already selected when possible)."""
        games = [g for g in self.lib.games() if g.status == "ok"]
        others = [g for g in games if g.id != self.selected] or games
        if others:
            self.show_game(random.choice(others).id)

    def _on_layout(self, action, value) -> None:
        action.set_state(value)
        try:
            self.lib.set_meta("layout", value.get_string())
        except (ValueError, OSError):
            pass  # applied for this session anyway
        self.refresh()

    def _apply_layout(self) -> None:
        """Move the hero and the cards into the arrangement of the chosen layout."""
        layout = self._layout_action.get_state().get_string()
        if self.couch.active:
            layout = "shelf"  # the pad walks a single row of big cards
        if layout == self._shown_layout:
            return
        self._shown_layout = layout
        for w in (self.hero, self.shelf):
            parent = w.get_parent()
            if parent is self._main_v:
                parent.remove(w)
            elif parent is self._main_h:
                if self._main_h.get_start_child() is w:
                    self._main_h.set_start_child(None)
                else:
                    self._main_h.set_end_child(None)
        self.shelf.layout = layout
        self.hero.set_banner(layout in ("grid", "compact"))
        if layout == "list":
            self._main_h.set_start_child(self.shelf)
            self._main_h.set_end_child(self.hero)
            self._main.set_visible_child_name("h")
        else:
            self._main_v.append(self.hero)
            self._main_v.append(self.shelf)
            self._main.set_visible_child_name("v")

    def _on_sort(self, action, value) -> None:
        action.set_state(value)
        try:
            self.lib.set_sort(value.get_string())
        except (ValueError, OSError):
            self.toast(_("Não foi possível salvar a ordem escolhida"))
        self.refresh()

    def _on_view(self, button, value) -> None:
        if button.get_active():
            self.view = value
            self.refresh()

    def _on_search_mode(self, bar, _pspec) -> None:
        if not bar.get_search_mode():
            self.search_entry.set_text("")  # never leave a hidden filter behind

    def _pad_allowed(self) -> bool:
        """Pad input drives the hub only while it is in front and no game is running:
        a running game reads the pad itself."""
        return self.is_active() and not self.runner.running and not self.runner.forcing

    def _f11(self, *_) -> bool:
        if self.get_visible_dialog() is None:
            self.couch.toggle()
        return True

    def _escape_couch(self, *_) -> bool:
        if not self.couch.active or self.get_visible_dialog() is not None:
            return False
        if self.search_bar.get_search_mode():  # first Escape closes the search
            self.search_bar.set_search_mode(False)
            return True
        self.couch.set_active(False)
        return True

    def _earned_in_hub(self, appid: int) -> dict:
        """Achievements Game Hub saw unlocked for this Steam appid (worker thread: reads files)."""
        games = [g for g in self.lib.games()
                 if (achievements.find_appid(g) or g.steam_appid) == appid] or [None]
        out: dict = {}
        for g in games:  # None: only the bottle's files (the game may be uninstalled)
            for name, u in achievements.read_unlocks(g, self._cfg_for(g), appid).items():
                out.setdefault(name, u.unlocked_at)
        return out

    def open_controller_test(self) -> None:
        ControllerDialog(self.gamepad, self.bottles, self.toast).present(self)

    def _on_type_to_search(self, _ctl, keyval, _code, state) -> bool:
        """Typing on the shelf starts a search; never while a dialog is open or a field has focus."""
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                    | Gdk.ModifierType.SUPER_MASK):
            return False
        if self.get_visible_dialog() is not None:
            return False
        if isinstance(self.get_focus(), (Gtk.Editable, Gtk.TextView)):
            return False
        ch = chr(Gdk.keyval_to_unicode(keyval)) if Gdk.keyval_to_unicode(keyval) else ""
        if not ch or not ch.isprintable() or ch.isspace():
            return False
        self.search_bar.set_search_mode(True)
        self.search_entry.set_text(self.search_entry.get_text() + ch)
        self.search_entry.grab_focus()
        self.search_entry.set_position(-1)
        return True

    def _deferred_note(self) -> None:
        if self._busy:
            self.toast(_("Será aplicado quando terminar"))

    def toggle_favorite(self, gid: str) -> None:
        # _mutate defers while a worker owns the file; update_game writes under the lock
        # so the launcher's concurrent playtime write is never lost
        def flip(g: Game) -> None:
            g.favorite = not g.favorite
        self._mutate(lambda: self.lib.update_game(gid, flip))
        self._deferred_note()

    def set_category(self, gid: str, category: str) -> None:
        def put(g: Game) -> None:
            g.category = category or None
        self._mutate(lambda: self.lib.update_game(gid, put))
        self._deferred_note()

    def select(self, game_id: str) -> None:
        self.selected = game_id
        self._update_hero()

    def refresh(self) -> None:
        games = self.lib.games(self.lib.sort)
        queued = self.queue.placeholders(self.cfg.bottle)
        if self.selected is None or self.lib.get(self.selected) is None:
            last = self.lib.last_played_game()
            ok = [g for g in games if g.status == "ok"]
            pick = last or (ok[0] if ok else None)
            self.selected = pick.id if pick else None
        shown = filtering.apply(games + queued, self.search_entry.get_text(), self.view)
        if not (games or queued):
            page = "empty"
        else:
            page = "main" if shown else "nofound"
        self.stack.set_visible_child_name(page)
        self.shelf.play_blocked = self._busy  # no playing while an install/uninstall runs
        self.hero.set_blocked(self._busy_label if self._busy else None)
        self._apply_layout()
        self.shelf.set_games(games + queued, self.selected, {g.id for g in shown})
        self._load_achievement_cards(games)
        known = [g.size_bytes for g in games if g.status == "ok" and g.size_bytes > 0]
        count = sum(1 for g in games if g.status == "ok")
        self.title_widget.set_subtitle(
            _("{games} · {size} no total").format(
                games=ngettext("{n} jogo", "{n} jogos", count).format(n=count),
                size=fmt.size(sum(known)))
            if count and known else "")
        self._update_hero()
        self._update_motion()

    def _update_motion(self) -> None:
        """No slow zoom while a game runs or the hub is in the background."""
        KenBurnsPicture.set_paused(bool(self.runner.running) or not self.is_active())

    def _update_hero(self) -> None:
        game = self.lib.get(self.selected) if self.selected else None
        if game is None:
            return
        shown = getattr(self, "_hero_key", None)
        key = (game.id, game.art.hero, game.art.logo, game.last_played, game.playtime_s,
               datetime.now().date(), art_mtime(game.art.hero), art_mtime(game.art.logo))
        last = self.lib.last_played_game()
        if key != shown:
            self._hero_key = key
            self.hero.show_game(game, bool(last and last.id == game.id),
                                self.runner.is_running(game.id),
                                fmt.summary(game.playtime_s, game.last_played, datetime.now()))
            self._hero_achievements()
        else:
            self.hero.set_running(self.runner.is_running(game.id))

    # ---- startup work -------------------------------------------------
    def start_background(self) -> None:
        self._busy = True  # the import worker owns the library file
        self._busy_label = _("Carregando…")
        threading.Thread(target=self._import_worker, daemon=True).start()

    def _import_worker(self) -> None:
        try:
            from gamehub.core.install import import_existing
        except ImportError:
            import_existing = None
        if import_existing:
            try:
                private = Library(self.cfg.library_file)
                private.load()
                import_existing(self.cfg, private, self.bottles)
            except Exception as exc:
                GLib.idle_add(self.toast, _("Falha ao importar jogos: {error}").format(error=exc))
        GLib.idle_add(self._after_import)

    def _after_import(self) -> bool:
        self._busy = False
        self._reload_and_flush()
        for g in self.lib.games():
            if g.status == "ok":
                self._write_desktop(g)  # keep shortcuts on the current launcher
        todo = [(g.id, g.name) for g in self.lib.games()
                if g.status == "ok" and g.art.cover is None]
        if todo:
            threading.Thread(target=self._art_worker, args=(todo,), daemon=True).start()
        if not getattr(self, "_perf_started", False):
            self._perf_started = True
            done = self.lib.meta.get("perf_applied_bottles")
            if isinstance(done, list):
                first = self.cfg.bottle not in done
            else:  # v0.2 library from before the per-bottle record
                first = not self.lib.meta.get("perf_applied")
                if not first:  # that flag was for the current bottle: record it once
                    self.lib.set_meta("perf_applied_bottles", [self.cfg.bottle])
            threading.Thread(target=self._perf_worker, args=(first,), daemon=True).start()
            if self.cfg.check_updates:
                GLib.timeout_add_seconds(5, self._start_update_check)
        self._restore_queue()
        return False

    def _start_update_check(self) -> bool:
        if self.cfg.check_updates:
            threading.Thread(target=self._update_worker, daemon=True).start()
        return False

    def _update_worker(self) -> None:
        try:
            now = datetime.now().astimezone()
            found = updates.check(__version__, updates.urlopen_get,
                                  last_check=self.lib.meta.get("update_check")
                                  if isinstance(self.lib.meta.get("update_check"), str) else None,
                                  now=now)
            if updates.due(self.lib.meta.get("update_check"), now):
                stamp = now.isoformat()  # only after an attempt; written on the UI thread
                GLib.idle_add(lambda: self.lib.set_meta("update_check", stamp) or False)
            if found:
                GLib.idle_add(self._offer_update, *found)
        except Exception:
            log.debug("update check failed", exc_info=True)

    def _offer_update(self, tag: str, url: str) -> bool:
        toast = Adw.Toast(title=_("Game Hub {version} disponível").format(version=tag.lstrip("vV")),
                          button_label=_("Baixar"), timeout=0)
        toast.connect("button-clicked",
                      lambda *_: Gtk.UriLauncher.new(url).launch(self, None, None, None))
        self.toasts.add_toast(toast)
        return False

    def _set_check_updates(self, on: bool) -> bool:
        try:
            save_overrides(self.cfg.config_file, check_updates=on)
        except (OSError, ValueError):
            self.toast(_("Não deu para guardar essa opção"))
            return False
        self.cfg = dataclasses.replace(self.cfg, check_updates=on)
        self.bottles.cfg = self.cfg
        return True

    def _perf_worker(self, first: bool = True) -> None:
        try:
            if not self.bottles.bottle_data():
                return  # unreadable or missing bottle.yml: try again next start
            changed = perf.apply(self.bottles, first=first)
        except Exception:
            return
        GLib.idle_add(self._perf_done, first, changed)

    def _perf_done(self, first: bool = True, changed: bool = True) -> bool:
        try:
            if first:  # the profile is applied once per bottle; later starts only fill gaps
                done = self.lib.meta.get("perf_applied_bottles")
                done = [b for b in done if isinstance(b, str)] if isinstance(done, list) else []
                if self.cfg.bottle not in done:
                    self.lib.set_meta("perf_applied_bottles", done + [self.cfg.bottle])
            if changed and not self.lib.meta.get("perf_applied"):
                self.lib.set_meta("perf_applied", True)
                self.toast(_("Garrafa ajustada para desempenho máximo"))
        except OSError:
            pass
        return False

    def _art_worker(self, todo) -> None:
        for gid, name in todo:
            try:
                appid, _steam_name, art = fetch_art(name, self.cfg.art_dir / gid,
                                                    sgdb_key=self.cfg.steamgriddb_key)
            except Exception:
                continue
            GLib.idle_add(self._apply_art, gid, appid, art)

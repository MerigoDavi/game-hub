from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from gamehub.core.art import fetch_art
from gamehub.core.library import Library
from gamehub.ui.hero import Hero
from gamehub.ui.runner import GameRunner
from gamehub.ui.shelf import Shelf


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, cfg, lib, bottles):
        super().__init__(application=app, title="Game Hub", default_width=1100, default_height=720)
        self.add_css_class("gamehub")
        self.cfg, self.lib, self.bottles = cfg, lib, bottles
        self.selected: str | None = None
        self.runner = GameRunner(lib, bottles, self.refresh, self.toast)

        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Adicionar jogo")
        add.connect("clicked", lambda *_: self.on_add())
        header.pack_start(add)
        menu = Gio.Menu()
        menu.append("Sobre", "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu))
        view.add_top_bar(header)

        self.hero = Hero()
        self.hero.connect("play-requested", lambda _w, gid: self.play(gid))
        self.shelf = Shelf()
        self.shelf.connect("select", lambda _w, gid: self.select(gid))
        self.shelf.connect("play-requested", lambda _w, gid: self.play(gid))
        self.shelf.connect("change-cover", lambda *_: self.soon())
        self.shelf.connect("uninstall", lambda *_: self.soon())
        self.shelf.connect("remove", lambda *_: self.soon())
        self.shelf.connect("add-requested", lambda *_: self.on_add())
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        main.append(self.hero)
        main.append(self.shelf)
        empty = Adw.StatusPage(title="Nenhum jogo ainda",
                               description="Arraste um jogo aqui ou clique em +",
                               icon_name="input-gaming-symbolic")
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(main, "main")
        self.stack.add_named(empty, "empty")
        self.toasts.set_child(self.stack)
        view.set_content(self.toasts)
        self.set_content(view)
        self.refresh()

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=text))

    def soon(self) -> None:
        self.toast("Em breve")

    def on_add(self) -> None:  # Task 11 wires this
        self.soon()

    def play(self, game_id: str) -> None:
        game = self.lib.get(game_id)
        if game:
            self.runner.play(game)

    def select(self, game_id: str) -> None:
        self.selected = game_id
        self._update_hero()

    def refresh(self) -> None:
        games = self.lib.games()
        if self.selected is None or self.lib.get(self.selected) is None:
            last = self.lib.last_played_game()
            ok = [g for g in games if g.status == "ok"]
            pick = last or (ok[0] if ok else None)
            self.selected = pick.id if pick else None
        self.stack.set_visible_child_name("main" if games else "empty")
        self.shelf.set_games(games, self.selected)
        self._update_hero()

    def _update_hero(self) -> None:
        game = self.lib.get(self.selected) if self.selected else None
        if game is None:
            return
        shown = getattr(self, "_hero_key", None)
        key = (game.id, game.art.hero, game.art.logo, game.last_played)
        last = self.lib.last_played_game()
        if key != shown:
            self._hero_key = key
            self.hero.show_game(game, bool(last and last.id == game.id),
                                self.runner.is_running(game.id))
        else:
            self.hero.set_running(self.runner.is_running(game.id))

    # ---- startup work -------------------------------------------------
    def start_background(self) -> None:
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
                GLib.idle_add(self.toast, f"Falha ao importar jogos: {exc}")
        GLib.idle_add(self._after_import)

    def _after_import(self) -> bool:
        self.lib.load()
        self.refresh()
        todo = [(g.id, g.name) for g in self.lib.games()
                if g.status == "ok" and g.art.cover is None]
        if todo:
            threading.Thread(target=self._art_worker, args=(todo,), daemon=True).start()
        return False

    def _art_worker(self, todo) -> None:
        for gid, name in todo:
            appid, _steam_name, art = fetch_art(name, self.cfg.art_dir / gid)
            GLib.idle_add(self._apply_art, gid, appid, art)

    def _apply_art(self, gid, appid, art) -> bool:
        game = self.lib.get(gid)
        if game and art.cover:
            game.art = art
            if game.steam_appid is None:
                game.steam_appid = appid
            self.lib.update(game)
            self.lib.save()
            self.refresh()
        return False

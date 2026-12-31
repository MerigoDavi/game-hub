from __future__ import annotations

import threading
from typing import Callable

from gi.repository import GLib

from gamehub.core.running import force_stop, game_process_running
from gamehub.core.session import SessionResult, play as _play
from gamehub.i18n import _


class GameRunner:
    """Launches games and tracks which ones are running."""

    def __init__(self, lib, bottles, on_change: Callable[[], None],
                 on_error: Callable[[str], None],
                 mutate: Callable[[Callable[[], None]], None] | None = None,
                 on_already_open: Callable[[object], None] | None = None,
                 on_finished: Callable[[str, SessionResult | None, str | None], None] | None = None):
        self.lib = lib
        self.bottles = bottles
        self.on_change = on_change
        self.on_error = on_error
        self.on_finished = on_finished or self._default_finished
        # mutate(fn): run fn then save the library (may be deferred by the window)
        self.mutate = mutate or (lambda fn: (fn(), self.lib.save()))
        self.running: set[str] = set()
        self.forcing = False
        self.on_already_open = on_already_open or (
            lambda game: on_error(_("{name} já está aberto.").format(name=game.name)))
        self._gen: dict[str, int] = {}  # launch generation per game, to ignore stale finishes

    def is_running(self, game_id: str) -> bool:
        return game_id in self.running

    def play(self, game) -> None:
        if self.forcing:
            return
        # A second copy of some games (e.g. Unity) hangs forever with no window, and a
        # hung first copy shows nothing: say so and offer "Forçar abrir".
        if game.id in self.running or game_process_running(game.exe_path, self.bottles.for_game(game).cfg):
            self.on_already_open(game)
            return
        self.running.add(game.id)
        gen = self._gen[game.id] = self._gen.get(game.id, 0) + 1
        self.on_change()
        threading.Thread(target=self._work,
                         args=(game, gen),
                         daemon=True).start()

    def force_play(self, game) -> None:
        """Close everything running in the bottle, then open only this game."""
        if self.forcing:
            return
        self.forcing = True
        self.on_change()

        def work() -> None:
            own = self.bottles.for_game(game)
            if own is not self.bottles:  # games in the default bottle must close too
                self.bottles.stop()
            ok = force_stop(own)
            GLib.idle_add(self._forced, game, ok)
        threading.Thread(target=work, daemon=True).start()

    def _forced(self, game, ok: bool) -> bool:
        self.forcing = False
        for gid in self.running:  # their runs were killed: ignore their late finishes
            self._gen[gid] = self._gen.get(gid, 0) + 1
        self.running.clear()
        if ok:
            self.play(game)
        else:
            self.on_error(_("Não foi possível fechar os jogos abertos."))
        self.on_change()
        return False

    def _work(self, game, gen: int) -> None:
        result = error = None
        try:
            result = _play(game, cfg=self.bottles.cfg, bottles=self.bottles)
        except Exception as exc:  # launch failure must not kill the UI
            error = str(exc)
        GLib.idle_add(self._finished, game.id, result, error, gen)

    def _default_finished(self, game_id: str, result: SessionResult | None,
                          error: str | None) -> None:
        if error:
            self.on_error(_("Não foi possível iniciar o jogo: {error}").format(error=error))

    def _finished(self, game_id: str, result: SessionResult | None, error: str | None,
                  gen: int = 0) -> bool:
        if gen != self._gen.get(game_id, 0):
            return False  # a run that "Forçar abrir" already killed
        self.running.discard(game_id)
        if result is not None:
            try:  # session.play already saved it: re-read that game from disk, never add
                self.lib.update_game(game_id, lambda g: None)
            except (ValueError, OSError):
                pass
        self.on_finished(game_id, result, error)
        self.on_change()
        return False

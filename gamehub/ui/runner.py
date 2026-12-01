from __future__ import annotations

import threading
from datetime import datetime
from typing import Callable

from gi.repository import GLib

from gamehub.core.monitor import launch_args
from gamehub.core.running import game_process_running


class GameRunner:
    """Launches games and tracks which ones are running."""

    def __init__(self, lib, bottles, on_change: Callable[[], None],
                 on_error: Callable[[str], None],
                 mutate: Callable[[Callable[[], None]], None] | None = None):
        self.lib = lib
        self.bottles = bottles
        self.on_change = on_change
        self.on_error = on_error
        # mutate(fn): run fn then save the library (may be deferred by the window)
        self.mutate = mutate or (lambda fn: (fn(), self.lib.save()))
        self.running: set[str] = set()

    def is_running(self, game_id: str) -> bool:
        return game_id in self.running

    def play(self, game) -> None:
        if game.id in self.running:
            return
        # A second copy of some games (e.g. Unity) hangs forever with no window.
        if game_process_running(game.exe_path, self.bottles.cfg):
            self.on_error(f"{game.name} já está aberto.")
            return
        self.running.add(game.id)
        self.on_change()
        threading.Thread(target=self._work, args=(game.id, game.program_name, launch_args(game)),
                         daemon=True).start()

    def _work(self, game_id: str, program: str, extra_args: list[str]) -> None:
        error = None
        try:
            self.bottles.launch(program, extra_args).wait()
        except Exception as exc:  # launch failure must not kill the UI
            error = str(exc)
        GLib.idle_add(self._finished, game_id, error)

    def _finished(self, game_id: str, error: str | None) -> bool:
        self.running.discard(game_id)
        if error:
            self.on_error(f"Não foi possível iniciar o jogo: {error}")
        else:
            when = datetime.now()
            self.mutate(lambda: self.lib.get(game_id) and self.lib.mark_played(game_id, when))
        self.on_change()
        return False

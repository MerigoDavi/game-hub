from __future__ import annotations

import threading
from datetime import datetime
from typing import Callable

from gi.repository import GLib


class GameRunner:
    """Launches games and tracks which ones are running."""

    def __init__(self, lib, bottles, on_change: Callable[[], None],
                 on_error: Callable[[str], None]):
        self.lib = lib
        self.bottles = bottles
        self.on_change = on_change
        self.on_error = on_error
        self.running: set[str] = set()

    def is_running(self, game_id: str) -> bool:
        return game_id in self.running

    def play(self, game) -> None:
        if game.id in self.running:
            return
        self.running.add(game.id)
        self.on_change()
        threading.Thread(target=self._work, args=(game.id, game.program_name), daemon=True).start()

    def _work(self, game_id: str, program: str) -> None:
        error = None
        try:
            self.bottles.launch(program).wait()
        except Exception as exc:  # launch failure must not kill the UI
            error = str(exc)
        GLib.idle_add(self._finished, game_id, error)

    def _finished(self, game_id: str, error: str | None) -> bool:
        self.running.discard(game_id)
        if error:
            self.on_error(f"Não foi possível iniciar o jogo: {error}")
        elif self.lib.get(game_id):
            self.lib.mark_played(game_id, datetime.now())
            self.lib.save()
        self.on_change()
        return False

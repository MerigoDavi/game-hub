"""One game session: spawn, hold the performance profile, wait, record playtime."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from gamehub.config import Config
from gamehub.core.bottles import Bottles
from gamehub.core.library import Game, Library
from gamehub.core.monitor import launch_args
from gamehub.core.power import PowerHold
from gamehub.core import achievements, saves

QUICK_EXIT_SECONDS = 15


@dataclass
class SessionResult:
    seconds: int
    returncode: int
    quick_exit: bool


def _for_game(bottles, game: Game):
    for_game = getattr(bottles, "for_game", None)
    return for_game(game) if for_game else bottles


def launch_argv(game: Game, bottles: Bottles) -> list[str]:
    return _for_game(bottles, game).run_argv(game.program_name, launch_args(game),
                            offline=game.settings.offline)


def play(game: Game, *, cfg: Config, bottles: Bottles,
         popen: Callable[[list[str], str], object] | None = None,
         clock: Callable[[], float] = time.monotonic,
         now: Callable[[], datetime] = datetime.now,
         power: Callable[[], object] = PowerHold,
         notify: Callable[..., None] | None = None,
         watch_interval: float = 5.0) -> SessionResult:
    bottles = _for_game(bottles, game)
    cfg = bottles.cfg if isinstance(bottles, Bottles) else cfg  # the game's bottle: its drive_c
    spawn = popen or bottles._spawn
    start = clock()
    stop, watcher_thread = threading.Event(), None
    try:  # achievements are a bonus: nothing here may break the launch
        if achievements.find_appid(game) is not None:
            watcher = achievements.Watcher(game, cfg, notify=notify)
            watcher.seed()
            watcher_thread = threading.Thread(
                target=watcher.run, args=(stop, watch_interval), daemon=True)
            watcher_thread.start()
    except Exception:
        watcher_thread = None
    try:
        with power():
            proc = spawn(launch_argv(game, bottles), game.program_name)
            returncode = proc.wait()
    finally:
        stop.set()
        if watcher_thread is not None:
            watcher_thread.join(timeout=10)
    seconds = max(0, int(clock() - start))
    try:
        Library(cfg.library_file).add_playtime(game.id, seconds, now())
    except (ValueError, TypeError, AttributeError, OSError):
        pass  # corrupt/unwritable library: the game still ran, skip recording
    if seconds >= QUICK_EXIT_SECONDS:  # a crash-on-start must not rotate good backups out
        try:
            saves.sync(game, cfg)
        except Exception:
            pass  # a backup problem must never break the launch path
    return SessionResult(seconds, returncode or 0, seconds < QUICK_EXIT_SECONDS)

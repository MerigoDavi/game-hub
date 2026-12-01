"""Launch one library game from a GNOME shortcut, refusing to start a second copy.

Usage: python3 -m gamehub.launch <game_id>
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Callable

from gamehub.config import Config, load_config
from gamehub.core.bottles import Bottles
from gamehub.core.library import Library
from gamehub.core.monitor import launch_args
from gamehub.core.running import game_process_running


def _notify(message: str) -> None:
    try:
        subprocess.run(["notify-send", "--app-name=Game Hub", "Game Hub", message],
                       check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        print(message, file=sys.stderr)


def main(argv: list[str], *, cfg: Config | None = None,
         is_running: Callable[[str, Config], bool] = game_process_running,
         execvp: Callable[[str, list[str]], object] = os.execvp,
         notify: Callable[[str], None] = _notify) -> int:
    if len(argv) != 1:
        print("uso: python3 -m gamehub.launch <id-do-jogo>", file=sys.stderr)
        return 2
    cfg = cfg or load_config(os.environ.get("GAMEHUB_HOME") or None)
    lib = Library(cfg.library_file)
    try:
        lib.load()
    except (ValueError, TypeError, AttributeError):
        notify("A biblioteca do Game Hub está corrompida. Abra o Game Hub para recriá-la.")
        return 1
    game = lib.get(argv[0])
    if game is None:
        notify("Jogo não encontrado na biblioteca do Game Hub.")
        return 1
    if is_running(game.exe_path, cfg):
        notify(f"{game.name} já está aberto.")
        return 0
    cmd = Bottles(cfg).run_argv(game.program_name, launch_args(game))
    execvp(cmd[0], cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

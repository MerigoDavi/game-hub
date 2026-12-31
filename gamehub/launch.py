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
from gamehub.core.running import force_stop, game_process_running
from gamehub.core.session import play as _play
from gamehub.i18n import _


def _notify(message: str) -> None:
    try:
        subprocess.run(["notify-send", "--app-name=Game Hub", "--", "Game Hub", message],
                       check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        print(message, file=sys.stderr)


def _ask_force(message: str) -> bool:
    """Notification with a "force open" button; True if the user clicks it."""
    try:
        out = subprocess.run(
            ["notify-send", "--app-name=Game Hub", "--wait", "--expire-time=15000",
             "--action=force=" + _("Forçar abrir"), "--", "Game Hub", message],
            capture_output=True, text=True, check=False, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return out.strip() == "force"


def main(argv: list[str], *, cfg: Config | None = None,
         is_running: Callable[[str, Config], bool] = game_process_running,
         play: Callable[..., object] = _play,
         notify: Callable[[str], None] = _notify,
         ask_force: Callable[[str], bool] = _ask_force,
         force: Callable[[Bottles], bool] = force_stop) -> int:
    if len(argv) != 1:
        print("uso: python3 -m gamehub.launch <id-do-jogo>", file=sys.stderr)
        return 2
    cfg = cfg or load_config(os.environ.get("GAMEHUB_HOME") or None)
    lib = Library(cfg.library_file)
    try:
        lib.load()
    except (ValueError, TypeError, AttributeError):
        notify(_("A biblioteca do Game Hub está corrompida. Abra o Game Hub para recriá-la."))
        return 1
    game = lib.get(argv[0])
    if game is None:
        notify(_("Jogo não encontrado na biblioteca do Game Hub."))
        return 1
    game_bottles = Bottles(cfg).for_game(game)
    if is_running(game.exe_path, game_bottles.cfg):
        # offer "Forçar abrir": a hung copy shows no window at all
        if not ask_force(_("{name} já está aberto. Se travou, use Forçar abrir: "
                          "fecha tudo o que estiver rodando e abre só ele.").format(name=game.name)):
            return 0
        if not force(game_bottles):
            notify(_("Não foi possível fechar os jogos abertos."))
            return 1
    try:
        result = play(game, cfg=cfg, bottles=Bottles(cfg))
    except Exception:
        notify(_("Não foi possível abrir {name}.").format(name=game.name))
        return 1
    if result.quick_exit:
        notify(_("{name} fechou logo depois de abrir. "
                 "Abra o Game Hub para ver o diagnóstico.").format(name=game.name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

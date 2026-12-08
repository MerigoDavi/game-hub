"""Per-game monitor choice. Only Unity games accept a monitor on the command line."""
from __future__ import annotations

from pathlib import Path

from gamehub.core.library import Game
from gamehub.i18n import _


def is_unity(game: Game) -> bool:
    for folder in {Path(game.install_dir), Path(game.exe_path).parent}:
        if (folder / "UnityPlayer.dll").is_file():
            return True
    return False


def launch_args(game: Game) -> list[str]:
    """Unity args that open the game borderless-fullscreen on `game.monitor` (1-based)."""
    if not game.monitor or not is_unity(game):
        return []
    return ["-monitor", str(game.monitor), "-screen-fullscreen", "1",
            "-window-mode", "borderless"]


_LAPTOP_PREFIXES = ("eDP", "LVDS", "DSI")


def xrandr_outputs(xrandr_query: str) -> list[str]:
    """Connected outputs in `xrandr --query` order — the order Wine numbers monitors in."""
    import re
    return re.findall(r"^(\S+) connected\b", xrandr_query, re.M)


def monitor_choices(connectors: list[str]) -> list[tuple[int, str]]:
    """(unity_monitor_number, label), numbered in the given (Wine/RandR) order."""
    out = []
    for i, c in enumerate(connectors, start=1):
        kind = _("Tela do notebook") if c.startswith(_LAPTOP_PREFIXES) else _("Monitor externo")
        out.append((i, _("{kind} ({connector})").format(kind=kind, connector=c)))
    return out

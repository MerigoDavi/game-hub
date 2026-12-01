"""Per-game monitor choice. Only Unity games accept a monitor on the command line."""
from __future__ import annotations

from pathlib import Path

from gamehub.core.library import Game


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


def primary_connector(monitors_xml: str, connectors: list[str]) -> str | None:
    """Primary connector from GNOME's monitors.xml, using the configuration whose
    monitors match the ones currently connected."""
    import re
    for conf in re.findall(r"<configuration>(.*?)</configuration>", monitors_xml, re.S):
        found = re.findall(r"<connector>(.*?)</connector>", conf)
        if sorted(found) != sorted(connectors):
            continue
        for lm in re.findall(r"<logicalmonitor>(.*?)</logicalmonitor>", conf, re.S):
            if "<primary>yes</primary>" in lm:
                m = re.search(r"<connector>(.*?)</connector>", lm)
                return m.group(1) if m else None
    return None


def monitor_choices(connectors: list[str], primary: str | None) -> list[tuple[int, str]]:
    """(unity_monitor_number, label) with the primary monitor first, as Wine numbers them."""
    ordered = sorted(connectors, key=lambda c: c != primary)
    out = []
    for i, c in enumerate(ordered, start=1):
        kind = "Tela do notebook" if c.startswith(_LAPTOP_PREFIXES) else "Monitor externo"
        out.append((i, f"{kind} ({c})"))
    return out

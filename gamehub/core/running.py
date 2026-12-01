"""Detect whether a game's own Windows process is already running in the bottle.

Some games (e.g. Unity titles) hang forever with no window when a second copy is
started while the first is alive, so launches must check this first.
"""
from __future__ import annotations

from pathlib import Path, PureWindowsPath

from gamehub.config import Config


def _win_path(exe_path: str | Path, cfg: Config) -> str | None:
    try:
        rel = Path(exe_path).relative_to(cfg.drive_c)
    except ValueError:
        return None
    return str(PureWindowsPath("C:\\", *rel.parts))


def game_process_running(exe_path: str | Path, cfg: Config, proc_root: Path = Path("/proc")) -> bool:
    """True if a process whose executable (argv[0]) is this game's exe is alive."""
    target = _win_path(exe_path, cfg)
    if target is None:
        return False
    target = target.casefold()
    try:
        entries = list(Path(proc_root).iterdir())
    except OSError:
        return False
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue  # process exited or not readable
        argv0 = raw.split(b"\0", 1)[0].decode("utf-8", "replace")
        if argv0.casefold() == target:
            return True
    return False

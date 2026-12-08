"""Disk usage: how much an install needs, how much is free."""
from __future__ import annotations

import shutil
from pathlib import Path

from gamehub.core.detect import Source, is_generic_dir
from gamehub.core.install import _dir_size, installer_items, portable_items

INSTALLER_FACTOR = 2.5  # repacks expand when installed


def _size_of(p: Path) -> int:
    try:
        if p.is_dir():
            return _dir_size(p)
        if p.is_file() and not p.is_symlink():
            return p.stat().st_size
    except OSError:
        pass
    return 0


def needed_bytes(source: Source, home: Path | None = None) -> int:
    """Estimated space the install takes. Never raises; 0 if it cannot be sized."""
    try:
        root = Path(source.root).resolve()
        home = Path.home() if home is None else Path(home)
        if source.kind == "installer":
            if source.exe is not None and is_generic_dir(root, home.resolve()):
                base = sum(_size_of(f) for f in installer_items(source, root))
            else:
                base = _dir_size(root)
            return int(base * INSTALLER_FACTOR)
        if is_generic_dir(root, home.resolve()) and source.exe is not None:
            return sum(_size_of(f) for f in portable_items(source, root))
        return _dir_size(root)
    except (OSError, ValueError):
        return 0


def free_bytes(path: Path) -> int:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return 0


def check(source: Source, target_dir: Path, home: Path | None = None) -> tuple[bool, int, int]:
    """(ok, needed, free). ok is True when it fits or could not be sized."""
    need = needed_bytes(source, home)
    free = free_bytes(target_dir)
    return need <= free, need, free

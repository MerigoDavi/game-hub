from __future__ import annotations

import shutil
from pathlib import Path

from gamehub.config import Config


class UnsafeDelete(Exception):
    """Raised when a delete target is outside the closed allow-list."""


def _inside(path: Path, root: Path) -> bool:
    """True if path is strictly inside root."""
    return path != root and path.is_relative_to(root)


def _allowed_in_drive_c(real: Path, drive_c: Path, allow_save_dir: bool) -> bool:
    if not _inside(real, drive_c):
        return False
    parts = real.relative_to(drive_c).parts
    if len(parts) < 2:
        return False
    top = parts[0].lower()
    if top == "windows":
        return False
    if top == "users":
        # users/<user>/AppData/LocalLow/<company>/<product>[/...]
        return (
            allow_save_dir
            and len(parts) >= 6
            and parts[2].lower() == "appdata"
            and parts[3].lower() == "locallow"
        )
    return True


def _own_path(p: Path) -> Path:
    """Where p itself lives: a symlink is not followed, only its parent is resolved."""
    p = Path(p)
    if p.is_symlink():
        return p.parent.resolve() / p.name
    return p.resolve()


def safe_rmtree(
    path: Path,
    cfg: Config,
    *,
    allow_save_dir: bool = False,
    staged: set[Path] | frozenset[Path] = frozenset(),
) -> None:
    path = Path(path)
    is_link = path.is_symlink()
    real = _own_path(path)  # never follow a symlink: judge (and delete) the link itself
    drive_c = cfg.drive_c.resolve()
    data_dir = cfg.data_dir.resolve()
    installers = cfg.installers_dir.resolve()

    if real.is_relative_to(drive_c / "windows"):
        raise UnsafeDelete(f"refusing to delete {path} (inside windows/)")

    allowed = (
        _allowed_in_drive_c(real, drive_c, allow_save_dir)
        or _inside(real, data_dir)
        or (
            any(real == _own_path(Path(s)) for s in staged)
            and _inside(real, installers)
        )
    )
    if not allowed:
        raise UnsafeDelete(f"refusing to delete {path} (resolves to {real})")

    if is_link:
        real.unlink()
        return
    if not real.exists():
        return
    if real.is_dir():
        shutil.rmtree(real)
    else:
        real.unlink()

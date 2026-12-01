from __future__ import annotations

import subprocess
from pathlib import Path

from gamehub.core.library import Game

LEGACY_DESKTOP = ("obra-dinn.desktop", "am-i-nima.desktop")


def _entry_path(game_id: str, apps_dir: Path) -> Path:
    return Path(apps_dir) / f"gamehub-{game_id}.desktop"


def _one_line(s: str) -> str:
    return " ".join(s.splitlines()) if s else s


def _update_db(apps_dir: Path) -> None:
    try:
        subprocess.run(
            ["update-desktop-database", str(apps_dir)],
            check=False,
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def write_entry(game: Game, exec_line: str, icon: str | None, apps_dir: Path) -> Path:
    apps_dir = Path(apps_dir)
    apps_dir.mkdir(parents=True, exist_ok=True)
    # Bottles.desktop_exec() returns "Exec=..."; accept either form.
    cmd = _one_line(exec_line)
    if cmd.startswith("Exec="):
        cmd = cmd[len("Exec="):]
    content = "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={_one_line(game.name)}",
            f"Exec={cmd}",
            f"Icon={_one_line(icon) if icon else 'applications-games'}",
            "Categories=Game;",
            f"X-GameHub-Id={_one_line(game.id)}",
            "",
        ]
    )
    path = _entry_path(game.id, apps_dir)
    path.write_text(content, encoding="utf-8")
    _update_db(apps_dir)
    return path


def remove_entry(game_id: str, apps_dir: Path) -> None:
    path = _entry_path(game_id, apps_dir)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return
    if f"X-GameHub-Id={game_id}" in lines:
        path.unlink(missing_ok=True)
        _update_db(Path(apps_dir))


def remove_legacy(apps_dir: Path) -> list[str]:
    removed = []
    for name in LEGACY_DESKTOP:
        p = Path(apps_dir) / name
        if p.is_file() or p.is_symlink():
            p.unlink()
            removed.append(name)
    return removed

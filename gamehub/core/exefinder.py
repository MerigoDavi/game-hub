"""Find the main game executable inside an install folder."""

from __future__ import annotations

import difflib
import fnmatch
from pathlib import Path

MAX_DEPTH = 5
MAX_TIED = 4
TIE_MARGIN = 2.0

IGNORED = [
    "unins*",
    "UnityCrashHandler*",
    "*setup*",
    "*redist*",
    "vcredist*",
    "dxsetup*",
    "*crash*",
]


def _is_unreal_shipping(path: Path) -> bool:
    name = path.name.lower()
    return (
        name.endswith(("-win64-shipping.exe", "-win32-shipping.exe"))
        and path.parent.name.lower() in ("win64", "win32")
        and path.parent.parent.name.lower() == "binaries"
    )


def _normalize(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _is_ignored(name: str) -> bool:
    lowered = name.lower()
    return any(fnmatch.fnmatch(lowered, pattern.lower()) for pattern in IGNORED)


def _candidates(folder: Path) -> list[Path]:
    found = []
    for path in folder.rglob("*"):
        if not path.is_file() or path.suffix.lower() != ".exe":
            continue
        depth = len(path.relative_to(folder).parent.parts)
        if depth > MAX_DEPTH or _is_ignored(path.name):
            continue
        found.append(path)
    return found


def rank_exes(folder: Path, game_name: str) -> list[tuple[Path, float]]:
    """Return candidate .exe files under folder with scores, best first."""
    candidates = _candidates(folder)
    if not candidates:
        return []

    sizes = {path: path.stat().st_size for path in candidates}
    largest = max(sizes.values())
    game = _normalize(game_name)

    scored = []
    for path in candidates:
        score = 0.0
        stem = path.stem
        if (path.parent / f"{stem}_Data").is_dir():
            score += 5
        if _is_unreal_shipping(path):
            score += 5
        elif path.parent == folder and (folder / "Engine").is_dir():
            score += 7  # Unreal launcher stub next to Engine/: it wins over the shipping exe
        ratio = difflib.SequenceMatcher(None, _normalize(stem), game).ratio()
        score += ratio * 4
        if sizes[path] == largest:
            score += 1
        score -= len(path.relative_to(folder).parent.parts)
        scored.append((path, score))

    scored.sort(key=lambda item: (-item[1], str(item[0])))
    return scored


def pick_exe(folder: Path, game_name: str,
             only: set[Path] | None = None) -> Path | list[Path] | None:
    """Pick the main exe: a single Path when clear, a list of top candidates when tied, None if none.

    `only` restricts the choice to those files (e.g. the exes an installer just created)."""
    ranked = rank_exes(folder, game_name)
    if only is not None:
        ranked = [(p, s) for p, s in ranked if p in only]
    if not ranked:
        return None
    if len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= TIE_MARGIN:
        return ranked[0][0]
    return [path for path, _ in ranked[:MAX_TIED]]

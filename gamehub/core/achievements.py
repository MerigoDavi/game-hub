"""Steam-style achievements, read-only: what the game's emulator wrote under the bottle.

Nothing here ever writes to an achievements file: they are only opened for reading."""
from __future__ import annotations

import configparser
import json
import logging
import re
import subprocess
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from gamehub.config import Config
from gamehub.core import steamschema
from gamehub.core.steamschema import AchievementInfo
from gamehub.core.library import Game, Library

log = logging.getLogger(__name__)

MAX_FILE = 2 * 1024 * 1024
SECRET = "Conquista secreta"
TITLE = "Conquista desbloqueada"


@dataclass
class Unlock:
    api_name: str
    unlocked_at: datetime | None


@dataclass
class Row:
    api_name: str
    name: str
    description: str
    unlocked: bool
    unlocked_at: datetime | None
    percent: float | None
    icon: str
    icon_gray: str


def _first_int(path: Path) -> int | None:
    try:
        with open(path, "r", errors="replace") as fh:
            m = re.search(r"\d+", fh.read(64))
    except OSError:
        return None
    return int(m.group()) if m else None


def find_appid(game: Game) -> int | None:
    if game.steam_appid:
        return game.steam_appid
    folder = Path(game.exe_path).parent
    for p in (folder / "steam_appid.txt", folder / "steam_settings" / "steam_appid.txt"):
        appid = _first_int(p)
        if appid:
            return appid
    return None


def _time(value) -> datetime | None:
    try:
        n = int(value)
        return datetime.fromtimestamp(n) if n > 0 else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _read_text(path: Path) -> str | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_FILE:
            return None
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _parse_goldberg(text: str) -> dict[str, datetime | None]:
    data = json.loads(text)
    out: dict[str, datetime | None] = {}
    if not isinstance(data, dict):
        raise ValueError("not an object")
    for name, info in data.items():
        if isinstance(info, dict) and info.get("earned") is True:
            out[str(name)] = _time(info.get("earned_time"))
    return out


def _parse_ini(text: str) -> dict[str, datetime | None]:
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.read_string(text)
    out: dict[str, datetime | None] = {}
    for section in cp.sections():
        if section == "SteamAchievements":
            continue
        if cp.get(section, "achieved", fallback="0").strip().lower() in ("1", "true"):
            out[section] = _time(cp.get(section, "unlocktime", fallback="0").strip())
    return out


def _sources(drive_c: Path, appid: int):
    users = drive_c / "users"
    for pattern, parse in (
        (f"*/AppData/Roaming/Goldberg SteamEmu Saves/{appid}/achievements.json", _parse_goldberg),
        (f"*/AppData/Roaming/GSE Saves/{appid}/achievements.json", _parse_goldberg),
        (f"Public/Documents/Steam/CODEX/{appid}/achievements.ini", _parse_ini),
        (f"Public/Documents/Steam/RUNE/{appid}/achievements.ini", _parse_ini),
        (f"*/AppData/Roaming/Steam/CODEX/{appid}/achievements.ini", _parse_ini),
    ):
        try:
            paths = sorted(users.glob(pattern))
        except OSError:
            continue
        for path in paths:
            yield path, parse


def read_unlocks(game: Game, cfg: Config, appid: int) -> dict[str, Unlock]:
    found: dict[str, Unlock] = {}
    for path, parse in _sources(cfg.drive_c, appid):
        text = _read_text(path)
        if text is None:
            continue
        try:
            items = parse(text)
        except Exception:
            log.debug("achievement file skipped: %s", path)
            continue
        for api_name, when in items.items():
            old = found.get(api_name)
            if old is None or (when is not None and (old.unlocked_at is None or when > old.unlocked_at)):
                found[api_name] = Unlock(api_name, when)
    return found


def new_unlocks(unlocks: dict[str, Unlock], seen: list[str]) -> list[str]:
    known = set(seen)
    fresh = [u for u in unlocks.values() if u.api_name not in known]
    fresh.sort(key=lambda u: (u.unlocked_at or datetime.min, u.api_name))
    return [u.api_name for u in fresh]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _match(infos: list[AchievementInfo], unlocks: dict[str, Unlock]) -> dict[int, Unlock]:
    """index in infos -> its unlock. By api name, else by normalized display name."""
    by_norm = {_norm(k): u for k, u in unlocks.items()}
    out: dict[int, Unlock] = {}
    for i, info in enumerate(infos):
        u = unlocks.get(info.api_name) if info.api_name else None
        if u is None:
            u = by_norm.get(_norm(info.api_name or info.name))
        if u is not None:
            out[i] = u
    return out


def summary(infos: list[AchievementInfo], unlocks: dict[str, Unlock]) -> tuple[int, int]:
    matched = len(_match(infos, unlocks))
    if infos and all(i.api_name for i in infos):
        return matched, len(infos)
    # keyless schema has no api names: the emulator's own count is the honest one
    return (max(matched, min(len(unlocks), len(infos))) if infos else len(unlocks)), len(infos)


def pretty(api_name: str) -> str:
    text = re.sub(r"^(ach(ievement)?)[_\-\s]+", "", api_name, flags=re.I)
    text = re.sub(r"[_\-]+", " ", text).strip().lower()
    return text.capitalize() if text else api_name


def build_rows(infos: list[AchievementInfo], unlocks: dict[str, Unlock]) -> list[Row]:
    rows: list[Row] = []
    if not infos:
        for u in unlocks.values():
            rows.append(Row(u.api_name, pretty(u.api_name), "", True, u.unlocked_at,
                            None, "", ""))
    else:
        matched = _match(infos, unlocks)
        for i, info in enumerate(infos):
            u = matched.get(i)
            desc = info.description
            if info.hidden and u is None:
                desc = SECRET
            rows.append(Row(info.api_name, info.name or pretty(info.api_name), desc,
                            u is not None, u.unlocked_at if u else None, info.percent,
                            info.icon, info.icon_gray))
    rows.sort(key=lambda r: (
        not r.unlocked,
        -(r.unlocked_at.timestamp() if r.unlocked and r.unlocked_at else 0),
        -(r.percent if r.percent is not None else -1),
        r.name.lower()))
    return rows


def card_summary(game: Game, cfg: Config) -> tuple[int, int] | None:
    """(unlocked, total) from the cached schema and the emulator files, no network."""
    appid = find_appid(game)
    if appid is None:
        return None
    infos = steamschema.cached(appid, cfg.achievements_dir)
    unlocked, total = summary(infos, read_unlocks(game, cfg, appid))
    return (unlocked, total) if (total > 0 or unlocked > 0) else None


def _notify(title: str, body: str, icon: Path | None) -> None:
    argv = ["notify-send", "--app-name=Game Hub"]
    if icon is not None:
        argv += ["-i", str(icon)]
    try:
        subprocess.run(argv + [title, body], check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


class Watcher:
    """Polls the emulator files while a game runs and notifies each new unlock once."""

    def __init__(self, game: Game, cfg: Config, *,
                 read: Callable[[], dict[str, Unlock]] | None = None,
                 notify: Callable[[str, str, Path | None], None] | None = None):
        self.game, self.cfg = game, cfg
        appid = find_appid(game)
        self.appid = appid
        self._read = read or (lambda: read_unlocks(game, cfg, appid))
        self._notify = notify or _notify
        self.seen: set[str] = set(game.achievements_seen)

    def _save(self, names: list[str]) -> None:
        def add(g: Game) -> None:
            for n in names:
                if n not in g.achievements_seen:
                    g.achievements_seen.append(n)
        try:
            Library(self.cfg.library_file).update_game(self.game.id, add)
        except (ValueError, TypeError, AttributeError, OSError):
            pass

    def seed(self) -> None:
        """First time we watch this game: what is already unlocked is not news."""
        if self.seen:
            return
        try:
            names = list(self._read())
        except Exception:
            return
        if names:
            self.seen.update(names)
            self._save(names)

    def _display(self, api_name: str) -> tuple[str, Path | None]:
        if self.appid is None:
            return pretty(api_name), None
        cache = self.cfg.achievements_dir
        for info in steamschema.cached(self.appid, cache):
            if info.api_name == api_name:
                return info.name or pretty(api_name), (
                    steamschema.icon_path(info.icon, cache) if info.icon else None)
        return pretty(api_name), None

    def poll(self) -> None:
        try:
            unlocks = self._read()
            fresh = new_unlocks(unlocks, list(self.seen))
        except Exception:
            return
        for api_name in fresh:
            self.seen.add(api_name)
            name, icon = self._display(api_name)
            try:
                self._notify(TITLE, name, icon)
            except Exception:
                pass  # no notify-send: the unlock is still recorded
            self._save([api_name])

    def run(self, stop: threading.Event, interval: float = 5.0) -> None:
        while not stop.wait(interval):
            self.poll()
        self.poll()  # the last unlock may land right as the game exits

"""Steam-style achievements, read-only: what the game's emulator wrote under the bottle.

Nothing here ever writes to an achievements file: they are only opened for reading."""
from __future__ import annotations

import configparser
import dataclasses
import json
import logging
import os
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
from gamehub.i18n import N_, _

log = logging.getLogger(__name__)

MAX_FILE = 2 * 1024 * 1024
SECRET = N_("Conquista secreta")
TITLE = N_("Conquista desbloqueada")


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
    lock_known: bool = True
    hidden_text: str = ""  # the real description of a locked secret one, shown on request


RARITY = ((5.0, "ultra", N_("Ultra rara")), (15.0, "rare", N_("Rara")),
          (40.0, "uncommon", N_("Incomum")))


def rarity(percent: float | None) -> tuple[str, str] | None:
    """(css name, label) from the share of players who have it; None when common/unknown."""
    if percent is None:
        return None
    for limit, css, label in RARITY:
        if percent <= limit:
            return css, label
    return None


def row_icon_url(r: Row) -> str:
    return r.icon if r.unlocked or not r.icon_gray else r.icon_gray


def _first_int(path: Path) -> int | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            m = re.search(r"\d+", fh.read(64))
    except OSError:
        return None
    return int(m.group()) if m else None


def find_appid(game: Game) -> int | None:
    if game.steam_appid:
        return game.steam_appid
    for folder in emu_dirs(game):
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


def _decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    if raw[:3] == b"\xef\xbb\xbf":
        return raw.decode("utf-8-sig", errors="replace")
    if len(raw) >= 2 and raw[1:2] == b"\x00" and raw[:1] != b"\x00":
        return raw.decode("utf-16-le", errors="replace")  # UTF-16LE without a BOM
    return raw.decode("utf-8", errors="replace")


def _read_text(path: Path) -> str | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_FILE:
            return None
        with open(path, "rb") as fh:
            return _decode(fh.read(MAX_FILE + 1))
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


_STATS_LINE = re.compile(
    r'^\s*"?([^"=]+?)"?\s*=\s*\{([^}]*)\}', re.M)


def _parse_user_stats(text: str) -> dict[str, datetime | None]:
    """SteamData/user_stats.ini: "api" = {unlocked = true, time = 1700000000}."""
    out: dict[str, datetime | None] = {}
    section = ""
    for line in text.splitlines():
        head = line.strip()
        if head.startswith("[") and head.endswith("]"):
            section = head[1:-1].strip().upper()
            continue
        if section != "ACHIEVEMENTS":
            continue
        m = _STATS_LINE.match(line)
        if not m:
            continue
        fields = dict(
            (k.strip().lower(), v.strip().strip('"').lower())
            for k, _sep, v in (f.partition("=") for f in m.group(2).split(",")) if _sep)
        if fields.get("unlocked") in ("true", "1"):
            out[m.group(1).strip()] = _time(fields.get("time"))
    return out


_DLL_NAMES = ("steam_api.dll", "steam_api64.dll")
_SCAN_DEPTH = 4
_dir_cache: dict[str, list[Path]] = {}


def emu_dirs(game: Game) -> list[Path]:
    """Folders where an emulator keeps its files: the exe folder plus every folder holding
    a steam_api DLL (Unity games keep it under *_Data/Plugins/...). Cached per process."""
    exe_dir = Path(game.exe_path).parent
    key = str(exe_dir)
    if key in _dir_cache:
        return _dir_cache[key]
    found = [exe_dir]
    root_depth = len(exe_dir.parts)
    try:
        for cur, dirs, files in os.walk(exe_dir):
            depth = len(Path(cur).parts) - root_depth
            if depth >= _SCAN_DEPTH:
                dirs[:] = []
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(cur, d))]
            if any(f.lower() in _DLL_NAMES for f in files) and Path(cur) != exe_dir:
                found.append(Path(cur))
    except OSError:
        pass
    _dir_cache[key] = found
    return found


def has_emulator(game: Game) -> bool:
    return any((d / n).is_file() for d in emu_dirs(game) for n in _DLL_NAMES)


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


def _game_sources(game: Game):
    for d in emu_dirs(game):
        yield d / "SteamData" / "user_stats.ini", _parse_user_stats


def read_unlocks(game: Game | None, cfg: Config, appid: int) -> dict[str, Unlock]:
    """Unlocks recorded in the bottle for this appid, plus the game folder's own (if given).
    The bottle's files outlive an uninstall."""
    found: dict[str, Unlock] = {}
    for path, parse in (*_sources(cfg.drive_c, appid), *(_game_sources(game) if game else ())):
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
    """index in infos -> its unlock. By api name, else by normalized display name;
    each unlock is used by at most one info."""
    out: dict[int, Unlock] = {}
    used: set[str] = set()
    for i, info in enumerate(infos):
        if info.api_name and info.api_name in unlocks:
            out[i] = unlocks[info.api_name]
            used.add(info.api_name)
    pool: dict[str, list[str]] = {}
    for name in unlocks:
        if name not in used:
            pool.setdefault(_norm(name), []).append(name)
    for i, info in enumerate(infos):
        if i in out or info.api_name:
            continue
        names = pool.get(_norm(info.name))
        if names:
            out[i] = unlocks[names.pop(0)]
    return out


def _keyless_unmatched(infos, unlocks) -> bool:
    """No api names in the schema and name matching can't place every unlock."""
    return (bool(infos) and not all(i.api_name for i in infos)
            and len(_match(infos, unlocks)) < len(unlocks))


def summary(infos: list[AchievementInfo], unlocks: dict[str, Unlock]) -> tuple[int, int]:
    if not infos:
        return len(unlocks), 0
    if _keyless_unmatched(infos, unlocks):
        return min(len(unlocks), len(infos)), len(infos)
    return len(_match(infos, unlocks)), len(infos)


def pretty(api_name: str) -> str:
    text = re.sub(r"^(ach(ievement)?)[_\-\s]+", "", api_name, flags=re.I)
    text = re.sub(r"[_\-]+", " ", text).strip().lower()
    return text.capitalize() if text else api_name


def _sort(rows: list[Row]) -> list[Row]:
    return sorted(rows, key=lambda r: (
        not r.unlocked,
        -(r.unlocked_at.timestamp() if r.unlocked and r.unlocked_at else 0),
        -(r.percent if r.percent is not None else -1),
        r.name.lower()))


def build_rows(infos: list[AchievementInfo], unlocks: dict[str, Unlock]) -> list[Row]:
    pretty_rows = [Row(u.api_name, pretty(u.api_name), "", True, u.unlocked_at, None, "", "")
                   for u in unlocks.values()]
    if not infos:
        return _sort(pretty_rows)
    if _keyless_unmatched(infos, unlocks):
        # can't tell which is which: show what was unlocked, then the whole list unmarked
        rest = [Row(i.api_name, i.name, _(SECRET) if i.hidden else i.description, False, None,
                    i.percent, i.icon, i.icon_gray, lock_known=False,
                    hidden_text=i.description if i.hidden else "") for i in infos]
        return _sort(pretty_rows) + sorted(rest, key=lambda r: (
            -(r.percent if r.percent is not None else -1), r.name.lower()))
    matched = _match(infos, unlocks)
    rows = []
    for i, info in enumerate(infos):
        u = matched.get(i)
        secret = info.hidden and u is None
        desc = _(SECRET) if secret else info.description
        rows.append(Row(info.api_name, info.name or pretty(info.api_name), desc,
                        u is not None, u.unlocked_at if u else None, info.percent,
                        info.icon, info.icon_gray,
                        hidden_text=info.description if secret else ""))
    return _sort(rows)


_LANGS = ("brazilian", "portuguese", "english")
_ICON_EXT = (".jpg", ".jpeg", ".png")


def _pick(value) -> str:
    """A Goldberg text field: a plain string or a {language: text} map."""
    if isinstance(value, dict):
        for lang in _LANGS:
            if isinstance(value.get(lang), str) and value[lang]:
                return value[lang]
        return next((v for v in value.values() if isinstance(v, str) and v), "")
    return value if isinstance(value, str) else ""


def _local_icon(base: Path, rel) -> str:
    """An image shipped next to the schema, as an absolute path; "" if unusable."""
    if not isinstance(rel, str) or not rel or "://" in rel:
        return ""
    rel = rel.replace("\\", "/")
    if rel.startswith("/"):
        return ""
    try:
        path = (base / rel).resolve()
        path.relative_to(base.resolve())
        ok = (path.suffix.lower() in _ICON_EXT and path.is_file()
              and path.stat().st_size <= steamschema.MAX_ICON)
    except (OSError, ValueError):
        return ""
    return str(path) if ok else ""


def local_schema(game: Game) -> list[AchievementInfo]:
    """The full list (names, images) a Goldberg/GSE setup ships in steam_settings/. Offline."""
    for d in emu_dirs(game):
        base = d / "steam_settings"
        text = _read_text(base / "achievements.json")
        if text is not None:
            break
    else:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for a in data:
        if not isinstance(a, dict) or not isinstance(a.get("name"), str) or not a["name"]:
            continue
        hidden = str(a.get("hidden", "0")).strip().lower() not in ("0", "", "false")
        out.append(AchievementInfo(
            a["name"], _pick(a.get("displayName")) or pretty(a["name"]),
            _pick(a.get("description")), _local_icon(base, a.get("icon")),
            _local_icon(base, a.get("icongray") or a.get("icon_gray")), hidden, None))
    return out


def merge_schema(steam: list[AchievementInfo],
                 local: list[AchievementInfo]) -> list[AchievementInfo]:
    """Local list as the base (exact API names, images on disk); Steam adds translated
    texts and global percentages where it can be matched."""
    if not local:
        return steam
    by_api = {i.api_name: i for i in steam}
    by_name = {_norm(i.name): i for i in steam if i.name}
    out = []
    for loc in local:
        s = by_api.get(loc.api_name)
        if s is not None:
            loc = dataclasses.replace(
                loc, name=s.name or loc.name, description=s.description or loc.description,
                icon=loc.icon or s.icon, icon_gray=loc.icon_gray or s.icon_gray,
                percent=s.percent)
        else:
            s = by_name.get(_norm(loc.name))
            if s is not None:
                loc = dataclasses.replace(loc, percent=s.percent)
        out.append(loc)
    return out


def schema(game: Game, cfg: Config, appid: int | None,
           steam: list[AchievementInfo] | None = None) -> list[AchievementInfo]:
    """Everything known about the game's achievements, without network."""
    if steam is None:
        steam = steamschema.cached(appid, cfg.achievements_dir) if appid else []
    return merge_schema(steam, local_schema(game))


def trackable(game: Game, cfg: Config, appid: int | None) -> bool:
    """Is there anything that records this game's achievements? (A DRM-free copy has none.)"""
    if appid is None:
        return False
    if has_emulator(game) or local_schema(game):
        return True
    return any(p.is_file() for p, _parse in (*_sources(cfg.drive_c, appid), *_game_sources(game)))


def icon_file(ref: str, cache_dir: Path) -> Path | None:
    """The image to show: a file shipped with the game, or a downloaded Steam icon."""
    if not ref:
        return None
    if ref.startswith("/"):
        p = Path(ref)
        return p if p.is_file() else None
    return steamschema.icon_path(ref, cache_dir)


@dataclass
class Progress:
    unlocked: int
    total: int
    last_name: str = ""
    last_icon: Path | None = None  # image of the most recent unlock, when known


def progress(game: Game, cfg: Config) -> Progress | None:
    """Counts plus the latest unlock, from files and caches only (no network)."""
    appid = find_appid(game)
    if appid is None:
        return None
    infos = schema(game, cfg, appid)
    unlocks = read_unlocks(game, cfg, appid)
    unlocked, total = summary(infos, unlocks)
    if not (total > 0 or unlocked > 0):
        return None
    out = Progress(unlocked, total)
    stamp = lambda u: u.unlocked_at.timestamp() if u.unlocked_at else 0.0
    pairs = sorted(_match(infos, unlocks).items(), key=lambda kv: stamp(kv[1]), reverse=True)
    if pairs:
        info = infos[pairs[0][0]]
        out.last_name = info.name or pretty(info.api_name)
        out.last_icon = icon_file(info.icon, cfg.achievements_dir)
    elif unlocks:
        out.last_name = pretty(max(unlocks.values(), key=stamp).api_name)
    return out


def card_summary(game: Game, cfg: Config) -> tuple[int, int] | None:
    """(unlocked, total) from the cached schema and the emulator files, no network."""
    appid = find_appid(game)
    if appid is None:
        return None
    infos = schema(game, cfg, appid)
    unlocked, total = summary(infos, read_unlocks(game, cfg, appid))
    return (unlocked, total) if (total > 0 or unlocked > 0) else None


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _notify(title: str, body: str, icon: Path | None) -> None:
    """Fire and forget (the session must never wait on it). Servers parse markup: escape."""
    argv = ["notify-send", "--app-name=Game Hub"]
    if icon is not None:
        argv += ["-i", str(icon)]
    try:
        subprocess.Popen(argv + ["--", title, _escape(body)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
        self._pending = True

    def _save(self, names: list[str]) -> None:
        def add(g: Game) -> None:
            for n in names:
                if n not in g.achievements_seen:
                    g.achievements_seen.append(n)
        try:
            Library(self.cfg.library_file).update_game(self.game.id, add)
        except (ValueError, TypeError, AttributeError, OSError):
            pass

    def _baseline(self, unlocks: dict[str, Unlock]) -> None:
        """What is unlocked when we start watching is not news: remember it, say nothing."""
        names = [n for n in unlocks if n not in self.seen]
        self.seen.update(names)
        if names:
            self._save(names)
        self._pending = False

    def seed(self) -> None:
        self._pending = True
        try:
            self._baseline(self._read())
        except Exception:
            pass  # the first good poll takes the baseline instead

    def _display(self, api_name: str) -> tuple[str, Path | None]:
        if self.appid is None:
            return pretty(api_name), None
        cache = self.cfg.achievements_dir
        for info in schema(self.game, self.cfg, self.appid):
            if info.api_name == api_name:
                return info.name or pretty(api_name), icon_file(info.icon, cache)
        return pretty(api_name), None

    def poll(self) -> None:
        try:
            unlocks = self._read()
            if self._pending:
                self._baseline(unlocks)
                return
            fresh = new_unlocks(unlocks, list(self.seen))
        except Exception:
            return
        for api_name in fresh:
            self.seen.add(api_name)
            name, icon = self._display(api_name)
            try:
                self._notify(_(TITLE), name, icon)
            except Exception:
                pass  # no notify-send: the unlock is still recorded
            self._save([api_name])

    def run(self, stop: threading.Event, interval: float = 5.0) -> None:
        while not stop.wait(interval):
            self.poll()
        self.poll()  # the last unlock may land right as the game exits

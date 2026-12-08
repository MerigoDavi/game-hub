from __future__ import annotations

import fcntl
import json
import os
import re
import unicodedata
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator, Literal
from gamehub.i18n import _


@dataclass
class Art:
    cover: str | None = None
    hero: str | None = None
    logo: str | None = None


SORTS = ("recent", "name", "playtime")
CATEGORIES = ("jogando", "quero-jogar", "terminados")


@dataclass
class GameSettings:
    gamemode: bool = True
    discrete_gpu: bool = True
    dxvk: bool = True
    vkd3d: bool = True
    fsr: bool = False
    mangohud: bool = False
    offline: bool = False
    env: dict[str, str] = field(default_factory=dict)
    args: str = ""


@dataclass
class Game:
    id: str
    name: str
    bottle: str
    program_name: str
    exe_path: str
    install_dir: str
    kind: Literal["installer", "portable"]
    uninstaller: str | None = None
    steam_appid: int | None = None
    art: Art = field(default_factory=Art)
    installed_at: str = ""
    last_played: str | None = None
    size_bytes: int = 0
    save_dir: str | None = None
    status: Literal["ok", "installing", "failed", "queued"] = "ok"  # queued: shelf only
    staged_installer: str | None = None
    monitor: int | None = None  # 1-based monitor for Unity games; None = automatic
    settings: GameSettings = field(default_factory=GameSettings)
    playtime_s: int = 0
    favorite: bool = False
    category: str | None = None
    achievements_seen: list[str] = field(default_factory=list)


def slugify(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text or "jogo"


_GAME_FIELDS = {f.name for f in fields(Game)}
_ART_FIELDS = {f.name for f in fields(Art)}


def _settings_from(raw) -> GameSettings:
    """Keep a value only when its type matches the default's; anything else falls back."""
    out = GameSettings()
    if not isinstance(raw, dict):
        return out
    for f in fields(GameSettings):
        if f.name not in raw:
            continue
        value = raw[f.name]
        if f.name == "env":
            if isinstance(value, dict) and all(
                isinstance(k, str) and isinstance(v, str) for k, v in value.items()
            ):
                out.env = dict(value)
        elif type(value) is type(getattr(out, f.name)):
            setattr(out, f.name, value)
    return out


def _game_from(raw) -> Game | None:
    if not isinstance(raw, dict):
        return None
    try:
        known = {k: v for k, v in raw.items() if k in _GAME_FIELDS}
        art = raw.get("art") if isinstance(raw.get("art"), dict) else {}
        known["art"] = Art(**{k: v for k, v in art.items() if k in _ART_FIELDS})
        known["settings"] = _settings_from(raw.get("settings"))
        if known.get("category") not in CATEGORIES:
            known["category"] = None
        seen = known.get("achievements_seen")
        if not (isinstance(seen, list) and all(isinstance(x, str) for x in seen)):
            known["achievements_seen"] = []
        return Game(**known)
    except TypeError:
        return None


class Library:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.meta: dict = {}
        self._loaded_meta: dict = {}  # meta as last read/written: tells which keys *we* changed
        self._games: dict[str, Game] = {}

    def _read_disk(self) -> tuple[dict, dict[str, Game]]:
        """Raw read of the file: no startup recovery, nothing touches `self`."""
        if not self.path.is_file():
            return {}, {}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("library file is not a JSON object")
        games: dict[str, Game] = {}
        for raw in data.get("games") or []:
            game = _game_from(raw)
            if game is not None:  # malformed entry: skip it rather than refuse to start
                games[game.id] = game
        meta = data.get("meta")
        return (dict(meta) if isinstance(meta, dict) else {}), games

    def load(self) -> None:
        self.meta, self._games = {}, {}
        meta, games = self._read_disk()
        for game in games.values():
            if game.status == "installing":  # startup recovery: nothing survives a restart
                game.status = "failed"
        self.meta, self._games = meta, games
        self._loaded_meta = dict(meta)

    def load_or_recover(self) -> str | None:
        """load(); if the file is corrupt, move it aside, start empty and say so."""
        try:
            self.load()
            return None
        except (ValueError, TypeError, AttributeError):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            aside = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
            os.replace(self.path, aside)
            self.meta, self._games = {}, {}
            self._loaded_meta = {}
            return _("A biblioteca estava corrompida e foi recriada (cópia em {name}).").format(name=aside.name)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = self.path.with_name(self.path.name + ".lock")
        with open(lock, "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def save(self) -> None:
        with self._locked():
            try:
                disk_meta, disk = self._read_disk()
            except (ValueError, OSError):
                disk_meta, disk = {}, {}
            for game in self._games.values():
                other = disk.get(game.id)
                if other is None:
                    continue
                # monotonic fields: another process (the launcher) may have advanced them
                game.playtime_s = max(game.playtime_s, other.playtime_s)
                stamps = [t for t in (game.last_played, other.last_played) if t]
                game.last_played = max(stamps) if stamps else None
                # never lose a notified unlock: ordered union, disk first
                game.achievements_seen = list(dict.fromkeys(
                    other.achievements_seen + game.achievements_seen))
            # only keys this instance changed since load override the disk: a stale
            # worker copy must not revert what the window wrote meanwhile
            merged = dict(disk_meta)
            for key, value in self.meta.items():
                if key not in self._loaded_meta or self._loaded_meta[key] != value:
                    merged[key] = value
                elif key not in merged:
                    merged[key] = value
            self._write(merged, self._games)
            self.meta = dict(merged)
            self._loaded_meta = dict(merged)

    def update_game(self, game_id: str, fn: Callable[[Game], None]) -> Game | None:
        """Apply `fn` to one game as stored on disk, under the file lock, and save.

        Only that game is refreshed in memory (in place, so held references stay valid)."""
        with self._locked():
            meta, disk = self._read_disk()
            game = disk.get(game_id)
            if game is None:
                return None
            fn(game)
            self._write(meta, disk)
            mine = self._games.get(game_id)
            if mine is None:
                self._games[game_id] = game
                return game
            for f in fields(Game):
                setattr(mine, f.name, getattr(game, f.name))
            return mine

    def add_playtime(self, game_id: str, seconds: int, ended: datetime) -> None:
        def apply(g: Game) -> None:
            g.playtime_s += seconds
            g.last_played = ended.isoformat()

        self.update_game(game_id, apply)

    def _write(self, meta: dict, games: dict[str, Game]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "meta": meta,
            "games": [asdict(g) for g in games.values()],
        }
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    @property
    def sort(self) -> str:
        value = self.meta.get("sort")
        return value if value in SORTS else "recent"

    def set_sort(self, sort: str) -> None:
        """Persist the shelf order in meta, under the lock (the launcher writes too)."""
        if sort not in SORTS:
            return
        self.meta["sort"] = sort  # applied in memory even if the write below fails
        with self._locked():
            meta, disk = self._read_disk()
            meta["sort"] = sort
            self._write(meta, disk)
            self._loaded_meta["sort"] = sort

    def set_meta(self, key: str, value) -> None:
        """Persist one meta key under the lock, keeping everything else on disk."""
        self.meta[key] = value
        with self._locked():
            meta, disk = self._read_disk()
            meta[key] = value
            self._write(meta, disk)
            self._loaded_meta[key] = value

    def games(self, sort: str = "recent") -> list[Game]:
        by_name = sorted(self._games.values(), key=lambda g: g.name.lower())
        if sort == "name":
            return by_name
        if sort == "playtime":
            return sorted(by_name, key=lambda g: g.playtime_s, reverse=True)
        played = sorted(
            (g for g in by_name if g.last_played), key=lambda g: g.last_played, reverse=True
        )
        return played + [g for g in by_name if not g.last_played]

    def get(self, id: str) -> Game | None:
        return self._games.get(id)

    def add(self, game: Game) -> None:
        self._games[game.id] = game

    def update(self, game: Game) -> None:
        self._games[game.id] = game

    def remove(self, id: str) -> None:
        self._games.pop(id, None)

    def unique_id(self, name: str) -> str:
        base = slugify(name)
        candidate, n = base, 2
        while candidate in self._games:
            candidate = f"{base}-{n}"
            n += 1
        return candidate

    def overlapping(self, game_id: str, folder: str | Path,
                    statuses: tuple[str, ...] | None = None) -> Game | None:
        """Another game (optionally only with one of `statuses`) whose folder equals,
        contains or sits inside `folder`."""
        a = Path(folder).resolve()
        for g in self._games.values():
            if g.id == game_id or not g.install_dir:
                continue
            if statuses is not None and g.status not in statuses:
                continue
            b = Path(g.install_dir).resolve()
            if a == b or a.is_relative_to(b) or b.is_relative_to(a):
                return g
        return None

    def mark_played(self, id: str, when: datetime) -> None:
        self._games[id].last_played = when.isoformat()

    def last_played_game(self) -> Game | None:
        played = [g for g in self._games.values() if g.last_played]
        return max(played, key=lambda g: g.last_played) if played else None

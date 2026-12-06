"""Save backups: find a game's save folders, export/import them as a zip, sync to a folder.

Importing never deletes anything and never writes before a verified backup zip exists.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from gamehub.config import Config
from gamehub.core.library import Game

log = logging.getLogger(__name__)

MARKER = "gamehub-saves.json"
JUNK = {"__macosx", "desktop.ini", "thumbs.db", ".ds_store"}
NO_SAVE_MSG = ("Não achei a pasta de save deste jogo. Abra o jogo uma vez e salve, "
               "depois tente de novo.")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def _matches(folder: str, name: str) -> bool:
    a, b = _norm(folder), _norm(name)
    if not a or not b:
        return False
    return a == b or (min(len(a), len(b)) >= 4 and (a in b or b in a))


def _subdirs(path: Path) -> list[Path]:
    try:
        return sorted(p for p in path.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return []


def _is_junk(parts) -> bool:
    return any(p.casefold() in JUNK for p in parts)


def _game_save_dir(game: Game) -> Path | None:
    if not game.save_dir:
        return None
    p = Path(game.save_dir)
    return p if p.is_absolute() else Path(game.install_dir) / p


def guess_save_dirs(game: Game, cfg: Config) -> list[Path]:
    found: list[Path] = []

    def add(p: Path) -> None:
        if p.is_dir() and p not in found:
            found.append(p)

    saved = _game_save_dir(game)
    if saved is not None:
        add(saved)
    for user in _subdirs(cfg.drive_c / "users"):
        for company in _subdirs(user / "AppData/LocalLow"):
            for product in _subdirs(company):
                if _matches(product.name, game.name):
                    add(product)
        for rel in ("Documents/My Games", "AppData/Roaming", "AppData/Local",
                    "Saved Games"):
            for d in _subdirs(user / rel):
                if _matches(d.name, game.name):
                    add(d)
    return found


def _files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.casefold() not in JUNK]
        for fn in filenames:
            p = Path(dirpath) / fn
            if fn.casefold() in JUNK or p.is_symlink() or not p.is_file():
                continue
            yield p


def _rel(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix().lstrip("/")


def _write_zip(dest: Path, entries: list[tuple[Path, str]], marker: bool) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            if marker:
                zf.writestr(MARKER, json.dumps({"version": 1}))
            for src, arc in entries:
                zf.write(src, arc)
        with zipfile.ZipFile(tmp) as zf:  # verify before it counts
            if zf.testzip() is not None:
                raise OSError("O backup ficou corrompido")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return len(entries)


def export_zip(dirs: list[Path], dest: Path, drive_c: Path) -> int:
    entries: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for d in dirs:
        for f in _files(Path(d)):
            arc = _rel(f, drive_c)
            if arc not in seen:
                seen.add(arc)
                entries.append((f, arc))
    return _write_zip(Path(dest), entries, marker=True)


def _unsafe(info: zipfile.ZipInfo) -> bool:
    name = info.filename
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name):
        return True
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if ".." in parts:
        return True
    return stat.S_ISLNK(info.external_attr >> 16)


def _members(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    out = []
    for info in zf.infolist():
        if _unsafe(info):
            raise ValueError(f"Arquivo de save inválido: {info.filename}")
        if info.is_dir():
            continue
        out.append(info)
    return out


def _dest_in(root: Path, rel: str) -> Path:
    dest = (root / rel).resolve()
    if not dest.is_relative_to(root.resolve()):
        raise ValueError(f"Arquivo de save inválido: {rel}")
    return dest


def _backup(existing: list[Path], base: Path, backup_dir: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = backup_dir / f"{stamp}.zip"
    n = 1
    while path.exists():
        n += 1
        path = backup_dir / f"{stamp}-{n}.zip"
    _write_zip(path, [(p, _rel(p, base)) for p in existing], marker=False)
    return path


def _extract(zf: zipfile.ZipFile, infos: list[tuple[zipfile.ZipInfo, Path]]) -> int:
    for info, dest in infos:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
    return len(infos)


def import_zip(src: Path, drive_c: Path, backup_dir: Path) -> Path:
    with zipfile.ZipFile(src) as zf:
        plan = [(i, _dest_in(drive_c, i.filename.replace("\\", "/")))
                for i in _members(zf) if i.filename != MARKER]
        existing = [d for _, d in plan if d.is_file()]
        backup = _backup(existing, drive_c.resolve(), Path(backup_dir))
        _extract(zf, plan)
    return backup


def _is_hub_zip(src: Path) -> bool:
    try:
        with zipfile.ZipFile(src) as zf:
            return MARKER in zf.namelist()
    except (zipfile.BadZipFile, OSError):
        return False


def import_any(src: Path, game: Game, cfg: Config, backup_dir: Path) -> tuple[Path, int]:
    src = Path(src)
    if src.is_file() and zipfile.is_zipfile(src) and _is_hub_zip(src):
        with zipfile.ZipFile(src) as zf:
            count = len([i for i in _members(zf) if i.filename != MARKER])
        return import_zip(src, cfg.drive_c, backup_dir), count
    dirs = guess_save_dirs(game, cfg)
    if not dirs:
        raise ValueError(NO_SAVE_MSG)
    target = dirs[0]
    base = cfg.drive_c.resolve()
    if src.is_file() and zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as zf:
            infos = [(i, PurePosixPath(i.filename.replace("\\", "/")))
                     for i in _members(zf)]
            infos = [(i, p) for i, p in infos if not _is_junk(p.parts)]
            tops = {p.parts[0] for _, p in infos}
            strip = 1 if len(tops) == 1 and all(len(p.parts) > 1 for _, p in infos) else 0
            plan = [(i, _dest_in(target, PurePosixPath(*p.parts[strip:]).as_posix()))
                    for i, p in infos]
            backup = _backup([d for _, d in plan if d.is_file()], base, Path(backup_dir))
            return backup, _extract(zf, plan)
    if src.is_dir():
        pairs = [(f, f.relative_to(src).as_posix()) for f in _files(src)]
    elif src.is_file():
        pairs = [(src, src.name)]
    else:
        raise ValueError("Não achei o arquivo escolhido.")
    plan2 = [(f, _dest_in(target, rel)) for f, rel in pairs]
    backup = _backup([d for _, d in plan2 if d.is_file()], base, Path(backup_dir))
    for f, d in plan2:
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, d)
    return backup, len(plan2)


def backup_dir_for(game: Game, cfg: Config) -> Path:
    return cfg.data_dir / "save-backups" / game.id


def sync(game: Game, cfg: Config) -> Path | None:
    """Export to saves_sync_dir/<id>.zip when configured. Never raises."""
    if cfg.saves_sync_dir is None:
        return None
    try:
        dirs = guess_save_dirs(game, cfg)
        if not dirs:
            return None
        dest = Path(cfg.saves_sync_dir) / f"{game.id}.zip"
        export_zip(dirs, dest, cfg.drive_c)
        return dest
    except Exception:
        log.exception("save sync failed")
        return None

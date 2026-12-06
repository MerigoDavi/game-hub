"""Save backups: find a game's save folders, export/import them as a zip, sync to a folder.

Importing never deletes anything and never writes before a complete, verified backup zip
of the game's save folders exists. Every destination must lie inside one of the game's
own save folders (lexically, so Wine's symlinked user folders keep working).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Callable

from gamehub.config import Config
from gamehub.core.library import Game

log = logging.getLogger(__name__)

MARKER = "gamehub-saves.json"
JUNK = {"__macosx", "desktop.ini", "thumbs.db", ".ds_store"}
GENERIC = {"temp", "tmp", "unity", "microsoft", "steam", "packages", "crashdumps",
           "d3dscache", "programs", "wine", "mozilla", "google"}
DENY_PARTS = {"windows", "program files", "program files (x86)", "start menu", "startup"}
DENY_EXT = {".exe", ".dll", ".sys", ".bat", ".cmd", ".com", ".scr", ".lnk", ".reg",
            ".ps1", ".vbs", ".js", ".msi", ".cpl", ".ocx", ".pif", ".url"}
OK_COMPRESSION = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2,
                  zipfile.ZIP_LZMA}
KEEP_SYNC = 5
NO_SAVE_MSG = ("Não achei a pasta de save deste jogo. Abra o jogo uma vez e salve, "
               "depois tente de novo.")


class SaveImportError(OSError):
    """Copying failed after the backup was written."""

    def __init__(self, backup: Path):
        super().__init__("Não deu para importar tudo. O backup do anterior está guardado.")
        self.backup = backup


def _lex(p) -> Path:
    return Path(os.path.normpath(p))


def _inside(p, root) -> bool:
    try:
        _lex(p).relative_to(_lex(root))
        return True
    except ValueError:
        return False


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def _matches(folder: str, name: str) -> bool:
    if folder.casefold() in GENERIC:
        return False
    a = _norm(folder)
    return bool(a) and a == _norm(name)


def _subdirs(path: Path) -> list[Path]:
    try:
        return sorted(p for p in path.iterdir() if p.is_dir())
    except OSError:
        return []


def _is_junk(parts) -> bool:
    return any(p.casefold() in JUNK for p in parts)


def _game_save_dir(game: Game, cfg: Config) -> Path | None:
    if not game.save_dir:
        return None
    p = Path(game.save_dir)
    p = _lex(p if p.is_absolute() else Path(game.install_dir) / p)
    return p if _inside(p, cfg.drive_c) else None


def guess_save_dirs(game: Game, cfg: Config) -> list[Path]:
    found: list[Path] = []

    def add(p: Path) -> None:
        if p.is_dir() and p not in found:
            found.append(p)

    saved = _game_save_dir(game, cfg)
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
        return _lex(path).relative_to(_lex(base)).as_posix()
    except ValueError:
        return path.as_posix().lstrip("/")


def _marker(game: Game | None, backup: bool = False) -> str:
    return json.dumps({"version": 2, "backup": backup,
                       "game_id": game.id if game else None,
                       "game_name": game.name if game else None})


def _write_zip(dest: Path, entries: list[tuple[Path, str]], marker: str) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=dest.name + ".", suffix=".tmp", dir=dest.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(MARKER, marker)
            for src, arc in entries:
                zf.write(src, arc)
        with zipfile.ZipFile(tmp) as zf:  # verify before it counts
            if zf.testzip() is not None or len(zf.namelist()) != len(entries) + 1:
                raise OSError("O backup ficou corrompido")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return len(entries)


def export_zip(dirs: list[Path], dest: Path, drive_c: Path, game: Game | None = None) -> int:
    entries: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for d in dirs:
        for f in _files(Path(d)):
            arc = _rel(f, drive_c)
            if arc not in seen:
                seen.add(arc)
                entries.append((f, arc))
    return _write_zip(Path(dest), entries, _marker(game))


def _unsafe(info: zipfile.ZipInfo) -> bool:
    name = info.filename
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name):
        return True
    if ".." in PurePosixPath(name.replace("\\", "/")).parts:
        return True
    return stat.S_ISLNK(info.external_attr >> 16)


def _members(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    out = []
    for info in zf.infolist():
        if _unsafe(info):
            raise ValueError(f"Arquivo de save inválido: {info.filename}")
        if info.is_dir():
            continue
        if info.flag_bits & 0x1 or info.compress_type not in OK_COMPRESSION:
            raise ValueError("Zip protegido por senha ou formato não suportado")
        out.append(info)
    return out


def _check_parts(parts) -> None:
    for part in parts:
        if part.casefold() in DENY_PARTS:
            raise ValueError(f"Arquivo de save inválido: {'/'.join(parts)}")
    if Path(parts[-1]).suffix.casefold() in DENY_EXT:
        raise ValueError(f"Arquivo de save inválido: {'/'.join(parts)}")


def _case_path(root: Path, parts) -> Path:
    """Join parts under root, reusing the case of names that already exist."""
    cur = Path(root)
    for part in parts:
        if not (cur / part).exists():
            try:
                for name in os.listdir(cur):
                    if name.casefold() == part.casefold():
                        part = name
                        break
            except OSError:
                pass
        cur = cur / part
    return _lex(cur)


def _valid_dest(dest: Path, allowed: list[Path]) -> bool:
    for a in allowed:
        if _inside(dest, a):
            try:
                Path(dest).resolve().relative_to(Path(a).resolve())
                return True
            except ValueError:
                pass
    return False


def _backup(allowed: list[Path], drive_c: Path, backup_dir: Path, game: Game | None) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = backup_dir / f"{stamp}.zip"
    n = 1
    while path.exists():
        n += 1
        path = backup_dir / f"{stamp}-{n}.zip"
    entries, seen = [], set()
    for d in allowed:
        for f in _files(Path(d)):
            arc = _rel(f, drive_c)
            if arc not in seen:
                seen.add(arc)
                entries.append((f, arc))
    _write_zip(path, entries, _marker(game, backup=True))
    return path


def _commit(items: list[tuple[Path, Callable]], allowed: list[Path], drive_c: Path,
            backup_dir: Path, game: Game | None, mismatch: str | None = None) -> tuple[Path, int]:
    """items: (destination, copy(dest)). Validates all, backs up, then copies."""
    for dest, _ in items:
        if not _valid_dest(dest, allowed):
            if mismatch:
                raise ValueError(f"Este backup é de outro jogo: {mismatch}")
            raise ValueError("Esse arquivo não cabe nas pastas de save deste jogo")
    backup = _backup(allowed, drive_c, Path(backup_dir), game)
    try:
        for dest, copy in items:
            dest.parent.mkdir(parents=True, exist_ok=True)
            copy(dest)
    except Exception as exc:
        raise SaveImportError(backup) from exc
    return backup, len(items)


def _zip_copier(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> Callable:
    def copy(dest: Path) -> None:
        with zf.open(info) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
    return copy


def _file_copier(src: Path) -> Callable:
    return lambda dest: shutil.copyfile(src, dest)


def _read_marker(src: Path) -> dict | None:
    try:
        with zipfile.ZipFile(src) as zf:
            if MARKER not in zf.namelist():
                return None
            data = json.loads(zf.read(MARKER))
            return data if isinstance(data, dict) else {}
    except (zipfile.BadZipFile, OSError, ValueError):
        return None


def _import_hub(src: Path, drive_c: Path, backup_dir: Path, allowed: list[Path],
                game: Game | None) -> tuple[Path, int]:
    marker = _read_marker(src) or {}
    other = None
    if game is not None and marker.get("game_id") not in (None, game.id):
        other = str(marker.get("game_name") or marker.get("game_id"))
    with zipfile.ZipFile(src) as zf:
        items = []
        for info in _members(zf):
            if info.filename == MARKER:
                continue
            parts = PurePosixPath(info.filename.replace("\\", "/")).parts
            _check_parts(parts)
            items.append((_case_path(drive_c, parts), _zip_copier(zf, info)))
        return _commit(items, allowed, drive_c, backup_dir, game, other)


def import_zip(src: Path, drive_c: Path, backup_dir: Path, allowed: list[Path],
               game: Game | None = None) -> Path:
    return _import_hub(Path(src), drive_c, Path(backup_dir), allowed, game)[0]


def import_any(src, game: Game, cfg: Config, backup_dir: Path) -> tuple[Path, int]:
    """src: a path, or a list of files. Returns (backup zip, files copied)."""
    srcs = [Path(x) for x in (src if isinstance(src, (list, tuple)) else [src])]
    allowed = guess_save_dirs(game, cfg)
    if not allowed:
        raise ValueError(NO_SAVE_MSG)
    one = srcs[0]
    if len(srcs) == 1 and one.is_file() and zipfile.is_zipfile(one) \
            and _read_marker(one) is not None:
        return _import_hub(one, cfg.drive_c, Path(backup_dir), allowed, game)
    target = allowed[0]
    items: list[tuple[Path, Callable]] = []
    zf = None
    try:
        if len(srcs) == 1 and one.is_file() and zipfile.is_zipfile(one):
            zf = zipfile.ZipFile(one)
            infos = [(i, PurePosixPath(i.filename.replace("\\", "/")))
                     for i in _members(zf)]
            infos = [(i, p) for i, p in infos if not _is_junk(p.parts)]
            tops = {p.parts[0] for _, p in infos}
            strip = 0
            if len(tops) == 1 and all(len(p.parts) > 1 for _, p in infos):
                top = next(iter(tops)).casefold()
                if not any(d.name.casefold() == top for d in _subdirs(target)):
                    strip = 1
            for i, p in infos:
                parts = p.parts[strip:]
                _check_parts(parts)
                items.append((_case_path(target, parts), _zip_copier(zf, i)))
        elif len(srcs) == 1 and one.is_dir():
            for f in _files(one):
                parts = f.relative_to(one).parts
                _check_parts(parts)
                items.append((_case_path(target, parts), _file_copier(f)))
        else:
            for f in srcs:
                if not f.is_file():
                    raise ValueError("Não achei o arquivo escolhido.")
                _check_parts((f.name,))
                items.append((_case_path(target, (f.name,)), _file_copier(f)))
        return _commit(items, allowed, cfg.drive_c, Path(backup_dir), game)
    finally:
        if zf is not None:
            zf.close()


def backup_dir_for(game: Game, cfg: Config) -> Path:
    return cfg.data_dir / "save-backups" / game.id


def latest_backup(game: Game, cfg: Config) -> Path | None:
    try:
        zips = [p for p in backup_dir_for(game, cfg).glob("*.zip") if p.is_file()]
    except OSError:
        return None
    return max(zips, key=lambda p: (p.stat().st_mtime_ns, p.name), default=None)


def sync(game: Game, cfg: Config, now: Callable[[], datetime] = datetime.now) -> Path | None:
    """Export to saves_sync_dir/<id>-<ts>.zip (newest KEEP_SYNC kept). Never raises."""
    if cfg.saves_sync_dir is None:
        return None
    try:
        dirs = guess_save_dirs(game, cfg)
        if not dirs:
            return None
        out = Path(cfg.saves_sync_dir)
        dest = out / f"{game.id}-{now().strftime('%Y%m%d-%H%M%S')}.zip"
        export_zip(dirs, dest, cfg.drive_c, game)
        pat = re.compile(rf"^{re.escape(game.id)}-\d{{8}}-\d{{6}}\.zip$")
        old = sorted(p for p in out.iterdir() if pat.match(p.name))
        for p in old[:-KEEP_SYNC]:
            p.unlink(missing_ok=True)
        return dest
    except Exception:
        log.exception("save sync failed")
        return None

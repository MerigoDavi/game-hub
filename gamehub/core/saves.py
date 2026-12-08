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
from gamehub.i18n import N_, _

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
NO_SAVE_MSG = N_("Não achei a pasta de save deste jogo. Abra o jogo uma vez e salve, "
                 "depois tente de novo.")


class SaveImportError(OSError):
    """Copying failed after the backup was written."""

    def __init__(self, backup: Path):
        super().__init__(_("Não deu para importar tudo. O backup do anterior está guardado."))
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
        if not p.is_dir() or p in found:
            return
        if p.is_symlink() and not _inside(p.resolve(), cfg.drive_c.resolve()):
            return  # the game folder itself points out of the bottle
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


def _arc_ok(arc: str) -> bool:
    parts = PurePosixPath(arc).parts
    if not parts or _is_junk(parts):
        return False
    if any(p.casefold() in DENY_PARTS for p in parts):
        return False
    return Path(parts[-1]).suffix.casefold() not in DENY_EXT


def _collect(dirs: list[Path], drive_c: Path) -> list[tuple[Path, str]]:
    """Files of the save dirs that the hub would also accept back on import."""
    entries, seen = [], set()
    for d in dirs:
        for f in _files(Path(d)):
            arc = _rel(f, drive_c)
            if arc not in seen and _arc_ok(arc):
                seen.add(arc)
                entries.append((f, arc))
    return entries


def _rel(path: Path, base: Path) -> str:
    try:
        return _lex(path).relative_to(_lex(base)).as_posix()
    except ValueError:
        return path.as_posix().lstrip("/")


def _marker(game: Game | None, backup: bool = False, dirs: list[str] | None = None) -> str:
    return json.dumps({"version": 3, "backup": backup, "dirs": dirs or [],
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
                raise OSError(_("O backup ficou corrompido"))
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return len(entries)


def export_zip(dirs: list[Path], dest: Path, drive_c: Path, game: Game | None = None) -> int:
    return _write_zip(Path(dest), _collect(dirs, drive_c), _marker(game))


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
            raise ValueError(_("Arquivo de save inválido: {name}").format(name=info.filename))
        if info.is_dir():
            continue
        if info.flag_bits & 0x1 or info.compress_type not in OK_COMPRESSION:
            raise ValueError(_("Zip protegido por senha ou formato não suportado"))
        out.append(info)
    return out


def _check_parts(parts) -> None:
    for part in parts:
        if part.casefold() in DENY_PARTS:
            raise ValueError(_("Arquivo de save inválido: {name}").format(name="/".join(parts)))
    if Path(parts[-1]).suffix.casefold() in DENY_EXT:
        raise ValueError(_("Arquivo de save inválido: {name}").format(name="/".join(parts)))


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
    covered = [_rel(d, drive_c) for d in allowed]
    _write_zip(path, _collect(allowed, drive_c), _marker(game, True, covered))
    return path


def _prune(dirs: list[Path], keep: set[str], drive_c: Path) -> None:
    """Exact restore: remove files the backup doesn't have, only inside `dirs`.
    Denylisted/junk files are never touched; symlinked dirs are skipped; only folders
    this prune emptied are removed."""
    for d in dirs:
        d = Path(d)
        if d.is_symlink() or not d.is_dir():
            continue
        touched: set[Path] = set()
        for f, arc in _collect([d], drive_c):
            if arc.casefold() not in keep:
                f.unlink(missing_ok=True)
                parent = f.parent
                while parent != d and _inside(parent, d):
                    touched.add(parent)
                    parent = parent.parent
        for dirpath, _dirs, _files_ in os.walk(d, topdown=False):
            if Path(dirpath) in touched and not Path(dirpath).is_symlink():
                try:
                    os.rmdir(dirpath)
                except OSError:
                    pass


def _commit(items: list[tuple[Path, Callable]], valid: Callable[[Path], bool],
            allowed: list[Path], drive_c: Path, backup_dir: Path, game: Game | None,
            mismatch: str | None = None,
            prune_dirs: list[Path] | None = None) -> tuple[Path, int]:
    """items: (destination, copy(dest)). Validates all, backs up, then copies."""
    for dest, _copy in items:
        if not valid(dest):
            if mismatch:
                raise ValueError(_("Este backup é de outro jogo: {name}").format(name=mismatch))
            if not allowed:
                raise ValueError(_(NO_SAVE_MSG))
            raise ValueError(_("Esse arquivo não cabe nas pastas de save deste jogo"))
    backup = _backup(allowed, drive_c, Path(backup_dir), game)
    try:
        for dest, copy in items:
            dest.parent.mkdir(parents=True, exist_ok=True)
            copy(dest)
        if prune_dirs:
            _prune(prune_dirs, {_rel(d, drive_c).casefold() for d, _copy in items}, drive_c)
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


def real_user(drive_c: Path) -> Path:
    """The bottle's one Wine user folder (not Public), or ValueError."""
    try:
        users = [p for p in (Path(drive_c) / "users").iterdir()
                 if p.is_dir() and p.name.casefold() != "public"]
    except OSError:
        users = []
    if len(users) != 1:
        raise ValueError(_("Não consegui identificar o usuário do Wine da garrafa"))
    return _lex(users[0])


def _user_name(drive_c: Path, name: str) -> str:
    """Keep the zip's user folder when the bottle has it (any case, Public too);
    otherwise map to the bottle's single real user."""
    try:
        for p in (Path(drive_c) / "users").iterdir():
            if p.is_dir() and p.name.casefold() == name.casefold():
                return p.name
    except OSError:
        pass
    return real_user(drive_c).name


def _ordinary(part: str) -> bool:
    low = part.casefold()
    return bool(part) and part not in (".", "..") and low not in GENERIC \
        and low not in DENY_PARTS and low not in JUNK


def _creatable_base(dest: Path, user: Path, game: Game) -> Path | None:
    """The game folder `dest` would live in, if it has one of the allowed shapes."""
    try:
        rel = _lex(dest).relative_to(_lex(user)).parts
    except ValueError:
        return None
    low = [p.casefold() for p in rel]
    if low[:2] == ["appdata", "locallow"] and len(rel) >= 5:
        if not _ordinary(rel[2]):
            return None
        n = 4
    elif low[:2] in (["appdata", "roaming"], ["appdata", "local"],
                     ["documents", "my games"]) and len(rel) >= 4:
        n = 3
    elif low[:1] == ["saved games"] and len(rel) >= 3:
        n = 2
    else:
        return None
    if not _matches(rel[n - 1], game.name):
        return None
    return user.joinpath(*rel[:n])


def _may_create(marker: dict, game: Game) -> bool:
    gid = marker.get("game_id")
    if not isinstance(gid, str) or not gid:
        return False
    if gid == game.id:
        return True
    name = marker.get("game_name")
    return isinstance(name, str) and bool(_norm(name)) and _norm(name) == _norm(game.name)


def _creatable_ok(dest: Path, user: Path, game: Game, drive_c: Path) -> bool:
    base = _creatable_base(dest, user, game)
    if base is None:
        return False
    if base.is_symlink() and not _inside(base.resolve(), Path(drive_c).resolve()):
        return False
    try:
        Path(dest).resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _prune_scope(marker: dict, drive_c: Path, allowed: list[Path]) -> list[Path]:
    out = []
    dirs = marker.get("dirs")
    for rel in dirs if isinstance(dirs, list) else []:
        if not isinstance(rel, str):
            continue
        parts = PurePosixPath(rel.replace("\\", "/")).parts
        if len(parts) < 3 or parts[0].casefold() != "users" or ".." in parts:
            continue
        try:
            parts = ("users", _user_name(drive_c, parts[1]), *parts[2:])
        except ValueError:
            continue
        d = _case_path(drive_c, parts)
        if any(_inside(d, a) and _no_link_between(a, d) for a in allowed):
            out.append(d)
    return out


def _no_link_between(base: Path, d: Path) -> bool:
    """True if no path part from base down to d is a symlink and d resolves inside base."""
    try:
        rel = _lex(d).relative_to(_lex(base))
        d.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    cur = _lex(base)
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            return False
    return True


def _import_hub(src: Path, drive_c: Path, backup_dir: Path, allowed: list[Path],
                game: Game | None, exact: bool = False) -> tuple[Path, int]:
    marker = _read_marker(src) or {}
    other = None
    if game is not None and marker.get("game_id") not in (None, game.id):
        other = str(marker.get("game_name") or marker.get("game_id"))
    create = game is not None and _may_create(marker, game)
    user: Path | None = None
    with zipfile.ZipFile(src) as zf:
        items = []
        for info in _members(zf):
            if info.filename == MARKER:
                continue
            parts = PurePosixPath(info.filename.replace("\\", "/")).parts
            if parts[0].casefold() == "users":
                if len(parts) < 3:
                    raise ValueError(_("Arquivo de save inválido: {name}").format(name=info.filename))
                parts = ("users", _user_name(drive_c, parts[1]), *parts[2:])
                user = Path(drive_c) / "users" / parts[1]
            _check_parts(parts)
            items.append((_case_path(drive_c, parts), _zip_copier(zf, info)))

        def valid(dest: Path) -> bool:
            if _valid_dest(dest, allowed):
                return True
            return bool(create and user and _creatable_ok(dest, user, game, drive_c))
        return _commit(items, valid, allowed, drive_c, backup_dir, game, other,
                       prune_dirs=_prune_scope(marker, drive_c, allowed) if exact else None)


def import_zip(src: Path, drive_c: Path, backup_dir: Path, allowed: list[Path],
               game: Game | None = None, exact: bool = False) -> Path:
    return _import_hub(Path(src), drive_c, Path(backup_dir), allowed, game, exact)[0]


def restore_backup(path: Path, game: Game, cfg: Config) -> tuple[Path, int]:
    """Put a hub backup back exactly (files added since are removed, inside its dirs)."""
    return import_any(path, game, cfg, backup_dir_for(game, cfg), exact=True)


def import_any(src, game: Game, cfg: Config, backup_dir: Path,
               exact: bool = False) -> tuple[Path, int]:
    """src: a path, or a list of files. Returns (backup zip, files copied).
    exact (restore only): src must be one of this game's own backups."""
    if exact:
        one_src = Path(src[0] if isinstance(src, (list, tuple)) else src)
        if isinstance(src, (list, tuple)) and len(src) != 1 or not one_src.resolve().is_relative_to(
                backup_dir_for(game, cfg).resolve()):
            raise ValueError(_("Só dá para restaurar um backup guardado pelo Game Hub"))
    srcs = [Path(x) for x in (src if isinstance(src, (list, tuple)) else [src])]
    allowed = guess_save_dirs(game, cfg)
    one = srcs[0]
    if len(srcs) == 1 and one.is_file() and zipfile.is_zipfile(one) \
            and _read_marker(one) is not None:
        return _import_hub(one, cfg.drive_c, Path(backup_dir), allowed, game, exact)
    if exact:
        raise ValueError(_("Só dá para restaurar um backup guardado pelo Game Hub"))
    if not allowed:
        raise ValueError(_(NO_SAVE_MSG))
    target = allowed[0]
    items: list[tuple[Path, Callable]] = []
    zf = None
    try:
        if len(srcs) == 1 and one.is_file() and zipfile.is_zipfile(one):
            zf = zipfile.ZipFile(one)
            infos = [(i, PurePosixPath(i.filename.replace("\\", "/")))
                     for i in _members(zf)]
            infos = [(i, p) for i, p in infos if not _is_junk(p.parts)]
            tops = {p.parts[0] for _i, p in infos}
            strip = 0
            if len(tops) == 1 and all(len(p.parts) > 1 for _i, p in infos):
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
                    raise ValueError(_("Não achei o arquivo escolhido."))
                _check_parts((f.name,))
                items.append((_case_path(target, (f.name,)), _file_copier(f)))
        return _commit(items, lambda d: _valid_dest(d, allowed), allowed, cfg.drive_c,
                       Path(backup_dir), game)
    finally:
        if zf is not None:
            zf.close()


def backup_dir_for(game: Game, cfg: Config) -> Path:
    return cfg.data_dir / "save-backups" / game.id


def list_backups(game: Game, cfg: Config) -> list[Path]:
    """Pre-import backups of this game, newest first."""
    try:
        zips = [p for p in backup_dir_for(game, cfg).glob("*.zip") if p.is_file()]
    except OSError:
        return []
    return sorted(zips, key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)


def latest_backup(game: Game, cfg: Config) -> Path | None:
    found = list_backups(game, cfg)
    return found[0] if found else None


def backup_label(path: Path) -> str:
    """'05/12/2026 14:03:09' from a backup file name (falls back to the name)."""
    m = re.match(r"^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})", Path(path).name)
    if not m:
        return Path(path).stem
    y, mo, d, h, mi, se = m.groups()
    return f"{d}/{mo}/{y} {h}:{mi}:{se}"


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

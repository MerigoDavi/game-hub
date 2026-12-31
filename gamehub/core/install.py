"""Install pipeline (installer or portable) and first-run import."""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal

from gamehub.config import Config
from gamehub.core.bottles import Bottles
from gamehub.core.desktop import launcher_exec, remove_legacy, write_entry
from gamehub.core.detect import (
    Source,
    installer_type,
    is_generic_dir,
    safe_folder_name,
)
from gamehub.core.exefinder import pick_exe
from gamehub.core.gamesettings import program_options
from gamehub.core.library import Game, Library
from gamehub.core.safety import safe_rmtree
from gamehub.core.uninstall import is_shallow_dir, unity_save_dir
from gamehub.i18n import _

log = logging.getLogger(__name__)

INNO_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
POLL_INTERVAL = 2.0
STALL_GRACE = 300  # seconds before stall detection starts (silent runs only)
STALL_SECONDS = 300  # no target-size change for this long => installer is stuck
RELATED_SUFFIXES = {".bin", ".doi", ".dat", ".cab"}


LIVE = ("ok", "installing")  # entries whose folders are really in use


class InstallFailed(Exception):
    pass


class InstallCancelled(Exception):
    """The user cancelled the install; everything it made is already cleaned up."""


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise InstallCancelled()


@dataclass
class InstallPlan:
    source: Source
    name: str
    game_id: str
    target_dir: Path
    staged: Path | None = None  # the hub's own copy of the installer, from an earlier try


def retry_plan(plan: InstallPlan, staged: str | Path | None) -> InstallPlan:
    """Plan for the interactive retry: reuse (and keep tracking) the staged copy."""
    if not staged or not Path(staged).exists():
        return plan
    staged = Path(staged)
    s = plan.source
    exe = staged / Path(s.exe).name if staged.is_dir() else staged
    root = staged if staged.is_dir() else staged.parent
    return replace(plan, source=replace(s, root=root, exe=exe), staged=staged)


def silent_args(kind: Literal["inno", "nsis"], target_win: str) -> list[str]:
    if kind == "inno":
        return INNO_ARGS + [f"/DIR={target_win}"]
    return ["/S", f"/D={target_win}"]  # NSIS: /D must be last


def _cp(src: Path, dst: Path, cancel: threading.Event | None = None) -> None:
    _check_cancel(cancel)
    proc = subprocess.Popen(["cp", "-a", "--reflink=auto", str(src), str(dst)])
    try:
        while True:
            try:
                rc = proc.wait(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    proc.kill()
                    proc.wait()
                    raise InstallCancelled()
    except BaseException:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        raise
    if rc:
        raise subprocess.CalledProcessError(rc, proc.args)


def _unique_dir(parent: Path, name: str, claimed: set[Path] = frozenset()) -> Path:
    cand, n = parent / name, 2
    while cand.exists() or cand in claimed:
        cand = parent / f"{name} {n}"
        n += 1
    return cand


def installer_items(src: Source, root: Path) -> list[Path]:
    """Files of a generic folder that belong to the installer."""
    exe = Path(src.exe)
    exe = exe.parent.resolve() / exe.name
    return [f for f in sorted(root.iterdir())
            if f.is_file() and (f == exe or f.name.startswith(exe.stem)
                                or f.suffix.lower() in RELATED_SUFFIXES)]


def stage_installer(
    src: Source, cfg: Config, home: Path | None = None,
    cancel: threading.Event | None = None,
) -> tuple[Path, Path | None]:
    home = Path.home() if home is None else Path(home)
    # Resolve first: a symlinked source must be judged (and copied) by what it is.
    root = Path(src.root).resolve()
    exe = Path(src.exe)
    exe = exe.parent.resolve() / exe.name
    if root.is_relative_to(Path(cfg.installers_dir).resolve()):
        return exe, None
    cfg.installers_dir.mkdir(parents=True, exist_ok=True)
    generic = is_generic_dir(root, home)
    dest = _unique_dir(
        cfg.installers_dir, safe_folder_name(exe.stem if generic else root.name)
    )
    try:
        if generic:
            dest.mkdir()
            for f in installer_items(src, root):
                _cp(f, dest / f.name, cancel)
        else:
            _cp(root, dest, cancel)
    except BaseException:
        try:
            safe_rmtree(dest, cfg, staged={dest})
        except Exception:
            pass
        raise
    return dest / exe.name, dest


UNITY_RUNTIME = {"unityplayer.dll", "monobleedingedge", "unitycrashhandler64.exe",
                 "unitycrashhandler32.exe"}


def copy_portable(src: Source, target: Path, home: Path | None = None,
                  cancel: threading.Event | None = None) -> None:
    """Copy a portable game. From a generic folder (~/Downloads, ~) copy only the game's own
    files: the exe, anything sharing its name (e.g. <stem>_Data), Unity runtime and DLLs."""
    home = Path.home() if home is None else Path(home)
    root = Path(src.root).resolve()
    if not is_generic_dir(root, home.resolve()):
        _cp(root, target, cancel)
        return
    if src.exe is None:
        raise InstallFailed(_("Escolha a pasta do jogo, não uma pasta geral como Downloads"))
    target.mkdir()
    for f in portable_items(src, root):
        _cp(f, target / f.name, cancel)


def portable_items(src: Source, root: Path) -> list[Path]:
    """Entries of a generic folder that copy_portable takes (the game's own files)."""
    stem = Path(src.exe).stem
    out = []
    for f in sorted(root.iterdir()):
        name = f.name.lower()
        if (f.name.startswith(stem) or name in UNITY_RUNTIME
                or (f.is_file() and name.endswith(".dll"))):
            out.append(f)
    return out


def plan_install(src: Source, name: str, cfg: Config, lib: Library) -> InstallPlan:
    # also skip folders a library entry (e.g. a leftover failed card) still claims
    claimed = {Path(g.install_dir) for g in lib.games() if g.install_dir}
    target = _unique_dir(cfg.drive_c / "Games", safe_folder_name(name), claimed)
    return InstallPlan(src, name, lib.unique_id(name), target)


def _file_size(path: Path) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _dir_size(path: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for f in files:
            try:
                p = os.path.join(dirpath, f)
                if not os.path.islink(p):
                    total += os.path.getsize(p)
            except OSError:
                pass
    return total


def _snapshot_exes(drive_c: Path) -> set[Path]:
    found: set[Path] = set()
    for dirpath, dirs, files in os.walk(drive_c):
        if Path(dirpath) == drive_c:
            dirs[:] = [d for d in dirs if d.lower() not in ("windows", "users")]
        found.update(Path(dirpath) / f for f in files if f.lower().endswith(".exe"))
    return found


def _find_uninstaller(install_dir: Path) -> Path | None:
    base = len(install_dir.parts)
    for p in sorted(install_dir.rglob("*")):
        if (
            p.is_file()
            and p.name.lower().startswith("unins")
            and p.suffix.lower() == ".exe"
            and len(p.parts) - base <= 3
        ):
            return p
    return None


def _unique_program_name(name: str, bottles: Bottles) -> str:
    existing = {e.get("name") for e in bottles.programs().values()}
    cand, n = name, 2
    while cand in existing:
        cand = f"{name} {n}"
        n += 1
    return cand


def _activity_size(target: Path, cfg: Config | None) -> int:
    """Target dir plus the bottle's temp dirs: installers extract there first."""
    total = _dir_size(target) if target.exists() else 0
    if cfg is not None:
        temps = list((cfg.drive_c / "users").glob("*/AppData/Local/Temp"))
        temps.append(cfg.drive_c / "windows" / "temp")
        for t in temps:
            if t.is_dir():
                total += _dir_size(t)
    return total


def _wait_with_progress(
    proc, wait, target: Path, progress: Callable[[str, int | None], None],
    bottles: Bottles | None = None, stall: bool = False, cfg: Config | None = None,
    cancel: threading.Event | None = None,
) -> int:
    stop = threading.Event()
    stalled = threading.Event()
    cancelled = threading.Event()

    def kill_installer() -> None:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        if bottles is not None:
            try:
                bottles.stop()
            except Exception:
                pass

    def poll() -> None:
        start = time.monotonic()
        last_size: int | None = None
        last_change = start
        while not stop.wait(POLL_INTERVAL):
            if proc.poll() is not None:
                break
            if cancel is not None and cancel.is_set():
                cancelled.set()
                kill_installer()
                break
            size = _dir_size(target) if target.exists() else 0
            progress(_("Instalando…"), size)
            now = time.monotonic()
            activity = _activity_size(target, cfg) if stall else size
            if activity != last_size:
                last_size, last_change = activity, now
            if stall and now - start >= STALL_GRACE and now - last_change >= STALL_SECONDS:
                stalled.set()
                kill_installer()
                break

    t = threading.Thread(target=poll, daemon=True)
    t.start()
    try:
        rc = wait(proc)
    finally:
        stop.set()
        t.join(timeout=5)
        if stalled.is_set() or cancelled.is_set():
            t.join()  # let bottles.stop() finish so it can't kill a quick retry
    if cancelled.is_set() or (cancel is not None and cancel.is_set()):
        raise InstallCancelled()
    if stalled.is_set():
        raise InstallFailed(_("A instalação automática travou"))
    return rc


def run_install(
    plan: InstallPlan,
    *,
    cfg: Config,
    lib: Library,
    bottles: Bottles,
    progress: Callable[[str, int | None], None],
    interactive: bool = False,
    wait: Callable[[subprocess.Popen], int] = lambda p: p.wait(),
    home: Path | None = None,
    cancel: threading.Event | None = None,
) -> Game | list[Path]:
    src = plan.source
    game = Game(
        id=plan.game_id,
        name=plan.name,
        bottle=cfg.bottle,
        program_name=_unique_program_name(plan.name, bottles),
        exe_path="",
        install_dir=str(plan.target_dir),
        kind=src.kind,
        status="installing",
    )
    lib.add(game)
    lib.save()
    try:
        _check_cancel(cancel)
        before: set[Path] = set()
        if src.kind == "installer":
            staged_exe, copy = stage_installer(src, cfg, cancel=cancel)
            known = copy or plan.staged
            game.staged_installer = str(known) if known else None
            lib.save()
            args: list[str] = []
            if not interactive:
                kind = installer_type(staged_exe)
                if kind:
                    args = silent_args(kind, bottles.host_to_win(plan.target_dir))
            before = _snapshot_exes(cfg.drive_c)
            proc = bottles.run_installer(staged_exe, args)
            try:
                _wait_with_progress(proc, wait, plan.target_dir, progress,
                                    bottles=bottles, stall=not interactive and bool(args),
                                    cfg=cfg, cancel=cancel)
            finally:
                try:
                    bottles.forget_installers()
                except OSError:
                    pass  # a leftover entry is dropped by the next install
        else:
            progress(_("Copiando…"), None)
            plan.target_dir.parent.mkdir(parents=True, exist_ok=True)
            copy_portable(src, plan.target_dir, home, cancel)

        _check_cancel(cancel)  # last chance: past here the install is committed
        picked = pick_exe(plan.target_dir, plan.name) if plan.target_dir.exists() else None
        if picked is None and src.kind == "installer":
            new = [
                p for p in _snapshot_exes(cfg.drive_c) - before
                if not p.name.lower().startswith("unins")
            ]
            if new:
                parent = Path(os.path.commonpath([str(p.parent) for p in new]))
                # rank only what this install created: never a game that was already there
                picked = pick_exe(parent, plan.name, only=set(new))
        if picked is None:
            raise InstallFailed(_("A instalação automática não funcionou"))
        if isinstance(picked, list):
            return picked
        return finish_install(plan, picked, cfg=cfg, lib=lib, bottles=bottles)
    except InstallCancelled:
        _undo_install(plan, game, cfg=cfg, lib=lib)
        raise
    except Exception as e:
        game.status = "failed"
        lib.update(game)
        lib.save()
        if isinstance(e, InstallFailed):
            raise
        raise InstallFailed(str(e)) from e


def _undo_install(
    plan: InstallPlan, game: Game, *, cfg: Config, lib: Library
) -> None:
    """Remove everything a cancelled install made. The user's own files are never touched.
    The bottle is not stopped here: only the installer-wait path started a process."""
    staged = {Path(p) for p in (game.staged_installer, plan.staged) if p}
    for path in (*staged, plan.target_dir):
        try:
            if os.path.lexists(path):
                safe_rmtree(path, cfg, staged=staged)
        except Exception as e:
            log.warning("Não deu para limpar %s: %s", path, e)
    try:
        lib.remove(game.id)
        lib.save()
    except Exception as e:
        log.warning("Não deu para tirar %s da biblioteca: %s", game.id, e)


def game_root(exe: Path, games_dir: Path) -> Path:
    """First-level folder under games_dir that holds exe; exe.parent when exe is elsewhere."""
    exe, games_dir = Path(exe), Path(games_dir)
    if exe.is_relative_to(games_dir):
        parts = exe.relative_to(games_dir).parts
        if len(parts) > 1:
            return games_dir / parts[0]
    return exe.parent


def finish_install(
    plan: InstallPlan, exe: Path, *, cfg: Config, lib: Library, bottles: Bottles
) -> Game:
    try:
        return _finish_install(plan, exe, cfg=cfg, lib=lib, bottles=bottles)
    except Exception as e:
        game = lib.get(plan.game_id)
        if game is not None:
            game.status = "failed"
            lib.update(game)
            lib.save()
        if isinstance(e, InstallFailed):
            raise
        raise InstallFailed(str(e)) from e


def _finish_install(
    plan: InstallPlan, exe: Path, *, cfg: Config, lib: Library, bottles: Bottles
) -> Game:
    game = lib.get(plan.game_id)
    exe = Path(exe)
    install_dir = game_root(exe, cfg.drive_c / "Games")
    if install_dir == cfg.drive_c / "Games":
        raise InstallFailed(_("Esse executável está solto na pasta de jogos"))
    other = lib.overlapping(game.id, install_dir, LIVE)
    if other is not None:
        raise InstallFailed(_("Esse executável fica na pasta de outro jogo ({name})").format(name=other.name))
    bottles.add_program(game.program_name, exe)
    try:
        if not bottles.set_program_options(
            game.program_name, program_options(game.settings)
        ):
            log.warning("Programa %s não achado no bottle.yml", game.program_name)
    except Exception as e:  # options are best-effort; the install itself succeeded
        log.warning("Não deu para aplicar as opções de %s: %s", game.program_name, e)
    game.exe_path = str(exe)
    game.install_dir = str(install_dir)
    shallow = is_shallow_dir(install_dir, cfg.drive_c)  # shared folder: not ours to scan
    unins = (_find_uninstaller(install_dir)
             if game.kind == "installer" and not shallow else None)
    game.uninstaller = str(unins) if unins else None
    save = None if shallow else unity_save_dir(install_dir, cfg.drive_c)
    game.save_dir = str(save) if save else None
    game.size_bytes = _file_size(exe) if shallow else _dir_size(install_dir)
    game.installed_at = datetime.now().isoformat()
    if game.staged_installer:
        safe_rmtree(
            Path(game.staged_installer), cfg, staged={Path(game.staged_installer)}
        )
        game.staged_installer = None
    game.status = "ok"
    write_entry(game, launcher_exec(game.id), game.art.cover, cfg.apps_dir)
    lib.update(game)
    lib.save()
    return game


def import_existing(cfg: Config, lib: Library, bottles: Bottles) -> list[Game]:
    if lib.meta.get("imported"):
        return []
    known = {g.program_name for g in lib.games()}
    new: list[Game] = []
    for entry in bottles.programs().values():
        name = entry.get("name")
        if not name or name in known:
            continue
        folder = Path(entry["folder"])
        shallow = is_shallow_dir(folder, cfg.drive_c)
        unins = _find_uninstaller(folder) if folder.is_dir() and not shallow else None
        save = None if shallow else unity_save_dir(folder, cfg.drive_c)
        game = Game(
            id=lib.unique_id(name),
            name=name,
            bottle=cfg.bottle,
            program_name=name,
            exe_path=entry["path"],
            install_dir=str(folder),
            kind="installer" if unins else "portable",
            uninstaller=str(unins) if unins else None,
            installed_at=datetime.now().isoformat(),
            size_bytes=(_file_size(Path(entry["path"])) if shallow else _dir_size(folder)),
            save_dir=str(save) if save else None,
            status="ok",
        )
        lib.add(game)
        write_entry(game, launcher_exec(game.id), None, cfg.apps_dir)
        new.append(game)
        known.add(name)
    remove_legacy(cfg.apps_dir)
    lib.meta["imported"] = True
    lib.save()
    return new

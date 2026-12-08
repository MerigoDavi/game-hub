from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

from gamehub.config import Config
from gamehub.core.bottles import Bottles
from gamehub.core.desktop import remove_entry
from gamehub.core.library import Game, Library
from gamehub.core.safety import safe_rmtree
from gamehub.i18n import _

INNO_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES"]


def _safe_component(name: str) -> bool:
    if not name or name in (".", ".."):
        return False
    if any(c in name for c in ("/", "\\", "\0", ":")):
        return False
    return not Path(name).is_absolute()


def is_shallow_dir(install_dir: Path, drive_c: Path) -> bool:
    """True when install_dir sits at (or directly under) the top of drive_c, e.g. the
    exe lives straight in "Program Files": the folder is shared with other apps."""
    try:
        return len(Path(install_dir).relative_to(Path(drive_c)).parts) < 2
    except ValueError:
        return False


def unity_save_dir(install_dir: Path, drive_c: Path) -> Path | None:
    install_dir = Path(install_dir)
    try:
        infos = sorted(install_dir.glob("*_Data/app.info"))
    except OSError:
        return None
    if not infos:
        return None
    try:
        text = infos[0].read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return None
    company, product = lines[0].strip(), lines[1].strip()
    if not (_safe_component(company) and _safe_component(product)):
        return None
    try:
        users = sorted(
            p for p in (Path(drive_c) / "users").iterdir()
            if p.is_dir() and p.name != "Public"
        )
    except OSError:
        return None
    if not users:
        return None
    locallow = users[0] / "AppData" / "LocalLow"
    path = locallow / company / product
    try:
        rel = path.resolve().relative_to(locallow.resolve())
    except (OSError, ValueError):
        return None
    if len(rel.parts) != 2:
        return None
    return path


def uninstall(
    game: Game,
    *,
    cfg: Config,
    lib: Library,
    bottles: Bottles,
    delete_saves: bool,
    wait_uninstaller: Callable[[subprocess.Popen], int] = lambda p: p.wait(timeout=600),
) -> list[str]:
    warnings: list[str] = []
    install_dir = Path(game.install_dir)
    # Never touch a folder that is (or holds, or sits inside) another game's folder.
    shared = lib.overlapping(game.id, install_dir, ("ok", "installing")) is not None
    if shared:
        warnings.append(_("A pasta deste jogo é de outro jogo também; ela não foi apagada."))

    # Resolve save dir before the folder is deleted.
    save_dir: Path | None = None
    if delete_saves and not shared:
        if game.save_dir:
            save_dir = Path(game.save_dir)
        elif install_dir.exists():
            try:
                save_dir = unity_save_dir(install_dir, cfg.drive_c)
            except Exception:
                save_dir = None

    still_running = False
    if game.uninstaller and not shared and is_shallow_dir(install_dir, cfg.drive_c):
        game.uninstaller = None  # never run an uninstaller that may belong to another app
    if game.uninstaller and not shared:
        fail = _("O desinstalador do jogo falhou; removendo a pasta mesmo assim.")
        proc = None
        try:
            if not Path(game.uninstaller).is_file():
                warnings.append(
                    _("O desinstalador do jogo não foi encontrado; removendo a pasta mesmo assim.")
                )
            else:
                proc = bottles.run_exe(Path(game.uninstaller), INNO_ARGS)
                if wait_uninstaller(proc) != 0:
                    warnings.append(fail)
        except Exception:
            if proc is None:
                warnings.append(fail)
            else:  # e.g. timed out: it may still be running inside Wine
                still_running = True
                warnings.append(_("O desinstalador do jogo ainda está rodando; "
                                  "a pasta não foi apagada."))
                try:
                    proc.kill()
                except Exception:
                    pass

    def step(msg: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except Exception:
            warnings.append(msg)

    if not shared and not still_running:
        step(_("Não foi possível remover a pasta do jogo."),
             lambda: safe_rmtree(install_dir, cfg))
    if save_dir is not None:
        step(_("Não foi possível remover os saves do jogo."),
             lambda: safe_rmtree(save_dir, cfg, allow_save_dir=True))
    step(_("Não foi possível remover o programa do Bottles."),
         lambda: bottles.remove_program(game.program_name))
    step(_("Não foi possível remover o atalho do jogo."),
         lambda: remove_entry(game.id, cfg.apps_dir))
    step(_("Não foi possível remover a arte do jogo."),
         lambda: safe_rmtree(cfg.art_dir / game.id, cfg))
    step(_("Não foi possível atualizar a biblioteca."),
         lambda: (lib.remove(game.id), lib.save()))
    return warnings

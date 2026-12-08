"""Find out why a game closed right away: read its logs and suggest fixes."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from gamehub.config import Config
from gamehub.core.bottles import log_name
from gamehub.core.library import Game
from gamehub.i18n import _

MAX_HINTS = 4
_DLL = re.compile(r"err:module:import_dll\s+Library\s+(\S+\.dll)|could not load .*?(\S+\.dll)",
                  re.IGNORECASE)


@dataclass
class Hint:
    title: str
    fix: str


def _dll_fix(dll: str) -> str:
    low = dll.lower()
    if low.startswith(("vcruntime", "msvcp", "vcomp", "concrt")):
        return _("Instale o Visual C++ em Preferências da garrafa")
    if low.startswith("d3dx9_"):
        return _("Instale o DirectX 9 em Preferências da garrafa")
    if low.startswith("mscoree"):
        return _("Instale o .NET em Preferências da garrafa")
    return _("Instale as dependências do jogo em Preferências da garrafa")


WINDOW_BYTES = 256 * 1024
MAX_LINE = 2000
GENERIC_STEMS = ("launcher", "game", "start", "unitycrashhandler", "setup")


def _tail(path: Path, lines: int) -> str:
    """Last `lines` lines of a possibly huge log, reading only its final bytes."""
    try:
        with open(path, "rb") as fh:
            size = fh.seek(0, 2)
            start = max(0, size - WINDOW_BYTES)
            fh.seek(start)
            raw = fh.read()
    except OSError:
        return ""
    text = raw.replace(b"\x00", b"").decode("utf-8", errors="replace")
    parts = text.splitlines()
    if start > 0 and parts:
        parts = parts[1:]  # first line is cut in the middle
    return "\n".join(line[:MAX_LINE] for line in parts[-lines:])


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _matches(product: str, game: Game) -> bool:
    prod = _norm(product)
    if not prod:
        return False
    name = _norm(game.name)
    if prod == name or (len(prod) >= 5 and prod in name):
        return True
    stem = _norm(Path(game.exe_path.replace("\\", "/")).stem)
    return len(stem) >= 5 and not stem.startswith(GENERIC_STEMS) and (
        prod == stem or prod in stem)


def collect(game: Game, cfg: Config, tail_lines: int = 200) -> list[tuple[str, str]]:
    """(label, text) for the Hub's launch log and the Unity Player.log, if any."""
    found: list[tuple[str, str]] = []
    log = cfg.data_dir / "logs" / f"{log_name(game.program_name)}.log"
    text = _tail(log, tail_lines) if log.is_file() else ""
    if text.strip():
        found.append((_("Registro de abertura"), text))
    for player in sorted((cfg.drive_c / "users").glob("*/AppData/LocalLow/*/*/Player.log")):
        if _matches(player.parent.name, game):  # product folder only, never the company
            text = _tail(player, tail_lines)
            if text.strip():
                found.append((_("Registro do Unity"), text))
    return found


def hints(texts: list[str]) -> list[Hint]:
    blob = "\n".join(texts)
    out: list[Hint] = []

    def add(title: str, fix: str) -> None:
        if all(h.title != title for h in out):
            out.append(Hint(title, fix))

    for m in _DLL.finditer(blob):
        dll = m.group(1) or m.group(2)
        add(_("Falta a DLL {dll}").format(dll=dll), _dll_fix(dll))
    if re.search(r"mscoree|\bCLR\b|\.NET Framework", blob):
        add(_("Falta o .NET"), _("Instale o .NET em Preferências da garrafa"))
    if re.search(r"vkCreateInstance|VK_ERROR_INCOMPATIBLE_DRIVER|DXVK.*Failed", blob):
        add(_("Placa de vídeo ou Vulkan não respondeu"),
            _("Desligue o DXVK nas Propriedades do jogo"))
    if re.search(r"(Unarc|ISDone)[^\n]*\bCRC\b|\bCRC\b[^\n]*(Unarc|ISDone)", blob):
        add(_("A instalação do repack deu erro de CRC"),
            _("Instale de novo usando o runner do sistema (sys-wine)"))
    if re.search(r"Crash!!!|Fallback handler could not load library", blob):
        add(_("O Unity fechou com erro"),
            _("Tente outro monitor, ou desligue o DXVK nas Propriedades do jogo"))
    return out[:MAX_HINTS]

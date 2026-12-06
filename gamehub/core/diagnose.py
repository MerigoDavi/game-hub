"""Find out why a game closed right away: read its logs and suggest fixes."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from gamehub.config import Config
from gamehub.core.bottles import _log_name
from gamehub.core.library import Game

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
        return "Instale o Visual C++ em Preferências da garrafa"
    if low.startswith("d3dx9_"):
        return "Instale o DirectX 9 em Preferências da garrafa"
    if low.startswith("mscoree"):
        return "Instale o .NET em Preferências da garrafa"
    return "Instale as dependências do jogo em Preferências da garrafa"


def _tail(path: Path, lines: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def collect(game: Game, cfg: Config, tail_lines: int = 200) -> list[tuple[str, str]]:
    """(label, text) for the Hub's launch log and the Unity Player.log, if any."""
    found: list[tuple[str, str]] = []
    log = cfg.data_dir / "logs" / f"{_log_name(game.program_name)}.log"
    text = _tail(log, tail_lines) if log.is_file() else ""
    if text.strip():
        found.append(("Registro de abertura", text))
    wanted = {n for n in (_norm(game.name), _norm(game.program_name),
                          _norm(Path(game.exe_path.replace("\\", "/")).stem)) if n}
    low_local = cfg.drive_c / "users"
    for player in sorted(low_local.glob("*/AppData/LocalLow/*/*/Player.log")):
        names = {_norm(player.parent.name), _norm(player.parent.parent.name)} - {""}
        if any(n in w or w in n for n in names for w in wanted):
            text = _tail(player, tail_lines)
            if text.strip():
                found.append(("Registro do Unity", text))
    return found


def hints(texts: list[str]) -> list[Hint]:
    blob = "\n".join(texts)
    out: list[Hint] = []

    def add(title: str, fix: str) -> None:
        if all(h.title != title for h in out):
            out.append(Hint(title, fix))

    for m in _DLL.finditer(blob):
        dll = m.group(1) or m.group(2)
        add(f"Falta a DLL {dll}", _dll_fix(dll))
    if re.search(r"mscoree|CLR|\.NET Framework", blob):
        add("Falta o .NET", "Instale o .NET em Preferências da garrafa")
    if re.search(r"vkCreateInstance|VK_ERROR_INCOMPATIBLE_DRIVER|DXVK.*Failed", blob):
        add("Placa de vídeo ou Vulkan não respondeu",
            "Desligue o DXVK nas Propriedades do jogo")
    if re.search(r"Unarc|ISDone|CRC", blob):
        add("A instalação do repack deu erro de CRC",
            "Instale de novo usando o runner do sistema (sys-wine)")
    if re.search(r"Crash!!!|Fallback handler could not load library", blob):
        add("O Unity fechou com erro",
            "Tente outro monitor, ou desligue o DXVK nas Propriedades do jogo")
    return out[:MAX_HINTS]

from __future__ import annotations

import re

from gamehub.core.library import GameSettings
from gamehub.i18n import _

_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def program_options(s: GameSettings) -> dict:
    env = dict(s.env)
    if s.mangohud:
        env["MANGOHUD"] = "1"
    return {
        "gamemode": s.gamemode,
        "discrete_gpu": s.discrete_gpu,
        "dxvk": s.dxvk,
        "vkd3d": s.vkd3d,
        "fsr": s.fsr,
        "environment": env,
        "arguments": s.args,
        "arguments_enabled": bool(s.args.strip()),
    }


def settings_from_program(entry: dict) -> GameSettings:
    """What Bottles already has for a program, as hub settings (v0.1 games have no stored ones)."""
    out = GameSettings()
    if not isinstance(entry, dict):
        return out
    for key in ("gamemode", "discrete_gpu", "dxvk", "vkd3d", "fsr"):
        if isinstance(entry.get(key), bool):
            setattr(out, key, entry[key])
    env = entry.get("environment")
    if isinstance(env, dict):
        env = {str(k): str(v) for k, v in env.items()}
        out.mangohud = env.pop("MANGOHUD", None) == "1"
        out.env = env
    args = entry.get("arguments")
    if isinstance(args, str):
        out.args = args
    return out


def parse_env(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not _KEY.match(key):
            raise ValueError(_("Linha inválida: {line}").format(line=line))
        out[key] = value.strip()
    return out

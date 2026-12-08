"""Max-performance defaults for the games bottle. Additive only: never turns anything off."""
from __future__ import annotations

from pathlib import Path

from gamehub.core.bottles import Bottles
from gamehub.i18n import _

WANTED_ENV = {"WINE_LARGE_ADDRESS_AWARE": "1"}


def wanted_params(has_ntsync: bool) -> dict[str, object]:
    return {"gamemode": True, "discrete_gpu": True, "dxvk": True, "vkd3d": True,
            "sync": "ntsync" if has_ntsync else "fsync"}


def missing(bottle_data: dict, has_ntsync: bool, first: bool = True) -> tuple[dict, dict]:
    """first: the profile is being applied to this bottle for the first time. Afterwards
    only keys truly absent are filled: a setting the user turned off is never flipped back."""
    current = bottle_data.get("Parameters")
    envs = bottle_data.get("Environment_Variables")
    current = current if isinstance(current, dict) else {}
    envs = envs if isinstance(envs, dict) else {}
    params: dict[str, object] = {}
    for key, want in wanted_params(has_ntsync).items():
        have = current.get(key)
        if not first:
            if key not in current:
                params[key] = want
        elif key == "sync":
            if have in (None, "wine"):
                params[key] = want
        elif not have:
            params[key] = want
    env = {k: v for k, v in WANTED_ENV.items() if k not in envs}
    return params, env


def apply(bottles: Bottles, has_ntsync: bool | None = None, first: bool = True) -> bool:
    if has_ntsync is None:
        has_ntsync = Path("/dev/ntsync").exists()
    data = bottles.bottle_data()
    if not data:
        return False  # missing or unreadable bottle.yml: change nothing
    params, env = missing(data, has_ntsync, first)
    if params or env:
        bottles.backup_yml()  # one backup of the original, before the first edit
    if params:
        bottles.edit_params(params)
    for key, value in env.items():
        bottles.add_env(key, value)
    return bool(params or env)


def main() -> int:
    from gamehub.config import load_config

    try:
        changed = apply(Bottles(load_config()))
        print(_("Garrafa ajustada para desempenho máximo.") if changed
              else _("Garrafa já estava no desempenho máximo."))
    except Exception as exc:  # setup must go on
        print(_("Não consegui ajustar a garrafa: {exc}").format(exc=exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

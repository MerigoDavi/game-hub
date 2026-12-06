from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BOTTLE = "Jogos"


@dataclass(frozen=True)
class Config:
    bottle: str
    bottles_root: Path
    installers_dir: Path
    data_dir: Path
    apps_dir: Path
    config_file: Path
    saves_sync_dir: Path | None = None

    @property
    def bottle_dir(self) -> Path:
        return self.bottles_root / self.bottle

    @property
    def drive_c(self) -> Path:
        return self.bottle_dir / "drive_c"

    @property
    def bottle_yml(self) -> Path:
        return self.bottle_dir / "bottle.yml"

    @property
    def library_file(self) -> Path:
        return self.data_dir / "library.json"

    @property
    def art_dir(self) -> Path:
        return self.data_dir / "art"


def _opt_path(value) -> Path | None:
    return Path(value).expanduser() if isinstance(value, str) and value.strip() else None


def save_overrides(config_file: Path, **changes) -> None:
    """Update keys in config.json atomically, keeping every other key. None removes a key."""
    import os
    try:
        data = json.loads(Path(config_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = str(value)
    config_file = Path(config_file)
    config_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = config_file.with_name(config_file.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, config_file)


def load_config(home: Path | None = None, errors: list[str] | None = None) -> Config:
    """Load config from ~/.config/game-hub/config.json, falling back to defaults.

    A corrupt file is ignored (defaults are used) and a message is appended to `errors`."""
    home = Path.home() if home is None else Path(home)
    config_file = home / ".config/game-hub/config.json"

    overrides: dict = {}
    if config_file.is_file():
        try:
            overrides = json.loads(config_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            overrides = None
        if not isinstance(overrides, dict):
            overrides = {}
            if errors is not None:
                errors.append("O config.json do Game Hub é inválido; usando o padrão.")

    def pick(key: str, default: Path) -> Path:
        return Path(overrides[key]).expanduser() if key in overrides else default

    return Config(
        bottle=overrides.get("bottle", DEFAULT_BOTTLE),
        bottles_root=pick(
            "bottles_root",
            home / ".var/app/com.usebottles.bottles/data/bottles/bottles",
        ),
        installers_dir=pick("installers_dir", home / "Games/Instaladores"),
        data_dir=pick("data_dir", home / ".local/share/game-hub"),
        apps_dir=pick("apps_dir", home / ".local/share/applications"),
        config_file=config_file,
        saves_sync_dir=_opt_path(overrides.get("saves_sync_dir")),
    )

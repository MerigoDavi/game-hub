from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from gamehub import i18n
from gamehub.i18n import _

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
    steamgriddb_key: str | None = None
    check_updates: bool = True
    steam_api_key: str | None = None
    language: str | None = None  # "pt" / "en"; None follows the system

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

    @property
    def achievements_dir(self) -> Path:
        return self.data_dir / "achievements"


def _opt_path(value) -> Path | None:
    return Path(value).expanduser() if isinstance(value, str) and value.strip() else None


def save_overrides(config_file: Path, **changes) -> None:
    """Update keys in config.json atomically, keeping every other key. None removes a key.

    Raises ValueError (and writes nothing) when an existing file can't be read or parsed."""
    import os
    import tempfile
    config_file = Path(config_file)
    data: dict = {}
    if config_file.exists():
        try:
            data = json.loads(config_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(_("config.json ilegível")) from exc
        if not isinstance(data, dict):
            raise ValueError(_("config.json inválido"))
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = str(value) if isinstance(value, Path) else value
    config_file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=config_file.name + ".", suffix=".tmp",
                               dir=config_file.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, config_file)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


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
                errors.append(_("O config.json do Game Hub é inválido; usando o padrão."))

    language = overrides.get("language") if overrides.get("language") in i18n.LANGUAGES else None
    i18n.set_language(language)  # every entry point loads the config first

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
        steamgriddb_key=(overrides.get("steamgriddb_key").strip() or None)
        if isinstance(overrides.get("steamgriddb_key"), str) else None,
        check_updates=overrides.get("check_updates") is not False,
        steam_api_key=(overrides.get("steam_api_key").strip() or None)
        if isinstance(overrides.get("steam_api_key"), str) else None,
        language=language,
    )

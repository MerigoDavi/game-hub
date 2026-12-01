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


def load_config(home: Path | None = None) -> Config:
    """Load config from ~/.config/game-hub/config.json, falling back to defaults."""
    home = Path.home() if home is None else Path(home)
    config_file = home / ".config/game-hub/config.json"

    overrides: dict = {}
    if config_file.is_file():
        overrides = json.loads(config_file.read_text(encoding="utf-8"))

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
    )

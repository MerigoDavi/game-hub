import pytest

from gamehub.config import Config


@pytest.fixture
def cfg(tmp_path):
    bottles_root = tmp_path / "bottles"
    config = Config(
        bottle="Jogos",
        bottles_root=bottles_root,
        installers_dir=tmp_path / "installers",
        data_dir=tmp_path / "data",
        apps_dir=tmp_path / "apps",
        config_file=tmp_path / "config.json",
    )
    config.drive_c.mkdir(parents=True)
    return config

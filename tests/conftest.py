import pytest

from gamehub.config import Config


@pytest.fixture(autouse=True)
def _pt_locale(monkeypatch):
    from gamehub import i18n
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "pt_BR.UTF-8")
    i18n.set_language(None)
    i18n.reset()
    yield
    i18n.set_language(None)
    i18n.reset()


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

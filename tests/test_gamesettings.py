import pytest

from gamehub.core.gamesettings import parse_env, program_options
from gamehub.core.library import GameSettings


def test_program_options_mapping():
    s = GameSettings(fsr=True, env={"A": "1"}, args=" -windowed ")
    o = program_options(s)
    assert set(o) == {"gamemode", "discrete_gpu", "dxvk", "vkd3d", "fsr",
                      "environment", "arguments", "arguments_enabled"}
    assert o["fsr"] is True and o["environment"] == {"A": "1"}
    assert o["arguments_enabled"] is True
    assert program_options(GameSettings())["arguments_enabled"] is False


def test_mangohud_adds_env():
    s = GameSettings(mangohud=True, env={"A": "1"})
    assert program_options(s)["environment"] == {"A": "1", "MANGOHUD": "1"}
    assert s.env == {"A": "1"}


def test_parse_env_valid_and_invalid():
    assert parse_env("# c\n\nA=1\n B = x=y \n") == {"A": "1", "B": "x=y"}
    for bad in ("nada", "1A=x", "=x", "A B=1"):
        with pytest.raises(ValueError, match="Linha inválida"):
            parse_env(bad)


def test_settings_from_program_seeds_from_bottles():
    from gamehub.core.gamesettings import settings_from_program
    s = settings_from_program({"gamemode": False, "dxvk": True, "fsr": True,
                               "environment": {"A": "1", "MANGOHUD": "1"},
                               "arguments": "-windowed"})
    assert s.gamemode is False and s.fsr is True and s.mangohud is True
    assert s.env == {"A": "1"} and s.args == "-windowed"
    assert program_options(s)["environment"] == {"A": "1", "MANGOHUD": "1"}
    assert settings_from_program({"arguments": 5, "environment": "x"}) == GameSettings()

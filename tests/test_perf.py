import subprocess

import yaml

from gamehub.core import perf
from gamehub.core.bottles import Bottles


def test_wanted_params_ntsync_and_fsync():
    assert perf.wanted_params(True) == {
        "gamemode": True, "discrete_gpu": True, "dxvk": True, "vkd3d": True, "sync": "ntsync"}
    assert perf.wanted_params(False)["sync"] == "fsync"


def test_missing_never_downgrades():
    params, env = perf.missing({"Parameters": {"sync": "ntsync", "gamemode": True}}, False)
    assert "sync" not in params and "gamemode" not in params
    assert params["dxvk"] is True
    assert env == perf.WANTED_ENV


def test_missing_wine_sync_is_upgraded_and_false_bool_is_set():
    params, _ = perf.missing({"Parameters": {"sync": "wine", "dxvk": False}}, True)
    assert params["sync"] == "ntsync" and params["dxvk"] is True


def test_missing_respects_existing_env():
    _, env = perf.missing({"Environment_Variables": {"WINE_LARGE_ADDRESS_AWARE": "0"}}, True)
    assert env == {}


def _bottles(cfg):
    calls = []
    cfg.bottle_yml.write_text(yaml.safe_dump({"Parameters": {}}), encoding="utf-8")

    def runner(argv):
        calls.append(argv[4:])
        data = yaml.safe_load(cfg.bottle_yml.read_text())
        for i, a in enumerate(argv):
            if a == "--params":
                k, v = argv[i + 1].split(":")
                data["Parameters"][k] = True if v == "true" else False if v == "false" else v
            if a == "--env-var":
                k, v = argv[i + 1].split("=")
                data.setdefault("Environment_Variables", {})[k] = v
        cfg.bottle_yml.write_text(yaml.safe_dump(data))
        return subprocess.CompletedProcess(argv, 0, "", "")

    return Bottles(cfg, runner), calls


def test_apply_calls_cli_per_key(cfg):
    b, calls = _bottles(cfg)
    assert perf.apply(b, has_ntsync=False) is True
    assert ["edit", "-b", "Jogos", "--params", "gamemode:true"] in calls
    assert ["edit", "-b", "Jogos", "--params", "sync:fsync"] in calls
    assert ["edit", "-b", "Jogos", "--env-var", "WINE_LARGE_ADDRESS_AWARE=1"] in calls
    n = len(calls)
    assert perf.apply(b, has_ntsync=False) is False
    assert len(calls) == n


def test_apply_backs_up_original_once(cfg):
    b, _ = _bottles(cfg)
    original = cfg.bottle_yml.read_text()
    perf.apply(b, has_ntsync=True)
    bak = cfg.bottle_yml.with_name(cfg.bottle_yml.name + ".gamehub.bak")
    assert bak.read_text() == original


def test_missing_non_dict_sections_are_empty():
    params, env = perf.missing({"Parameters": "x", "Environment_Variables": []}, True)
    assert params["dxvk"] is True and env == perf.WANTED_ENV


def test_missing_after_first_never_flips_existing_false():
    params, env = perf.missing({"Parameters": {"dxvk": False, "gamemode": False,
                                               "sync": "wine"}}, True, first=False)
    assert "dxvk" not in params and "gamemode" not in params and "sync" not in params
    assert params["vkd3d"] is True and params["discrete_gpu"] is True  # truly absent: filled
    assert env == perf.WANTED_ENV


def test_apply_not_first_leaves_user_off_settings(cfg):
    b, calls = _bottles(cfg)
    cfg.bottle_yml.write_text(yaml.safe_dump({"Parameters": {
        "gamemode": False, "discrete_gpu": True, "dxvk": True, "vkd3d": True, "sync": "fsync"},
        "Environment_Variables": {"WINE_LARGE_ADDRESS_AWARE": "1"}}), encoding="utf-8")
    assert perf.apply(b, has_ntsync=False, first=False) is False
    assert calls == []

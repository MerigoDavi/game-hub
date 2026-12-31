import json
import subprocess
import sys

import pytest

from gamehub.core import steamunlock as su


def _acf(appid, name):
    return f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n}}\n'


def _root(tmp_path, extra_lib=None):
    root = tmp_path / "Steam"
    apps = root / "steamapps"
    apps.mkdir(parents=True)
    vdf = '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n' % root
    if extra_lib:
        vdf += '\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n' % extra_lib
    (apps / "libraryfolders.vdf").write_text(vdf + "}\n")
    return root


def test_parse_manifest_skips_tools():
    assert su.parse_manifest(_acf(1578650, "Citizen Sleeper")) == su.SteamGame(1578650, "Citizen Sleeper")
    assert su.parse_manifest(_acf(1, "Proton 9.0 (Beta)")) is None
    assert su.parse_manifest(_acf(2, "Steam Linux Runtime 3.0 (sniper)")) is None
    assert su.parse_manifest(_acf(3, "Steamworks Common Redistributables")) is None
    assert su.parse_manifest("garbage") is None


def test_installed_games_reads_every_library(tmp_path):
    other = tmp_path / "Disk2"
    (other / "steamapps").mkdir(parents=True)
    root = _root(tmp_path, extra_lib=other)
    (root / "steamapps" / "appmanifest_1578650.acf").write_text(_acf(1578650, "Citizen Sleeper"))
    (root / "steamapps" / "appmanifest_1.acf").write_text(_acf(1, "Proton 9.0"))
    (other / "steamapps" / "appmanifest_3224600.acf").write_text(_acf(3224600, "Am I Nima"))
    games = su.installed_games([root])
    assert [g.name for g in games] == ["Am I Nima", "Citizen Sleeper"]


def test_find_lib_in_proton(tmp_path):
    root = _root(tmp_path)
    assert su.find_lib([root]) is None
    lib = root / "steamapps" / "common" / "Proton 9.0" / "files" / "lib64"
    lib.mkdir(parents=True)
    (lib / "libsteam_api.so").write_bytes(b"")
    assert su.find_lib([root]) == lib / "libsteam_api.so"


def test_parse_reply_takes_last_json_line():
    out = 'Setting breakpad minidump AppID = 1\n[S_API] noise\n{"ok": true, "items": []}\n'
    assert su.parse_reply(out) == {"ok": True, "items": []}
    with pytest.raises(su.UnlockError):
        su.parse_reply("Steam noise only\n")


class FakeRunner:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="noise\n" + json.dumps(self.reply) + "\n")


@pytest.fixture
def lib(monkeypatch, tmp_path):
    p = tmp_path / "libsteam_api.so"
    monkeypatch.setattr(su, "find_lib", lambda roots=None: p)
    return p


def test_read_state(lib):
    run = FakeRunner({"ok": True, "items": [{"name": "A_X", "achieved": True},
                                            {"name": "A_Y", "achieved": False}]})
    assert su.read_state(1578650, runner=run) == [su.SteamAchievement("A_X", True),
                                                 su.SteamAchievement("A_Y", False)]
    cmd = run.calls[0]
    assert cmd[0] == sys.executable and cmd[3:] == [str(lib), "1578650", "list"]


def test_apply_builds_plus_minus(lib):
    run = FakeRunner({"ok": True})
    su.apply(7, ["A_X"], ["A_Y"], runner=run)
    assert run.calls[0][-4:] == ["7", "set", "+A_X", "-A_Y"]
    su.apply(7, [], [], runner=run)  # nothing to do: no helper
    assert len(run.calls) == 1


def test_errors_are_messages(lib):
    with pytest.raises(su.UnlockError, match="Steam"):
        su.read_state(1, runner=FakeRunner({"ok": False, "error": "nosteam"}))
    with pytest.raises(su.UnlockError, match="A_Z"):
        su.apply(1, ["A_Z"], [], runner=FakeRunner({"ok": False, "error": "unknown", "name": "A_Z"}))


def test_no_lib(monkeypatch):
    monkeypatch.setattr(su, "find_lib", lambda roots=None: None)
    with pytest.raises(su.UnlockError, match="libsteam_api"):
        su.read_state(1)


def test_timeout(lib):
    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)
    with pytest.raises(su.UnlockError):
        su.read_state(1, runner=slow)


def test_helper_script_runs_without_package(tmp_path):
    """The helper is launched with -I from its own path: it must not need gamehub importable."""
    out = subprocess.run([sys.executable, "-I", su.__file__, str(tmp_path / "missing.so"), "1", "list"],
                         capture_output=True, text=True, timeout=20, cwd=tmp_path)
    reply = su.parse_reply(out.stdout)
    assert reply["ok"] is False and reply["error"] == "crash"


def test_recommended_matches_api_or_display_name():
    from datetime import datetime
    when = datetime(2026, 12, 1)
    state = [su.SteamAchievement("ACH_BUNKER", False, "Bunker"),
             su.SteamAchievement("ACH_NIMA", False, "Nima 101"),
             su.SteamAchievement("ACH_DONE", True, "Done"),
             su.SteamAchievement("ACH_OTHER", False, "Other")]
    earned = {"ACH_BUNKER": when, "nima 101": None, "ACH_DONE": when}
    assert su.recommended(state, earned) == {"ACH_BUNKER": when, "ACH_NIMA": None}

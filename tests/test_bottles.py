import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from gamehub.core.bottles import CLI, Bottles, BottlesError

SAMPLE = Path(__file__).parent / "data" / "bottle_sample.yml"


def make(cfg, rc=0, with_yml=True):
    calls, pcalls = [], []

    def runner(argv):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, rc, "", "boom")

    def popen(argv, **kw):
        pcalls.append((argv, kw))
        return "PROC"

    if with_yml:
        shutil.copy(SAMPLE, cfg.bottle_yml)
    return Bottles(cfg, runner, popen), calls, pcalls


def test_add_program_argv(cfg):
    b, calls, _ = make(cfg)
    exe = cfg.drive_c / "Games/Am I Nima/Am I Nima.exe"
    b.add_program("Am I Nima", exe)
    assert calls == [CLI + ["add", "-b", "Jogos", "-n", "Am I Nima", "-p", str(exe)]]


def test_add_program_error(cfg):
    b, _, _ = make(cfg, rc=1)
    with pytest.raises(BottlesError):
        b.add_program("X", Path("x.exe"))


def test_launch_logs(cfg):
    b, _, pcalls = make(cfg)
    assert b.launch("Am I Nima") == "PROC"
    argv, kw = pcalls[0]
    assert argv == CLI + ["run", "-b", "Jogos", "-p", "Am I Nima"]
    assert (cfg.data_dir / "logs").is_dir()
    assert kw["stderr"] == subprocess.STDOUT or kw["stderr"] is kw["stdout"]


def test_run_exe(cfg):
    b, _, pcalls = make(cfg)
    b.run_exe(Path("/a/b.exe"), ["/S"])
    assert pcalls[0][0] == CLI + ["run", "-b", "Jogos", "-e", "/a/b.exe", "/S"]


def test_programs(cfg):
    b, _, _ = make(cfg)
    names = {v["name"] for v in b.programs().values()}
    assert names == {"Am I Nima", "Return of the Obra Dinn"}


def test_programs_missing(cfg):
    b, _, _ = make(cfg, with_yml=False)
    assert b.programs() == {}
    cfg.bottle_yml.write_text("Name: Jogos\n")
    assert b.programs() == {}


def test_remove_program_backs_up(cfg):
    b, _, _ = make(cfg)
    assert b.remove_program("Am I Nima") is True
    assert cfg.bottle_yml.with_name("bottle.yml.gamehub.bak").exists()
    assert [v["name"] for v in b.programs().values()] == ["Return of the Obra Dinn"]
    new = yaml.safe_load(cfg.bottle_yml.read_text())
    old = yaml.safe_load(SAMPLE.read_text())
    for k in old:
        if k != "External_Programs":
            assert new[k] == old[k]


def test_remove_program_none(cfg):
    b, _, _ = make(cfg)
    assert b.remove_program("Nope") is False


def test_path_mapping(cfg):
    b, _, _ = make(cfg)
    assert b.host_to_win(cfg.drive_c / "Games/X/a.exe") == r"C:\Games\X\a.exe"
    assert b.win_to_host(r"C:\Games\X\a.exe") == cfg.drive_c / "Games/X/a.exe"
    assert b.win_to_host(r"c:/Games/X") == cfg.drive_c / "Games/X"
    with pytest.raises(ValueError):
        b.host_to_win(Path("/etc/passwd"))
    with pytest.raises(ValueError):
        b.win_to_host(r"D:\foo")


def test_desktop_exec(cfg):
    b, _, _ = make(cfg)
    line = b.desktop_exec("Am I Nima")
    assert line.startswith("Exec=flatpak run --command=bottles-cli com.usebottles.bottles")
    assert line.endswith('-p "Am I Nima"')
    assert "-b Jogos" in line


def test_stop_argv(cfg):
    b, calls, _ = make(cfg)
    b.stop()
    assert calls == [CLI + ["stop", "-b", "Jogos"]]


def test_set_program_options_keeps_unknown_keys(cfg):
    b, _, _ = make(cfg)
    uid = "5a6c2486-c701-455d-92c3-77395f009c2f"
    data = yaml.safe_load(cfg.bottle_yml.read_text())
    data["External_Programs"][uid]["pre_script"] = "/x.sh"
    cfg.bottle_yml.write_text(yaml.safe_dump(data))
    assert b.set_program_options("Am I Nima", {"fsr": True, "environment": {"A": "1"}})
    entry = yaml.safe_load(cfg.bottle_yml.read_text())["External_Programs"][uid]
    assert entry["pre_script"] == "/x.sh" and entry["id"] == uid
    assert entry["fsr"] is True and entry["environment"] == {"A": "1"}
    assert entry["name"] == "Am I Nima"


def test_set_program_options_missing_program_false(cfg):
    b, _, _ = make(cfg)
    before = cfg.bottle_yml.read_text()
    assert b.set_program_options("Nope", {"fsr": True}) is False
    assert cfg.bottle_yml.read_text() == before


def test_set_program_options_backup_written(cfg):
    b, _, _ = make(cfg)
    before = cfg.bottle_yml.read_text()
    b.set_program_options("Am I Nima", {"fsr": True})
    bak = cfg.bottle_yml.with_name(cfg.bottle_yml.name + ".gamehub.bak")
    assert bak.read_text() == before


def test_shell_argv(cfg):
    b, _, _ = make(cfg)
    assert b.shell_argv("control joy.cpl") == CLI + [
        "shell", "-b", "Jogos", "-i", "control joy.cpl"]


def test_backup_keeps_original_and_rolls_prev(cfg):
    b, _, _ = make(cfg)
    bak = cfg.bottle_yml.with_name(cfg.bottle_yml.name + ".gamehub.bak")
    prev = cfg.bottle_yml.with_name(cfg.bottle_yml.name + ".gamehub.prev")
    original = cfg.bottle_yml.read_text(encoding="utf-8")
    b.backup_yml()
    cfg.bottle_yml.write_text(original + "# second\n", encoding="utf-8")
    b.backup_yml()
    assert prev.read_text(encoding="utf-8") == original + "# second\n"
    cfg.bottle_yml.write_text(original + "# third\n", encoding="utf-8")
    b.backup_yml()
    assert bak.read_text(encoding="utf-8") == original
    assert prev.read_text(encoding="utf-8") == original + "# third\n"


def test_write_through_programs_keeps_first_backup(cfg):
    b, _, _ = make(cfg)
    bak = cfg.bottle_yml.with_name(cfg.bottle_yml.name + ".gamehub.bak")
    original = cfg.bottle_yml.read_text(encoding="utf-8")
    name = next(iter(b.programs().values()))["name"]
    assert b.set_program_options(name, {"fsr": True})
    assert b.set_program_options(name, {"fsr": False})
    assert bak.read_text(encoding="utf-8") == original


def test_corrupt_yml_is_unreadable_not_fatal_and_never_overwritten(cfg):
    b, _, _ = make(cfg, with_yml=False)
    cfg.bottle_yml.write_text("a: [unclosed\n  b: : :", encoding="utf-8")
    broken = cfg.bottle_yml.read_text(encoding="utf-8")
    assert b.installed_dependencies() == []
    assert b.programs() == {}
    assert b.set_program_options("X", {"fsr": True}) is False
    assert b.remove_program("X") is False
    assert cfg.bottle_yml.read_text(encoding="utf-8") == broken


def test_write_refuses_unreadable_bottle_yml(cfg):
    import pytest
    from gamehub.core.bottles import Bottles
    cfg.bottle_yml.parent.mkdir(parents=True, exist_ok=True)
    cfg.bottle_yml.write_text("{{{ not yaml", encoding="utf-8")
    b = Bottles(cfg)
    with pytest.raises(OSError):
        b._write({"Parameters": {}})
    assert cfg.bottle_yml.read_text(encoding="utf-8") == "{{{ not yaml"


def test_for_game_same_or_missing_bottle_is_self(cfg):
    b, _, _ = make(cfg)

    class G:
        bottle = "Jogos"
    assert b.for_game(G()) is b
    G.bottle = ""
    assert b.for_game(G()) is b


def test_for_game_other_bottle_targets_it(cfg):
    b, calls, _ = make(cfg)

    class G:
        bottle = "Sulfur"
    other = b.for_game(G())
    assert other.cfg.bottle == "Sulfur"
    assert other.cfg.drive_c == cfg.bottles_root / "Sulfur" / "drive_c"
    assert other.cfg.data_dir == cfg.data_dir
    other.stop()
    assert calls == [CLI + ["stop", "-b", "Sulfur"]]
    assert b.cfg.bottle == "Jogos"


def _make_registering(cfg, add_rc=0):
    """Like make(), but `bottles-cli add` really registers the program in bottle.yml."""
    calls, pcalls = [], []
    shutil.copy(SAMPLE, cfg.bottle_yml)

    def runner(argv):
        calls.append(argv)
        if "add" in argv and add_rc == 0:
            data = yaml.safe_load(cfg.bottle_yml.read_text())
            name, path = argv[argv.index("-n") + 1], argv[argv.index("-p") + 1]
            data["External_Programs"]["new-id"] = {"name": name, "path": path}
            cfg.bottle_yml.write_text(yaml.safe_dump(data))
        return subprocess.CompletedProcess(argv, add_rc, "", "boom")

    def popen(argv, **kw):
        pcalls.append((argv, kw))
        return "PROC"

    return Bottles(cfg, runner, popen), calls, pcalls


def test_run_installer_runs_a_muted_temporary_program(cfg):
    from gamehub.core.bottles import INSTALLER_PREFIX, MUTE_ENV
    b, _, pcalls = _make_registering(cfg)
    assert b.run_installer(Path("/a/setup.exe"), ["/S"]) == "PROC"
    name = INSTALLER_PREFIX + "setup"
    entry = next(v for v in b.programs().values() if v["name"] == name)
    assert entry["environment"] == MUTE_ENV
    assert "winepulse.drv=d" in MUTE_ENV["WINEDLLOVERRIDES"]
    assert pcalls[0][0] == b.run_argv(name, ["/S"])


def test_forget_installers_removes_only_the_temporary_programs(cfg):
    b, _, _ = _make_registering(cfg)
    b.run_installer(Path("/a/setup.exe"), [])
    b.forget_installers()
    names = {v["name"] for v in b.programs().values()}
    assert names == {"Am I Nima", "Return of the Obra Dinn"}


def test_run_installer_falls_back_to_plain_run_when_register_fails(cfg):
    b, _, pcalls = _make_registering(cfg, add_rc=1)
    b.run_installer(Path("/a/setup.exe"), ["/S"])
    assert pcalls[0][0] == CLI + ["run", "-b", "Jogos", "-e", "/a/setup.exe", "/S"]

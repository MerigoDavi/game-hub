import shutil
import subprocess
from pathlib import Path

import pytest

from gamehub.core.bottles import CLI, DEPS_SCRIPT, Bottles, BottlesError
from gamehub.core.components import COMMON_DEPS, parse_runner_list

# Real output of `bottles-cli list components -f category:runners` (log lines go to stderr/stdout mix)
REAL = "Found 2 runners\n- soda-11.0-10\n- sys-wine-11.0\n"
SAMPLE = Path(__file__).parent / "data" / "bottle_sample.yml"


def make(cfg, rc=0, out="", err=""):
    calls = []

    def runner(argv):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, rc, out, err)

    return Bottles(cfg, runner), calls


def test_parse_runner_list():
    assert parse_runner_list(REAL) == ["soda-11.0-10", "sys-wine-11.0"]
    assert parse_runner_list("Found 0 runners\n") == []


def test_list_runners_argv(cfg):
    b, calls = make(cfg, out=REAL)
    assert b.list_runners() == ["soda-11.0-10", "sys-wine-11.0"]
    assert calls[0] == CLI + ["list", "components", "-f", "category:runners"]


def test_list_runners_error(cfg):
    b, _ = make(cfg, rc=1, err="x")
    with pytest.raises(BottlesError):
        b.list_runners()


def test_set_runner_argv(cfg):
    b, calls = make(cfg)
    b.set_runner("sys-wine-11.0")
    assert calls == [CLI + ["edit", "-b", cfg.bottle, "--runner", "sys-wine-11.0"]]


def test_set_runner_error(cfg):
    b, _ = make(cfg, rc=1, err="boom")
    with pytest.raises(BottlesError):
        b.set_runner("x")


def test_current_runner_and_deps(cfg):
    shutil.copy(SAMPLE, cfg.bottle_yml)
    b, _ = make(cfg)
    assert b.current_runner() == b.bottle_data()["Runner"]
    assert isinstance(b.installed_dependencies(), list)


def test_current_runner_without_yml(cfg):
    b, _ = make(cfg)
    assert b.current_runner() == "" and b.installed_dependencies() == []


def test_install_dependency_argv_and_error(cfg):
    b, _ = make(cfg)
    seen = []

    def ok(argv):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    b.install_dependency("allfonts", runner=ok)
    argv = seen[0]
    assert argv[:2] == ["flatpak", "run"] and "--command=python3" in argv
    assert argv[-4:] == ["com.usebottles.bottles", str(DEPS_SCRIPT), cfg.bottle, "allfonts"]
    assert f"--filesystem={DEPS_SCRIPT.parent}:ro" in argv

    def bad(argv):
        return subprocess.CompletedProcess(argv, 1, "", "INFO x\ndependência 'zz' não existe\n")

    with pytest.raises(BottlesError, match="não existe"):
        b.install_dependency("zz", runner=bad)


def test_common_deps_shape():
    assert [d for d, _ in COMMON_DEPS][0] == "vcredist2019"
    assert DEPS_SCRIPT.is_file()

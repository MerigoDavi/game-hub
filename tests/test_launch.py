import json

from gamehub import launch
from gamehub.core.desktop import launcher_exec
from gamehub.core.library import Game, Library


def _setup(cfg):
    lib = Library(cfg.library_file)
    lib.add(Game(id="am-i-nima", name="Am I Nima", bottle="Jogos", program_name="Am I Nima",
                 exe_path=str(cfg.drive_c / "Games/Am I Nima/Am I Nima.exe"),
                 install_dir=str(cfg.drive_c / "Games/Am I Nima"), kind="portable"))
    lib.save()


def test_launch_execs_bottles_when_not_running(cfg):
    _setup(cfg)
    calls = {}
    rc = launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: False,
                     execvp=lambda f, argv: calls.setdefault("argv", argv),
                     notify=lambda msg: calls.setdefault("notify", msg))
    assert rc == 0
    assert calls["argv"][-4:] == ["-b", "Jogos", "-p", "Am I Nima"]
    assert "notify" not in calls


def test_launch_refuses_second_copy(cfg):
    _setup(cfg)
    calls = {}
    rc = launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: True,
                     execvp=lambda f, argv: calls.setdefault("argv", argv),
                     notify=lambda msg: calls.setdefault("notify", msg))
    assert rc == 0
    assert "argv" not in calls
    assert calls["notify"] == "Am I Nima já está aberto."


def test_launch_unknown_game(cfg):
    _setup(cfg)
    msgs = []
    rc = launch.main(["nope"], cfg=cfg, is_running=lambda exe, c: False,
                     execvp=lambda f, argv: None, notify=msgs.append)
    assert rc == 1
    assert msgs == ["Jogo não encontrado na biblioteca do Game Hub."]


def test_launcher_exec_line(tmp_path):
    repo = tmp_path / "my repo"
    line = launcher_exec("am-i-nima", repo)
    assert line == f'env "PYTHONPATH={repo}" python3 -m gamehub.launch am-i-nima'

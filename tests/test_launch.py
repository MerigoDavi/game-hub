import json

from gamehub import launch
from gamehub.core import session
from gamehub.core.desktop import launcher_exec
from gamehub.core.library import Game, Library


def _R(seconds=60):
    return session.SessionResult(seconds=seconds, returncode=0, quick_exit=seconds < 15)


def _fake_play(calls):
    def play(game, **kw):
        calls.setdefault("argv", session.launch_argv(game, kw["bottles"]))
        return _R()
    return play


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
                     play=_fake_play(calls),
                     notify=lambda msg: calls.setdefault("notify", msg))
    assert rc == 0
    assert calls["argv"][-4:] == ["-b", "Jogos", "-p", "Am I Nima"]
    assert "notify" not in calls


def test_launch_refuses_second_copy(cfg):
    _setup(cfg)
    calls = {}
    rc = launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: True,
                     play=_fake_play(calls),
                     notify=lambda msg: None,
                     ask_force=lambda msg: (calls.setdefault("asked", msg), False)[1])
    assert rc == 0
    assert "argv" not in calls
    assert calls["asked"].startswith("Am I Nima já está aberto.")


def test_launch_unknown_game(cfg):
    _setup(cfg)
    msgs = []
    rc = launch.main(["nope"], cfg=cfg, is_running=lambda exe, c: False,
                     play=lambda g, **kw: _R(), notify=msgs.append)
    assert rc == 1
    assert msgs == ["Jogo não encontrado na biblioteca do Game Hub."]


def test_launcher_exec_line(tmp_path):
    repo = tmp_path / "my repo"
    line = launcher_exec("am-i-nima", repo)
    assert line == f'env "PYTHONPATH={repo}" python3 -m gamehub.launch am-i-nima'


def test_launch_passes_monitor_args(cfg):
    lib = Library(cfg.library_file)
    d = cfg.drive_c / "Games/Am I Nima"
    d.mkdir(parents=True)
    (d / "UnityPlayer.dll").write_bytes(b"x")
    lib.add(Game(id="am-i-nima", name="Am I Nima", bottle="Jogos", program_name="Am I Nima",
                 exe_path=str(d / "Am I Nima.exe"), install_dir=str(d), kind="portable", monitor=1))
    lib.save()
    calls = {}
    launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: False,
                play=_fake_play(calls), notify=lambda m: None)
    assert calls["argv"][-7:] == ["--", "-monitor", "1", "-screen-fullscreen", "1",
                                  "-window-mode", "borderless"]


def test_launch_force_when_user_asks(cfg):
    _setup(cfg)
    calls = {}
    rc = launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: True,
                     play=_fake_play(calls),
                     notify=lambda msg: None, ask_force=lambda msg: True,
                     force=lambda b: calls.setdefault("forced", True) or True)
    assert rc == 0 and calls["forced"] and calls["argv"][-1] == "Am I Nima"


def test_launch_force_fails(cfg):
    _setup(cfg)
    msgs, calls = [], {}
    rc = launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: True,
                     play=_fake_play(calls),
                     notify=msgs.append, ask_force=lambda msg: True, force=lambda b: False)
    assert rc == 1 and "argv" not in calls and msgs


def test_launch_notifies_quick_exit(cfg):
    _setup(cfg)
    msgs = []
    rc = launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: False,
                     play=lambda g, **kw: _R(3), notify=msgs.append)
    assert rc == 0
    assert msgs == ["Am I Nima fechou logo depois de abrir. "
                    "Abra o Game Hub para ver o diagnóstico."]


def test_launch_play_failure_notifies(cfg):
    _setup(cfg)
    msgs = []

    def boom(g, **kw):
        raise OSError("no flatpak")

    rc = launch.main(["am-i-nima"], cfg=cfg, is_running=lambda exe, c: False,
                     play=boom, notify=msgs.append)
    assert rc == 1 and msgs == ["Não foi possível abrir Am I Nima."]


def test_launch_checks_running_in_the_games_own_bottle(cfg):
    lib = Library(cfg.library_file)
    root = cfg.bottles_root / "Sulfur" / "drive_c"
    lib.add(Game(id="sulfur", name="SULFUR", bottle="Sulfur", program_name="SULFUR",
                 exe_path=str(root / "Games/SULFUR/Sulfur.exe"),
                 install_dir=str(root / "Games/SULFUR"), kind="portable"))
    lib.save()
    calls, seen = {}, []
    launch.main(["sulfur"], cfg=cfg,
                is_running=lambda exe, c: (seen.append(c.drive_c), True)[1],
                play=_fake_play(calls), notify=lambda m: None, ask_force=lambda m: True,
                force=lambda b: (seen.append(b.cfg.bottle), True)[1])
    assert seen == [root, "Sulfur"]
    assert calls["argv"][-4:] == ["-b", "Sulfur", "-p", "SULFUR"]

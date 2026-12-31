from datetime import datetime

from gamehub.core import session
from gamehub.core.bottles import CLI, Bottles
from gamehub.core.library import Game, Library


def _game(cfg, offline=False):
    g = Game(id="g", name="G", bottle="Jogos", program_name="G",
             exe_path=str(cfg.drive_c / "Games/G/G.exe"),
             install_dir=str(cfg.drive_c / "Games/G"), kind="portable")
    g.settings.offline = offline
    lib = Library(cfg.library_file)
    lib.add(g)
    lib.save()
    return g


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _popen(clock, seconds, events=None, rc=0):
    class Proc:
        def wait(self):
            if events is not None:
                events.append("wait")
            clock.t += seconds
            return rc

    return lambda argv, log_name: Proc()


class FakePower:
    def __init__(self, events):
        self.events = events

    def __enter__(self):
        self.events.append("enter")
        return self

    def __exit__(self, *exc):
        self.events.append("exit")


def test_offline_argv_unshares_network(cfg):
    assert Bottles(cfg).run_argv("G", ["-x"], offline=True) == [
        "flatpak", "run", "--unshare=network", "--command=bottles-cli",
        "com.usebottles.bottles", "run", "-b", cfg.bottle, "-p", "G", "--", "-x"]


def test_online_argv_unchanged(cfg):
    assert Bottles(cfg).run_argv("G") == CLI + ["run", "-b", cfg.bottle, "-p", "G"]


def test_launch_argv_uses_offline_setting(cfg):
    g = _game(cfg, offline=True)
    assert "--unshare=network" in session.launch_argv(g, Bottles(cfg))


def test_play_records_playtime(cfg):
    g, clock = _game(cfg), Clock()
    res = session.play(g, cfg=cfg, bottles=Bottles(cfg), popen=_popen(clock, 125), clock=clock,
                       now=lambda: datetime(2026, 1, 2, 3, 4, 5), power=lambda: FakePower([]))
    assert (res.seconds, res.returncode, res.quick_exit) == (125, 0, False)
    lib = Library(cfg.library_file)
    lib.load()
    assert lib.get("g").playtime_s == 125
    assert lib.get("g").last_played == "2026-01-02T03:04:05"


def test_play_quick_exit_flag(cfg):
    g, clock = _game(cfg), Clock()
    res = session.play(g, cfg=cfg, bottles=Bottles(cfg), popen=_popen(clock, 3, rc=1),
                       clock=clock, power=lambda: FakePower([]))
    assert res.quick_exit and res.returncode == 1
    lib = Library(cfg.library_file)
    lib.load()
    assert lib.get("g").playtime_s == 3


def test_play_holds_power_while_running(cfg):
    g, clock, events = _game(cfg), Clock(), []
    session.play(g, cfg=cfg, bottles=Bottles(cfg), popen=_popen(clock, 60, events),
                 clock=clock, power=lambda: FakePower(events))
    assert events == ["enter", "wait", "exit"]


def test_play_survives_corrupt_library(cfg):
    g, clock = _game(cfg), Clock()
    cfg.library_file.write_text("{not json")
    res = session.play(g, cfg=cfg, bottles=Bottles(cfg), popen=_popen(clock, 60),
                       clock=clock, power=lambda: FakePower([]))
    assert res.seconds == 60


def _other_bottle_game(cfg):
    root = cfg.bottles_root / "Sulfur" / "drive_c"
    g = Game(id="s", name="S", bottle="Sulfur", program_name="SULFUR",
             exe_path=str(root / "Games/S/S.exe"), install_dir=str(root / "Games/S"),
             kind="portable")
    lib = Library(cfg.library_file)
    lib.add(g)
    lib.save()
    return g


def test_launch_argv_uses_the_games_own_bottle(cfg):
    g = _other_bottle_game(cfg)
    assert session.launch_argv(g, Bottles(cfg))[-4:] == ["-b", "Sulfur", "-p", "SULFUR"]


def test_play_runs_in_the_games_own_bottle(cfg):
    g, clock, seen = _other_bottle_game(cfg), Clock(), []

    class Proc:
        def wait(self):
            clock.t += 60
            return 0

    def popen(argv, name):
        seen.append(argv)
        return Proc()

    session.play(g, cfg=cfg, bottles=Bottles(cfg), popen=popen, clock=clock,
                 power=lambda: FakePower([]))
    assert seen[0][-4:] == ["-b", "Sulfur", "-p", "SULFUR"]
    lib = Library(cfg.library_file)
    lib.load()
    assert lib.get("s").playtime_s == 60

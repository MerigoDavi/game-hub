import pytest
import shutil
import subprocess
from pathlib import Path

from gamehub.core.bottles import Bottles
from gamehub.core.desktop import write_entry
from gamehub.core.library import Game, Library
from gamehub.core.uninstall import uninstall, unity_save_dir

SAMPLE = Path(__file__).parent / "data" / "bottle_sample.yml"


class FakeProc:
    def __init__(self, code=0):
        self.code = code

    def wait(self, timeout=None):
        return self.code


def setup(cfg, with_saves=True):
    cfg.bottle_yml.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(SAMPLE, cfg.bottle_yml)
    inst = cfg.drive_c / "Games" / "Am I Nima"
    data = inst / "Nima_Data"
    data.mkdir(parents=True)
    (data / "app.info").write_text("HO! Games\nAm I Nima\n", encoding="utf-8")
    (inst / "Am I Nima.exe").write_text("x")
    saves = cfg.drive_c / "users/steamuser/AppData/LocalLow/HO! Games/Am I Nima"
    saves.mkdir(parents=True)
    (saves / "s.dat").write_text("s")
    (cfg.drive_c / "users/Public").mkdir(parents=True)
    game = Game(
        id="am-i-nima", name="Am I Nima", bottle="Jogos", program_name="Am I Nima",
        exe_path=str(inst / "Am I Nima.exe"), install_dir=str(inst), kind="portable",
    )
    lib = Library(cfg.library_file)
    lib.add(game)
    lib.save()
    write_entry(game, "Exec=true", None, cfg.apps_dir)
    art = cfg.art_dir / game.id
    art.mkdir(parents=True)
    (art / "cover.png").write_text("x")
    return game, lib, saves


def mk_bottles(cfg, calls=None, code=0):
    def popen(argv, **kw):
        if calls is not None:
            calls.append(argv)
        return FakeProc(code)

    return Bottles(cfg, runner=lambda a: subprocess.CompletedProcess(a, 0, "", ""), popen=popen)


def test_unity_save_dir(cfg):
    game, _, saves = setup(cfg)
    assert unity_save_dir(Path(game.install_dir), cfg.drive_c) == saves


def test_unity_save_dir_none(cfg, tmp_path):
    (cfg.drive_c / "users/steamuser").mkdir(parents=True)
    empty = cfg.drive_c / "Games/X"
    empty.mkdir(parents=True)
    assert unity_save_dir(empty, cfg.drive_c) is None


def test_uninstall_portable(cfg):
    game, lib, saves = setup(cfg)
    warnings = uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg), delete_saves=False)
    assert warnings == []
    assert not Path(game.install_dir).exists()
    assert "Am I Nima" not in {v["name"] for v in Bottles(cfg).programs().values()}
    assert not (cfg.apps_dir / "gamehub-am-i-nima.desktop").exists()
    assert not (cfg.art_dir / game.id).exists()
    assert lib.games() == []
    lib2 = Library(cfg.library_file)
    lib2.load()
    assert lib2.games() == []
    assert saves.exists()


def test_uninstall_deletes_saves_when_asked(cfg):
    game, lib, saves = setup(cfg)
    uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg), delete_saves=True)
    assert not saves.exists()
    assert not Path(game.install_dir).exists()


def test_uninstall_runs_uninstaller(cfg):
    game, lib, _ = setup(cfg)
    unins = Path(game.install_dir) / "unins000.exe"
    unins.write_text("x")
    game.uninstaller = str(unins)
    calls = []
    w = uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg, calls), delete_saves=False)
    assert w == []
    assert "/VERYSILENT" in calls[0] and str(unins) in calls[0]


def test_uninstall_uninstaller_fails(cfg):
    game, lib, _ = setup(cfg)
    unins = Path(game.install_dir) / "unins000.exe"
    unins.write_text("x")
    game.uninstaller = str(unins)
    w = uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg, code=1), delete_saves=False)
    assert w and not Path(game.install_dir).exists() and lib.games() == []


def test_uninstall_missing_folder(cfg):
    game, lib, _ = setup(cfg)
    shutil.rmtree(game.install_dir)
    game.uninstaller = str(Path(game.install_dir) / "unins000.exe")
    w = uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg), delete_saves=False)
    assert w
    assert lib.games() == []


def test_uninstall_unsafe_dir_continues(cfg, tmp_path):
    game, lib, _ = setup(cfg)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    game.install_dir = str(outside)
    w = uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg), delete_saves=False)
    assert w and outside.exists()
    assert lib.games() == []
    assert not (cfg.apps_dir / "gamehub-am-i-nima.desktop").exists()


def _app_info(cfg, company, product):
    inst = cfg.drive_c / "Games/Evil"
    data = inst / "Evil_Data"
    data.mkdir(parents=True)
    (data / "app.info").write_text(f"{company}\n{product}\n", encoding="utf-8")
    (cfg.drive_c / "users/steamuser/AppData/LocalLow").mkdir(parents=True)
    return inst


@pytest.mark.parametrize("company,product", [
    ("..", "x"), ("ok", "../../x"), ("C:", "x"), ("/etc", "x"), ("ok", "/etc"),
    (".", "x"), ("ok", ".."), ("a\\b", "x"), ("ok", "a/b"), ("ok", "C:\\x"),
    ("a\x00b", "x"),
])
def test_unity_save_dir_rejects_traversal(cfg, company, product):
    inst = _app_info(cfg, company, product)
    assert unity_save_dir(inst, cfg.drive_c) is None


def test_unity_save_dir_strips_whitespace(cfg):
    inst = _app_info(cfg, "  Studio ", " Game  ")
    low = cfg.drive_c / "users/steamuser/AppData/LocalLow"
    assert unity_save_dir(inst, cfg.drive_c) == low.resolve() / "Studio" / "Game"


def test_uninstall_refuses_folder_shared_with_another_game(cfg):
    game, lib, _ = setup(cfg)
    inner = Path(game.install_dir) / "Nima_Data"
    lib.add(Game(id="bad", name="Bad", bottle="Jogos", program_name="Bad",
                 exe_path=str(inner / "x.exe"), install_dir=str(Path(game.install_dir).parent),
                 kind="installer", uninstaller=str(Path(game.install_dir) / "unins000.exe")))
    (Path(game.install_dir) / "unins000.exe").write_text("u")
    lib.save()
    calls = []
    saves = cfg.drive_c / "users/steamuser/AppData/LocalLow/HO! Games/Am I Nima"
    warnings = uninstall(lib.get("bad"), cfg=cfg, lib=lib, bottles=mk_bottles(cfg, calls),
                         delete_saves=True)
    assert saves.is_dir()
    assert Path(game.install_dir).is_dir()
    assert calls == []  # the other game's uninstaller is never run
    assert any("outro jogo" in w for w in warnings)
    assert lib.get("bad") is None and lib.get("am-i-nima") is not None


def test_uninstaller_timeout_is_killed(cfg):
    game, lib, _ = setup(cfg)
    unins = Path(game.install_dir) / "unins000.exe"
    unins.write_text("u")
    game.uninstaller = str(unins)
    killed = []

    class Hung(FakeProc):
        def kill(self):
            killed.append(1)

    b = Bottles(cfg, runner=lambda a: subprocess.CompletedProcess(a, 0, "", ""),
                popen=lambda argv, **kw: Hung())

    def wait(p):
        raise subprocess.TimeoutExpired("unins", 600)
    warnings = uninstall(game, cfg=cfg, lib=lib, bottles=b, delete_saves=False,
                         wait_uninstaller=wait)
    assert killed == [1]
    assert any("ainda" in w for w in warnings)


def test_uninstaller_timeout_keeps_folder(cfg):
    game, lib, _ = setup(cfg)
    unins = Path(game.install_dir) / "unins000.exe"
    unins.write_text("u")
    game.uninstaller = str(unins)

    def wait(p):
        raise subprocess.TimeoutExpired("unins", 600)
    warnings = uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg), delete_saves=False,
                         wait_uninstaller=wait)
    assert Path(game.install_dir).is_dir()
    assert any("ainda" in w for w in warnings)


def test_uninstall_never_runs_uninstaller_for_shallow_install_dir(cfg):
    game, lib, _ = setup(cfg)
    pf = cfg.drive_c / "Program Files"
    (pf / "Other").mkdir(parents=True)
    other = pf / "Other" / "unins000.exe"
    other.write_text("x")
    game.install_dir = str(pf)
    game.uninstaller = str(other)
    calls = []
    uninstall(game, cfg=cfg, lib=lib, bottles=mk_bottles(cfg, calls), delete_saves=False)
    assert calls == []
    assert other.exists()

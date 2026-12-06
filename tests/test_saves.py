import zipfile
from pathlib import Path

import pytest

from gamehub.core import saves
from gamehub.core.library import Game


def mk(cfg, name="Cool Game", **kw):
    return Game(id="cool-game", name=name, bottle="Jogos", program_name=name,
                exe_path=str(cfg.drive_c / "x.exe"), install_dir=str(cfg.drive_c / "g"),
                kind="portable", **kw)


def user(cfg):
    u = cfg.drive_c / "users/steamuser"
    u.mkdir(parents=True, exist_ok=True)
    return u


def put(path: Path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_guess_unity_and_my_games(cfg):
    u = user(cfg)
    unity = u / "AppData/LocalLow/SomeCo/CoolGame"
    mine = u / "Documents/My Games/Cool Game"
    (u / "AppData/Roaming/Other").mkdir(parents=True)
    unity.mkdir(parents=True)
    mine.mkdir(parents=True)
    assert saves.guess_save_dirs(mk(cfg), cfg) == [unity, mine]
    explicit = cfg.drive_c / "custom"
    explicit.mkdir()
    g = mk(cfg, save_dir=str(explicit))
    assert saves.guess_save_dirs(g, cfg)[0] == explicit


def test_export_import_roundtrip(cfg, tmp_path):
    d = user(cfg) / "Documents/My Games/Cool Game"
    f = put(d / "s1.sav", "one")
    put(d / "sub/s2.sav", "two")
    put(d / "Thumbs.db", "junk")
    z = tmp_path / "out.zip"
    assert saves.export_zip([d], z, cfg.drive_c) == 2
    f.write_text("changed")
    (d / "sub/s2.sav").unlink()
    saves.import_zip(z, cfg.drive_c, tmp_path / "bk")
    assert f.read_text() == "one"
    assert (d / "sub/s2.sav").read_text() == "two"


def test_import_rejects_zip_slip(cfg, tmp_path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(saves.MARKER, "{}")
        zf.writestr("users/ok.sav", "a")
        zf.writestr("../evil.txt", "b")
    with pytest.raises(ValueError):
        saves.import_zip(z, cfg.drive_c, tmp_path / "bk")
    assert not (cfg.drive_c / "users/ok.sav").exists()
    assert not (tmp_path / "evil.txt").exists()
    z2 = tmp_path / "abs.zip"
    with zipfile.ZipFile(z2, "w") as zf:
        zf.writestr("/etc/evil", "b")
    with pytest.raises(ValueError):
        saves.import_zip(z2, cfg.drive_c, tmp_path / "bk")


def test_import_backs_up_current(cfg, tmp_path):
    d = user(cfg) / "Documents/My Games/Cool Game"
    f = put(d / "s.sav", "old")
    z = tmp_path / "o.zip"
    saves.export_zip([d], z, cfg.drive_c)
    f.write_text("newer")
    bk = saves.import_zip(z, cfg.drive_c, tmp_path / "bk")
    assert f.read_text() == "old"
    with zipfile.ZipFile(bk) as zf:
        assert zf.read("users/steamuser/Documents/My Games/Cool Game/s.sav") == b"newer"


def test_sync_only_when_configured(cfg, tmp_path):
    import dataclasses
    d = user(cfg) / "Documents/My Games/Cool Game"
    put(d / "s.sav")
    g = mk(cfg)
    assert saves.sync(g, cfg) is None
    out = tmp_path / "sync"
    c2 = dataclasses.replace(cfg, saves_sync_dir=out)
    assert saves.sync(g, c2) == out / "cool-game.zip"
    assert (out / "cool-game.zip").is_file()


def test_import_folder_into_unity_dir(cfg, tmp_path):
    unity = user(cfg) / "AppData/LocalLow/Co/CoolGame"
    put(unity / "old.sav", "old")
    src = tmp_path / "src"
    put(src / "a.sav", "A")
    put(src / "sub/b.sav", "B")
    bk, n = saves.import_any(src, mk(cfg), cfg, tmp_path / "bk")
    assert n == 2 and bk.is_file()
    assert (unity / "a.sav").read_text() == "A"
    assert (unity / "sub/b.sav").read_text() == "B"
    assert (unity / "old.sav").read_text() == "old"


def test_import_single_file(cfg, tmp_path):
    unity = user(cfg) / "AppData/LocalLow/Co/CoolGame"
    f = put(unity / "s.sav", "old")
    src = put(tmp_path / "s.sav", "new")
    bk, n = saves.import_any(src, mk(cfg), cfg, tmp_path / "bk")
    assert n == 1 and f.read_text() == "new"
    with zipfile.ZipFile(bk) as zf:
        assert b"old" in zf.read(zf.namelist()[0])


def test_import_foreign_zip_flattens_top_folder(cfg, tmp_path):
    unity = user(cfg) / "AppData/LocalLow/Co/CoolGame"
    unity.mkdir(parents=True)
    z = tmp_path / "f.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Saves/a.sav", "A")
        zf.writestr("Saves/d/b.sav", "B")
        zf.writestr("__MACOSX/Saves/._a.sav", "j")
    _, n = saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert n == 2
    assert (unity / "a.sav").read_text() == "A"
    assert (unity / "d/b.sav").read_text() == "B"


def test_import_without_save_dir_errors(cfg, tmp_path):
    src = put(tmp_path / "s.sav")
    with pytest.raises(ValueError, match="Não achei a pasta de save"):
        saves.import_any(src, mk(cfg), cfg, tmp_path / "bk")
    assert not (tmp_path / "bk").exists()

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
    saves.import_zip(z, cfg.drive_c, tmp_path / "bk", [d])
    assert f.read_text() == "one"
    assert (d / "sub/s2.sav").read_text() == "two"


def test_import_rejects_zip_slip(cfg, tmp_path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(saves.MARKER, "{}")
        zf.writestr("users/ok.sav", "a")
        zf.writestr("../evil.txt", "b")
    with pytest.raises(ValueError):
        saves.import_zip(z, cfg.drive_c, tmp_path / "bk", [cfg.drive_c / "users"])
    assert not (cfg.drive_c / "users/ok.sav").exists()
    assert not (tmp_path / "evil.txt").exists()
    z2 = tmp_path / "abs.zip"
    with zipfile.ZipFile(z2, "w") as zf:
        zf.writestr("/etc/evil", "b")
    with pytest.raises(ValueError):
        saves.import_zip(z2, cfg.drive_c, tmp_path / "bk", [cfg.drive_c])


def test_import_backs_up_current(cfg, tmp_path):
    d = user(cfg) / "Documents/My Games/Cool Game"
    f = put(d / "s.sav", "old")
    z = tmp_path / "o.zip"
    saves.export_zip([d], z, cfg.drive_c)
    f.write_text("newer")
    bk = saves.import_zip(z, cfg.drive_c, tmp_path / "bk", [d])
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
    got = saves.sync(g, c2)
    assert got.parent == out and got.name.startswith("cool-game-") and got.is_file()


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
        assert any(zf.read(n) == b"old" for n in zf.namelist() if n.endswith("s.sav"))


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


# ---- review round ----
import dataclasses
import os
from datetime import datetime, timedelta

from gamehub.config import save_overrides
from gamehub.core import session


def test_no_containment_match_silksong_vs_hollow_knight(cfg):
    u = user(cfg)
    (u / "AppData/LocalLow/Team Cherry/Hollow Knight").mkdir(parents=True)
    assert saves.guess_save_dirs(mk(cfg, name="Hollow Knight Silksong"), cfg) == []
    (u / "AppData/Local/Temp").mkdir(parents=True)
    (u / "AppData/Local/Portal 2").mkdir(parents=True)
    assert saves.guess_save_dirs(mk(cfg, name="Tempest 4000"), cfg) == []
    assert saves.guess_save_dirs(mk(cfg, name="Portal"), cfg) == []
    assert saves.guess_save_dirs(mk(cfg, name="Temp"), cfg) == []


def test_save_dir_outside_drive_c_ignored(cfg, tmp_path):
    out = tmp_path / "elsewhere"
    out.mkdir()
    assert saves.guess_save_dirs(mk(cfg, save_dir=str(out)), cfg) == []


def _game_dir(cfg):
    d = user(cfg) / "AppData/LocalLow/Co/CoolGame"
    put(d / "s.sav", "orig")
    return d


def test_restore_latest_backup_puts_original_bytes_back(cfg, tmp_path):
    d = _game_dir(cfg)
    put(d / "extra.sav", "keep")
    src = put(tmp_path / "s.sav", "imported")
    g = mk(cfg)
    saves.import_any(src, g, cfg, saves.backup_dir_for(g, cfg))
    assert (d / "s.sav").read_text() == "imported"
    latest = saves.latest_backup(g, cfg)
    assert latest is not None
    saves.import_any(latest, g, cfg, saves.backup_dir_for(g, cfg))
    assert (d / "s.sav").read_text() == "orig"
    assert (d / "extra.sav").read_text() == "keep"


def test_backup_is_complete(cfg, tmp_path):
    d = _game_dir(cfg)
    put(d / "untouched.sav", "u")
    src = put(tmp_path / "s.sav", "n")
    bk, _ = saves.import_any(src, mk(cfg), cfg, tmp_path / "bk")
    with zipfile.ZipFile(bk) as zf:
        names = set(zf.namelist())
        assert any(n.endswith("untouched.sav") for n in names)
        assert '"backup": true' in zf.read(saves.MARKER).decode()


def test_hub_zip_cannot_write_outside_save_dirs(cfg, tmp_path):
    d = _game_dir(cfg)
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(saves.MARKER, '{"game_id": "cool-game"}')
        zf.writestr("windows/system32/evil.dll", "x")
    with pytest.raises(ValueError):
        saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert not (cfg.drive_c / "windows").exists()
    assert not (tmp_path / "bk").exists()


def test_other_game_backup_outside_dirs_names_game(cfg, tmp_path):
    _game_dir(cfg)
    z = tmp_path / "o.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(saves.MARKER, '{"game_id": "other", "game_name": "Outro Jogo"}')
        zf.writestr("users/steamuser/Documents/My Games/Outro Jogo/a.sav", "x")
    with pytest.raises(ValueError, match="outro jogo: Outro Jogo"):
        saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")


def test_exe_in_foreign_folder_rejected_nothing_written(cfg, tmp_path):
    d = _game_dir(cfg)
    src = tmp_path / "src"
    put(src / "ok.sav")
    put(src / "run.EXE")
    with pytest.raises(ValueError):
        saves.import_any(src, mk(cfg), cfg, tmp_path / "bk")
    assert not (d / "ok.sav").exists()
    assert not (tmp_path / "bk").exists()


def test_import_any_rejects_absolute_and_dotdot_members(cfg, tmp_path):
    d = _game_dir(cfg)
    for name in ("/abs.sav", "a/../../b.sav"):
        z = tmp_path / "x.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("fine.sav", "a")
            zf.writestr(name, "b")
        with pytest.raises(ValueError):
            saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
        assert not (d / "fine.sav").exists()


def test_symlinked_documents_roundtrip(cfg, tmp_path):
    u = user(cfg)
    real = tmp_path / "xdg-docs"
    (real / "My Games/Cool Game").mkdir(parents=True)
    os.symlink(real, u / "Documents")
    f = put(real / "My Games/Cool Game/s.sav", "one")
    g = mk(cfg)
    dirs = saves.guess_save_dirs(g, cfg)
    assert dirs == [u / "Documents/My Games/Cool Game"]
    z = tmp_path / "o.zip"
    assert saves.export_zip(dirs, z, cfg.drive_c, g) == 1
    with zipfile.ZipFile(z) as zf:
        assert "users/steamuser/Documents/My Games/Cool Game/s.sav" in zf.namelist()
    f.write_text("changed")
    bk, n = saves.import_any(z, g, cfg, tmp_path / "bk")
    assert f.read_text() == "one" and n == 1
    with zipfile.ZipFile(bk) as zf:
        assert "users/steamuser/Documents/My Games/Cool Game/s.sav" in zf.namelist()


def test_encrypted_zip_rejected(cfg, tmp_path):
    _game_dir(cfg)
    z = tmp_path / "enc.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.sav", "x")
    raw = bytearray(z.read_bytes())
    for sig in (b"PK\x03\x04", b"PK\x01\x02"):
        i = raw.find(sig)
        off = 6 if sig == b"PK\x03\x04" else 8
        raw[i + off] |= 1
    z.write_bytes(raw)
    with pytest.raises(ValueError, match="senha"):
        saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert not (tmp_path / "bk").exists()


def test_sync_keeps_newest_five(cfg, tmp_path):
    d = user(cfg) / "Documents/My Games/Cool Game"
    put(d / "s.sav")
    out = tmp_path / "sync"
    c2 = dataclasses.replace(cfg, saves_sync_dir=out)
    t0 = datetime(2026, 1, 1)
    for i in range(7):
        saves.sync(mk(cfg), c2, now=lambda i=i: t0 + timedelta(seconds=i))
    names = sorted(p.name for p in out.iterdir())
    assert len(names) == 5 and names[0].endswith("000002.zip")


def test_session_survives_sync_error(cfg, monkeypatch):
    from gamehub.core.library import Library

    class Proc:
        def wait(self): return 0

    class B:
        def run_argv(self, *a, **k): return ["x"]
        def _spawn(self, *a): return Proc()

    g = mk(cfg)
    lib = Library(cfg.library_file)
    monkeypatch.setattr(saves, "sync", lambda *a, **k: 1 / 0)
    ticks = iter([0.0, 100.0])
    class P:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    r = session.play(g, cfg=cfg, bottles=B(), clock=lambda: next(ticks), power=P)
    assert r.seconds == 100


def test_session_skips_sync_on_quick_exit(cfg, monkeypatch):
    class Proc:
        def wait(self): return 0

    class B:
        def run_argv(self, *a, **k): return ["x"]
        def _spawn(self, *a): return Proc()

    called = []
    monkeypatch.setattr(saves, "sync", lambda *a, **k: called.append(1))
    ticks = iter([0.0, 2.0])
    class P:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    r = session.play(mk(cfg), cfg=cfg, bottles=B(), clock=lambda: next(ticks), power=P)
    assert r.quick_exit and not called


def test_case_insensitive_destination(cfg, tmp_path):
    d = _game_dir(cfg)
    src = tmp_path / "S.SAV"
    src.write_text("new")
    saves.import_any(src, mk(cfg), cfg, tmp_path / "bk")
    assert (d / "s.sav").read_text() == "new"
    assert sorted(p.name for p in d.iterdir()) == ["s.sav"]


def test_foreign_zip_keeps_top_folder_when_target_has_it(cfg, tmp_path):
    d = _game_dir(cfg)
    (d / "Saves").mkdir()
    z = tmp_path / "f.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Saves/a.sav", "A")
    saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert (d / "Saves/a.sav").read_text() == "A"


def test_import_multiple_files_one_backup(cfg, tmp_path):
    d = _game_dir(cfg)
    a = put(tmp_path / "a.sav", "A")
    b = put(tmp_path / "b.sav", "B")
    bk, n = saves.import_any([a, b], mk(cfg), cfg, tmp_path / "bk")
    assert n == 2 and (d / "b.sav").read_text() == "B"
    assert len(list((tmp_path / "bk").glob("*.zip"))) == 1


def test_save_overrides_keeps_keys(tmp_path):
    f = tmp_path / "c.json"
    f.write_text('{"bottle": "X", "n": 3}')
    save_overrides(f, saves_sync_dir=tmp_path / "s")
    import json
    data = json.loads(f.read_text())
    assert data["bottle"] == "X" and data["n"] == 3 and data["saves_sync_dir"] == str(tmp_path / "s")
    save_overrides(f, saves_sync_dir=None)
    assert "saves_sync_dir" not in json.loads(f.read_text())


def test_save_overrides_refuses_bad_json(tmp_path):
    f = tmp_path / "c.json"
    f.write_text("{oops")
    with pytest.raises(ValueError):
        save_overrides(f, saves_sync_dir=tmp_path)
    assert f.read_text() == "{oops"

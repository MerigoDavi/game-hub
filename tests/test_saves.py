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


# ---- re-review round ----
def test_backup_and_restore_with_url_js_and_startup(cfg, tmp_path):
    d = _game_dir(cfg)
    put(d / "Readme.url", "u")
    put(d / "settings.js", "j")
    put(d / "startup/x.sav", "s")
    put(d / "ok.sav", "ok")
    g = mk(cfg)
    z = tmp_path / "e.zip"
    assert saves.export_zip([d], z, cfg.drive_c, g) == 2  # s.sav + ok.sav
    src = put(tmp_path / "n.sav", "n")
    saves.import_any(src, g, cfg, saves.backup_dir_for(g, cfg))
    saves.import_any(saves.latest_backup(g, cfg), g, cfg, saves.backup_dir_for(g, cfg))
    saves.import_any(z, g, cfg, saves.backup_dir_for(g, cfg))
    assert (d / "Readme.url").exists() and (d / "startup/x.sav").exists()


def test_restore_is_exact(cfg, tmp_path):
    d = _game_dir(cfg)
    put(d / "user1.dat", "orig")
    outside = put(cfg.drive_c / "users/steamuser/Documents/other.txt", "o")
    g = mk(cfg)
    bkdir = saves.backup_dir_for(g, cfg)
    src = tmp_path / "src"
    put(src / "user1.dat", "NEW")
    put(src / "user2.dat", "two")
    put(src / "sub/deep.dat", "d")
    saves.import_any(src, g, cfg, bkdir)
    assert (d / "user2.dat").exists()
    saves.restore_backup(saves.latest_backup(g, cfg), g, cfg)
    assert not (d / "user2.dat").exists()
    assert not (d / "sub").exists()
    assert (d / "user1.dat").read_text() == "orig"
    assert outside.read_text() == "o"
    assert d.is_dir()


def test_list_backups_newest_first_and_label(cfg, tmp_path):
    _game_dir(cfg)
    g = mk(cfg)
    bk = saves.backup_dir_for(g, cfg)
    for i in range(3):
        saves.import_any(put(tmp_path / f"f{i}.sav", str(i)), g, cfg, bk)
    lst = saves.list_backups(g, cfg)
    assert len(lst) == 3 and lst[0] == saves.latest_backup(g, cfg)
    assert saves.backup_label(Path("20261205-140309.zip")) == "05/12/2026 14:03:09"


def test_symlinked_game_folder_outside_bottle_dropped(cfg, tmp_path):
    u = user(cfg)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (u / "AppData/Roaming").mkdir(parents=True)
    os.symlink(outside, u / "AppData/Roaming/CoolGame")
    assert saves.guess_save_dirs(mk(cfg), cfg) == []


def _hub_zip(path, members, marker='{"game_id": "cool-game", "game_name": "Cool Game"}'):
    with zipfile.ZipFile(path, "w") as zf:
        if marker is not None:
            zf.writestr(saves.MARKER, marker)
        for name in members:
            zf.writestr(name, "data")
    return path


def test_restore_fresh_bottle_other_username(cfg, tmp_path):
    (cfg.drive_c / "users/davi").mkdir(parents=True)
    (cfg.drive_c / "users/Public").mkdir(parents=True)
    z = _hub_zip(tmp_path / "h.zip", [
        "users/steamuser/AppData/LocalLow/Co/CoolGame/s.sav",
        "users/steamuser/Documents/My Games/Cool Game/d/t.sav"])
    g = mk(cfg)
    bk, n = saves.import_any(z, g, cfg, saves.backup_dir_for(g, cfg))
    assert n == 2 and bk.is_file()
    assert (cfg.drive_c / "users/davi/AppData/LocalLow/Co/CoolGame/s.sav").is_file()
    assert (cfg.drive_c / "users/davi/Documents/My Games/Cool Game/d/t.sav").is_file()
    assert not (cfg.drive_c / "users/steamuser").exists()


def test_restore_when_only_one_of_two_folders_exists(cfg, tmp_path):
    u = user(cfg)
    (u / "Documents/My Games/Cool Game").mkdir(parents=True)
    z = _hub_zip(tmp_path / "h.zip", [
        "users/steamuser/AppData/Roaming/Cool Game/a.sav",
        "users/steamuser/Documents/My Games/Cool Game/b.sav"])
    g = mk(cfg)
    _, n = saves.import_any(z, g, cfg, saves.backup_dir_for(g, cfg))
    assert n == 2
    assert (u / "AppData/Roaming/Cool Game/a.sav").is_file()


def test_crafted_zip_into_temp_rejected(cfg, tmp_path):
    user(cfg)
    z = _hub_zip(tmp_path / "h.zip", ["users/steamuser/AppData/Local/Temp/x.sav"])
    with pytest.raises(ValueError):
        saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert not (cfg.drive_c / "users/steamuser/AppData").exists()
    assert not (tmp_path / "bk").exists()


def test_marker_without_game_id_needs_existing_folder(cfg, tmp_path):
    user(cfg)
    z = _hub_zip(tmp_path / "h.zip", ["users/steamuser/AppData/Roaming/Cool Game/a.sav"],
                 marker="{}")
    with pytest.raises(ValueError):
        saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert not (cfg.drive_c / "users/steamuser/AppData").exists()


def test_ambiguous_users_refused(cfg, tmp_path):
    (cfg.drive_c / "users/a").mkdir(parents=True)
    (cfg.drive_c / "users/b").mkdir(parents=True)
    z = _hub_zip(tmp_path / "h.zip", ["users/steamuser/AppData/Roaming/Cool Game/a.sav"])
    with pytest.raises(ValueError, match="usuário do Wine"):
        saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert not (tmp_path / "bk").exists()


def test_other_game_id_but_same_name_may_create(cfg, tmp_path):
    user(cfg)
    z = _hub_zip(tmp_path / "h.zip", ["users/steamuser/AppData/Roaming/Cool Game/a.sav"],
                 marker='{"game_id": "x", "game_name": "cool  game"}')
    saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert (cfg.drive_c / "users/steamuser/AppData/Roaming/Cool Game/a.sav").is_file()


# ---- third review round ----
def _backup_of(g, cfg, tmp_path):
    """Make one backup by importing a throwaway file; return (backup path)."""
    saves.import_any(put(tmp_path / "t.tmpx", "t"), g, cfg, saves.backup_dir_for(g, cfg))
    return saves.latest_backup(g, cfg)


def test_public_save_roundtrip(cfg, tmp_path):
    pub = cfg.drive_c / "users/Public/Documents/My Games/Cool Game"
    f = put(pub / "s.sav", "orig")
    user(cfg)
    g = mk(cfg, save_dir=str(pub))
    z = tmp_path / "e.zip"
    saves.export_zip(saves.guess_save_dirs(g, cfg), z, cfg.drive_c, g)
    f.write_text("changed")
    saves.import_any(z, g, cfg, saves.backup_dir_for(g, cfg))
    assert f.read_text() == "orig"
    saves.restore_backup(saves.latest_backup(g, cfg), g, cfg)
    assert f.read_text() == "changed"
    assert not (cfg.drive_c / "users/steamuser/Documents/My Games/Cool Game").exists()


def test_two_users_reimport_own_export(cfg, tmp_path):
    user(cfg)
    other = cfg.drive_c / "users/baptela/AppData/LocalLow/Co/CoolGame"
    f = put(other / "s.sav", "orig")
    (cfg.drive_c / "users/steamuser/x").mkdir()
    g = mk(cfg)
    z = tmp_path / "e.zip"
    saves.export_zip(saves.guess_save_dirs(g, cfg), z, cfg.drive_c, g)
    f.write_text("changed")
    saves.import_any(z, g, cfg, saves.backup_dir_for(g, cfg))
    assert f.read_text() == "orig"


def test_missing_user_remapped_to_single_real_user(cfg, tmp_path):
    (cfg.drive_c / "users/davi").mkdir(parents=True)
    z = _hub_zip(tmp_path / "h.zip", ["users/ghost/AppData/Roaming/Cool Game/a.sav"])
    saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")
    assert (cfg.drive_c / "users/davi/AppData/Roaming/Cool Game/a.sav").is_file()


def test_flagged_zip_via_import_any_deletes_nothing(cfg, tmp_path):
    d = _game_dir(cfg)
    keepme = put(d / "mine.sav", "m")
    g = mk(cfg)
    bk = _backup_of(g, cfg, tmp_path)
    keepme.write_text("m2")
    put(d / "extra.sav", "e")
    saves.import_any(bk, g, cfg, saves.backup_dir_for(g, cfg))
    assert (d / "extra.sav").exists()


def test_exact_outside_backup_dir_raises(cfg, tmp_path):
    d = _game_dir(cfg)
    g = mk(cfg)
    z = tmp_path / "e.zip"
    saves.export_zip([d], z, cfg.drive_c, g)
    put(d / "extra.sav")
    with pytest.raises(ValueError):
        saves.import_any(z, g, cfg, tmp_path / "bk", exact=True)
    assert (d / "extra.sav").exists()


def test_old_backup_does_not_prune_later_folder(cfg, tmp_path):
    d = _game_dir(cfg)
    g = mk(cfg)
    bk = _backup_of(g, cfg, tmp_path)  # covers only LocalLow
    mine = put(user(cfg) / "Documents/My Games/Cool Game/later.sav", "later")
    saves.restore_backup(bk, g, cfg)
    assert mine.read_text() == "later"


def test_empty_first_backup_prunes_nothing(cfg, tmp_path):
    u = user(cfg)
    g = mk(cfg)
    z = _hub_zip(tmp_path / "h.zip", [])  # no folders yet: nothing to cover
    (u / "x").mkdir()
    # first import with no save dirs writes an empty backup
    saves.import_any(_hub_zip(tmp_path / "h2.zip", ["users/steamuser/AppData/Roaming/Cool Game/a.sav"]),
                     g, cfg, saves.backup_dir_for(g, cfg))
    bk = saves.latest_backup(g, cfg)
    extra = put(u / "AppData/Roaming/Cool Game/later.sav", "l")
    saves.restore_backup(bk, g, cfg)
    assert extra.exists()


def test_symlinked_allowed_dir_not_pruned(cfg, tmp_path):
    u = user(cfg)
    real = tmp_path / "real"
    put(real / "a.sav", "a")
    (u / "AppData/LocalLow/Co").mkdir(parents=True)
    os.symlink(real, u / "AppData/LocalLow/Co/CoolGame")
    # symlink points inside? it resolves outside drive_c, so it is dropped as a target
    g = mk(cfg)
    assert saves.guess_save_dirs(g, cfg) == []
    from gamehub.core import saves as s2
    extra = put(real / "extra.sav", "e")
    s2._prune([u / "AppData/LocalLow/Co/CoolGame"], set(), cfg.drive_c)
    assert extra.exists()


def test_preexisting_empty_subdir_survives(cfg, tmp_path):
    d = _game_dir(cfg)
    (d / "emptydir").mkdir()
    put(d / "sub/x.sav", "x")
    g = mk(cfg)
    bk = _backup_of(g, cfg, tmp_path)
    (d / "s.sav").write_text("zzz")
    (d / "sub/x.sav").unlink()
    (d / "sub/x.sav").write_text("again")
    put(d / "gone/y.sav", "y")
    saves.restore_backup(bk, g, cfg)
    assert (d / "emptydir").is_dir()
    assert not (d / "gone").exists()


def test_file_cannot_take_game_folder_name(cfg, tmp_path):
    user(cfg)
    z = _hub_zip(tmp_path / "h.zip", ["users/steamuser/AppData/Roaming/Cool Game"])
    with pytest.raises(ValueError):
        saves.import_any(z, mk(cfg), cfg, tmp_path / "bk")


def test_prune_scope_skips_dirs_behind_symlink(cfg, tmp_path):
    u = user(cfg)
    d = u / "Documents/My Games/Cool Game"
    d.mkdir(parents=True)
    host = tmp_path / "host"
    (host / "deep").mkdir(parents=True)
    victim = put(host / "deep/d.txt", "keep")
    os.symlink(host, d / "lnk")
    marker = {"dirs": ["users/steamuser/Documents/My Games/Cool Game/lnk/deep"]}
    assert saves._prune_scope(marker, cfg.drive_c, [d]) == []
    assert victim.exists()

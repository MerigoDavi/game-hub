import pytest
import json
from datetime import datetime

from gamehub.core.library import Art, Game, GameSettings, Library, slugify


def make_game(**kw):
    base = dict(
        id="g", name="G", bottle="Jogos", program_name="G", exe_path="C:/g.exe",
        install_dir="C:/G", kind="installer",
    )
    base.update(kw)
    return Game(**base)


def test_roundtrip(tmp_path):
    p = tmp_path / "l.json"
    lib = Library(p)
    g = make_game(id="a", art=Art(cover="c.png"), steam_appid=5, size_bytes=9)
    lib.add(g)
    lib.save()
    lib2 = Library(p)
    lib2.load()
    assert lib2.get("a") == g
    assert not (tmp_path / "l.json.tmp").exists()


def test_meta_roundtrip(tmp_path):
    p = tmp_path / "l.json"
    lib = Library(p)
    lib.meta["imported"] = True
    lib.save()
    lib2 = Library(p)
    lib2.load()
    assert lib2.meta == {"imported": True}


def test_load_missing_is_empty(tmp_path):
    lib = Library(tmp_path / "none.json")
    lib.load()
    assert lib.games() == [] and lib.meta == {}


def test_unique_id(tmp_path):
    lib = Library(tmp_path / "l.json")
    lib.add(make_game(id="am-i-nima"))
    assert lib.unique_id("Am I Nima") == "am-i-nima-2"
    lib.add(make_game(id="am-i-nima-2"))
    assert lib.unique_id("Am I Nima") == "am-i-nima-3"
    assert lib.unique_id("Other") == "other"


def test_slugify():
    assert slugify("Return of the Obra Dinn") == "return-of-the-obra-dinn"
    assert slugify("Café: O Jogo?") == "cafe-o-jogo"
    assert slugify("???") == "jogo"


def test_order_last_played_first(tmp_path):
    lib = Library(tmp_path / "l.json")
    lib.add(make_game(id="z", name="Zed"))
    lib.add(make_game(id="a", name="Alpha"))
    lib.add(make_game(id="old", name="Old"))
    lib.add(make_game(id="new", name="New"))
    lib.mark_played("old", datetime(2026, 1, 1))
    lib.mark_played("new", datetime(2026, 2, 1))
    assert [g.id for g in lib.games()] == ["new", "old", "a", "z"]
    assert lib.last_played_game().id == "new"


def test_last_played_game_none(tmp_path):
    lib = Library(tmp_path / "l.json")
    lib.add(make_game())
    assert lib.last_played_game() is None


def test_update_and_remove(tmp_path):
    lib = Library(tmp_path / "l.json")
    lib.add(make_game(id="a"))
    lib.update(make_game(id="a", name="New"))
    assert lib.get("a").name == "New"
    lib.remove("a")
    assert lib.get("a") is None


def test_load_marks_stale_installing_as_failed(tmp_path):
    p = tmp_path / "l.json"
    lib = Library(p)
    lib.add(make_game(id="a", status="installing"))
    lib.save()
    lib2 = Library(p)
    lib2.load()
    assert lib2.get("a").status == "failed"


def test_load_skips_unknown_keys_and_malformed_entries(tmp_path):
    p = tmp_path / "l.json"
    good = {"id": "a", "name": "A", "bottle": "Jogos", "program_name": "A",
            "exe_path": "C:/a.exe", "install_dir": "C:/A", "kind": "portable",
            "from_the_future": 1}
    p.write_text('{"meta": {}, "games": [%s, {"id": "broken"}, 7]}'
                 % __import__("json").dumps(good))
    lib = Library(p)
    lib.load()
    assert [g.id for g in lib.games()] == ["a"]


def test_load_or_recover_moves_corrupt_file_aside(tmp_path):
    p = tmp_path / "l.json"
    p.write_text("{not json")
    lib = Library(p)
    msg = lib.load_or_recover()
    assert msg and lib.games() == [] and lib.meta == {}
    assert not p.exists()
    assert len(list(tmp_path.glob("l.json.corrupt-*"))) == 1
    assert Library(p).load_or_recover() is None  # missing file is fine


def test_load_or_recover_non_object(tmp_path):
    p = tmp_path / "l.json"
    p.write_text("[1, 2]")
    assert Library(p).load_or_recover()


def _raw_game(**kw):
    raw = dict(id="g", name="G", bottle="Jogos", program_name="G", exe_path="C:/g.exe",
               install_dir="C:/G", kind="installer")
    raw.update(kw)
    return raw


def _write(path, games):
    path.write_text(json.dumps({"meta": {}, "games": games}), encoding="utf-8")


def test_old_library_gets_default_settings(tmp_path):
    p = tmp_path / "library.json"
    _write(p, [_raw_game()])
    lib = Library(p)
    lib.load()
    g = lib.get("g")
    assert g.settings == GameSettings()
    assert g.playtime_s == 0
    assert g.favorite is False


def test_settings_roundtrip(tmp_path):
    p = tmp_path / "library.json"
    lib = Library(p)
    lib.add(make_game(settings=GameSettings(env={"DXVK_HUD": "fps"}, offline=True)))
    lib.save()
    lib2 = Library(p)
    lib2.load()
    s = lib2.get("g").settings
    assert s.env == {"DXVK_HUD": "fps"} and s.offline is True


def test_bad_settings_types_fall_back(tmp_path):
    p = tmp_path / "library.json"
    _write(p, [_raw_game(id="a", settings="lixo"),
               _raw_game(id="b", settings={"gamemode": "x", "nope": 1, "fsr": True,
                                           "env": {"A": 1}})])
    lib = Library(p)
    lib.load()
    assert lib.get("a").settings == GameSettings()
    b = lib.get("b").settings
    assert b.gamemode is True and b.env == {} and b.fsr is True


def test_unknown_category_becomes_none(tmp_path):
    p = tmp_path / "library.json"
    _write(p, [_raw_game(id="a", category="xyz"), _raw_game(id="b", category="jogando")])
    lib = Library(p)
    lib.load()
    assert lib.get("a").category is None
    assert lib.get("b").category == "jogando"


def test_update_game_concurrent_writers_lose_nothing(tmp_path):
    p = tmp_path / "library.json"
    a = Library(p)
    a.add(make_game())
    a.save()
    b = Library(p)
    b.load()
    a.update_game("g", lambda g: setattr(g, "favorite", True))
    b.add_playtime("g", 60, datetime(2026, 1, 1))
    c = Library(p)
    c.load()
    g = c.get("g")
    assert g.favorite is True and g.playtime_s == 60
    assert g.last_played == datetime(2026, 1, 1).isoformat()
    assert b.get("g").favorite is True
    assert a.update_game("missing", lambda g: None) is None


def test_update_game_keeps_installing_and_unsaved_games(tmp_path):
    p = tmp_path / "library.json"
    a = Library(p)
    a.add(make_game(status="installing"))
    a.save()
    held = a.get("g")
    a.add(make_game(id="new", name="New", status="queued"))  # not saved yet
    Library(p).add_playtime("g", 30, datetime(2026, 1, 1))
    assert Library(p)._read_disk()[1]["g"].status == "installing"
    assert a.get("g") is held and held.status == "installing"
    a.add_playtime("g", 5, datetime(2026, 1, 2))  # same Library: refreshed in place
    assert a.get("g") is held and held.playtime_s == 35 and held.status == "installing"
    assert a.get("new") is not None


def test_save_from_stale_library_keeps_playtime(tmp_path):
    p = tmp_path / "library.json"
    a = Library(p)
    a.add(make_game())
    a.save()
    b = Library(p)
    b.load()
    b.add_playtime("g", 60, datetime(2026, 1, 1))
    a.save()
    c = Library(p)
    c.load()
    assert c.get("g").playtime_s == 60
    assert c.get("g").last_played == datetime(2026, 1, 1).isoformat()
    assert a.get("g").playtime_s == 60


def _sortable(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.add(make_game(id="b", name="banana", playtime_s=50, last_played="2026-01-01T00:00:00"))
    lib.add(make_game(id="a", name="Abacate", playtime_s=50))
    lib.add(make_game(id="c", name="Cereja", playtime_s=900, last_played="2026-02-01T00:00:00"))
    lib.add(make_game(id="d", name="damasco"))
    return lib


def test_games_sort_recent_is_default(tmp_path):
    lib = _sortable(tmp_path)
    assert [g.id for g in lib.games()] == ["c", "b", "a", "d"]
    assert [g.id for g in lib.games("recent")] == ["c", "b", "a", "d"]


def test_games_sort_name_ignores_case(tmp_path):
    assert [g.id for g in _sortable(tmp_path).games("name")] == ["a", "b", "c", "d"]


def test_games_sort_playtime_ties_by_name(tmp_path):
    assert [g.id for g in _sortable(tmp_path).games("playtime")] == ["c", "a", "b", "d"]


def test_sort_preference_persists_and_survives_other_writes(tmp_path):
    p = tmp_path / "library.json"
    a = Library(p)
    a.add(make_game())
    a.save()
    assert a.sort == "recent"
    b = Library(p)
    b.load()
    b.set_sort("playtime")  # e.g. another process
    a.update_game("g", lambda g: None)
    c = Library(p)
    c.load()
    assert c.sort == "playtime"
    c.meta["sort"] = "bogus"
    assert c.sort == "recent"


def test_save_keeps_disk_sort_written_by_another_process(tmp_path):
    p = tmp_path / "library.json"
    a = Library(p)
    a.add(make_game())
    a.save()
    a.load()
    b = Library(p)
    b.load()
    b.set_sort("playtime")
    a.save()
    c = Library(p)
    c.load()
    assert c.sort == "playtime"


def test_save_in_memory_meta_wins_over_disk(tmp_path):
    p = tmp_path / "library.json"
    a = Library(p)
    a.add(make_game())
    a.meta["perf_applied"] = False
    a.save()
    a.meta["perf_applied"] = True
    a.save()
    b = Library(p)
    b.load()
    assert b.meta["perf_applied"] is True
    # disk says False, memory True -> memory wins
    b2 = Library(p)
    b2.load()
    b2.update_game("g", lambda g: None)
    a.meta["perf_applied"] = False
    a.save()
    a.meta["perf_applied"] = True
    import json
    raw = json.loads(p.read_text())
    raw["meta"]["perf_applied"] = False
    p.write_text(json.dumps(raw))
    a.save()
    c = Library(p)
    c.load()
    assert c.meta["perf_applied"] is True


def test_non_dict_meta_on_disk_loads_empty(tmp_path):
    p = tmp_path / "library.json"
    p.write_text('{"meta": [1, 2], "games": []}')
    lib = Library(p)
    lib.load()
    assert lib.meta == {} and lib.sort == "recent"


def test_set_sort_applies_in_memory_even_if_disk_is_corrupt(tmp_path):
    p = tmp_path / "library.json"
    p.write_text("not json")
    lib = Library(p)
    with pytest.raises(ValueError):
        lib.set_sort("name")
    assert lib.sort == "name"


def test_set_meta_persists(tmp_path):
    from gamehub.core.library import Library
    lib = Library(tmp_path / "library.json")
    lib.load()
    lib.set_meta("update_check", "2026-12-07T12:00:00+00:00")
    other = Library(tmp_path / "library.json")
    other.load()
    assert other.meta["update_check"] == "2026-12-07T12:00:00+00:00"


def test_achievements_seen_tolerates_bad_types(tmp_path):
    import json
    from gamehub.core.library import Library
    p = tmp_path / "lib.json"
    base = {"id": "g", "name": "G", "bottle": "J", "program_name": "G", "exe_path": "", "install_dir": "",
            "kind": "portable"}
    p.write_text(json.dumps({"games": [{**base, "achievements_seen": "oops"},
                                       {**base, "id": "h", "achievements_seen": ["a", 3]},
                                       {**base, "id": "i", "achievements_seen": ["a"]}]}))
    lib = Library(p)
    lib.load()
    assert lib.get("g").achievements_seen == [] and lib.get("h").achievements_seen == []
    assert lib.get("i").achievements_seen == ["a"]


def test_save_keeps_disk_only_achievements_seen(tmp_path):
    from gamehub.core.library import Game, Library
    p = tmp_path / "lib.json"
    lib = Library(p)
    lib.add(Game(id="g", name="G", bottle="J", program_name="G", exe_path="", install_dir="",
                 kind="portable", achievements_seen=["a"]))
    lib.save()
    Library(p).update_game("g", lambda g: g.achievements_seen.append("b"))
    lib.get("g").achievements_seen.append("c")  # stale memory: has a, c
    lib.save()
    fresh = Library(p)
    fresh.load()
    assert fresh.get("g").achievements_seen == ["a", "b", "c"]


def test_stale_worker_save_keeps_meta_written_meanwhile(tmp_path):
    p = tmp_path / "l.json"
    window = Library(p)
    window.add(make_game())
    window.save()
    worker = Library(p)
    worker.load()
    window.set_sort("name")
    window.set_meta("update_check", "2026-12-07")
    worker.meta["imported"] = True  # something only the worker changed
    worker.save()
    disk = Library(p)
    disk.load()
    assert disk.meta["sort"] == "name"
    assert disk.meta["update_check"] == "2026-12-07"
    assert disk.meta["imported"] is True


def test_save_own_meta_change_wins(tmp_path):
    p = tmp_path / "l.json"
    lib = Library(p)
    lib.save()
    lib2 = Library(p)
    lib2.load()
    lib.set_sort("playtime")
    lib2.meta["sort"] = "name"
    lib2.save()
    lib3 = Library(p)
    lib3.load()
    assert lib3.meta["sort"] == "name"

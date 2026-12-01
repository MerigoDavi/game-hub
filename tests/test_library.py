from datetime import datetime

from gamehub.core.library import Art, Game, Library, slugify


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

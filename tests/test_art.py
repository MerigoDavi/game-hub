import json
from pathlib import Path
from urllib.error import URLError

from gamehub.core.art import extract_icon, fetch_art, pick_result

DATA = Path(__file__).parent / "data"


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def test_pick_skips_soundtrack():
    items = load("storesearch_obra.json")["items"]
    assert pick_result(items, "Return of the Obra Dinn")["id"] == 653530


def test_pick_skips_soundtrack_even_if_first():
    items = [{"id": 2, "name": "Am I Nima Soundtrack"}, {"id": 1, "name": "Am I Nima"}]
    assert pick_result(items, "Am I Nima")["id"] == 1


def test_pick_rejects_unrelated():
    assert pick_result([{"id": 1, "name": "Totally Different Thing"}], "Am I Nima") is None


def test_fetch_art_writes_files(tmp_path):
    search = (DATA / "storesearch_obra.json").read_bytes()
    calls = []

    def fake(url):
        calls.append(url)
        if "storesearch" in url:
            return search
        return b"IMG:" + url.rsplit("/", 1)[-1].encode()

    appid, sname, art = fetch_art("Return of the Obra Dinn", tmp_path / "art", fake)
    assert (appid, sname) == (653530, "Return of the Obra Dinn")
    assert art.cover.endswith("cover.jpg") and Path(art.cover).is_file()
    assert art.hero.endswith("hero.jpg") and Path(art.hero).is_file()
    assert art.logo.endswith("logo.png") and Path(art.logo).is_file()
    assert Path(art.cover).is_absolute()


def test_fetch_art_hero_falls_back_to_header(tmp_path):
    search = (DATA / "storesearch_obra.json").read_bytes()

    def fake(url):
        if "storesearch" in url:
            return search
        if "library_hero" in url or "logo" in url:
            raise URLError("404")
        return b"x"

    _, _, art = fetch_art("Return of the Obra Dinn", tmp_path, fake)
    assert art.hero.endswith("hero.jpg") and Path(art.hero).read_bytes() == b"x"
    assert art.logo is None


def test_fetch_art_offline(tmp_path):
    def fake(url):
        raise URLError("offline")

    assert fetch_art("X", tmp_path, fake) == (None, None, __import__("gamehub.core.library", fromlist=["Art"]).Art())


def test_fetch_art_bad_json(tmp_path):
    _, _, art = fetch_art("X", tmp_path, lambda url: b"not json")[0:3]
    assert art.cover is None


def test_extract_icon(tmp_path):
    (tmp_path / "small.ico").write_bytes(b"1")
    (tmp_path / "big.ico").write_bytes(b"1234")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"")
    dest = tmp_path / "out"
    res = extract_icon(exe, dest)
    assert res == str(dest / "icon.ico") and Path(res).read_bytes() == b"1234"


def test_extract_icon_none(tmp_path):
    assert extract_icon(tmp_path, tmp_path / "out") is None

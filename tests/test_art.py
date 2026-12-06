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


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def test_custom_cover_copied(tmp_path):
    from gamehub.core.art import set_custom_cover
    src = tmp_path / "x.PNG"
    src.write_bytes(PNG)
    out = set_custom_cover("g1", src, tmp_path / "art")
    assert out == tmp_path / "art/g1/cover-custom.png" and out.read_bytes() == PNG


def test_custom_cover_rejects_non_image(tmp_path):
    import pytest
    from gamehub.core.art import set_custom_cover
    txt = tmp_path / "a.txt"
    txt.write_bytes(PNG)
    fake = tmp_path / "b.png"
    fake.write_bytes(b"not an image")
    for bad in (txt, fake):
        with pytest.raises(ValueError):
            set_custom_cover("g1", bad, tmp_path / "art")
    assert not (tmp_path / "art").exists()


def test_sgdb_flow_with_fake_fetch(tmp_path):
    from gamehub.core.art import sgdb_cover
    calls = []

    def fake(url, headers):
        calls.append((url, headers))
        if "autocomplete" in url:
            return b'{"data":[{"id":42,"name":"Am I Nima"}]}'
        if "/grids/" in url:
            return b'{"data":[{"url":"https://cdn2.steamgriddb.com/grid/a.png"}]}'
        return PNG

    assert sgdb_cover("Am I Nima", "KEY", fake) == PNG
    assert calls[0][0] == "https://www.steamgriddb.com/api/v2/search/autocomplete/Am%20I%20Nima"
    assert calls[1][0] == "https://www.steamgriddb.com/api/v2/grids/game/42?dimensions=600x900"
    assert calls[0][1]["Authorization"] == "Bearer KEY" == calls[1][1]["Authorization"]
    assert "Authorization" not in calls[2][1]


def test_sgdb_errors_give_none():
    from gamehub.core.art import sgdb_cover

    def boom(url, headers):
        raise URLError("x")
    assert sgdb_cover("X", "K", boom) is None
    assert sgdb_cover("X", "K", lambda u, h: b"nope") is None
    assert sgdb_cover("X", "K", lambda u, h: b'{"data":[]}') is None


def test_sgdb_skipped_without_key(tmp_path):
    from gamehub.core.art import sgdb_cover
    called = []
    assert sgdb_cover("X", "", lambda u, h: called.append(u)) is None
    fetch_art("X", tmp_path, lambda url: (_ for _ in ()).throw(URLError("off")),
              sgdb_key=None, sgdb_fetch=lambda u, h: called.append(u))
    assert called == []


def test_fetch_art_falls_back_to_sgdb(tmp_path):
    def off(url):
        raise URLError("steam down")

    def sg(url, headers):
        if "autocomplete" in url:
            return b'{"data":[{"id":1,"name":"Am I Nima"}]}'
        if "/grids/" in url:
            return b'{"data":[{"url":"https://cdn.steamgriddb.com/x.png"}]}'
        return PNG

    _, _, art = fetch_art("Am I Nima", tmp_path, off, sgdb_key="K", sgdb_fetch=sg)
    assert art.cover.endswith("cover.png") and Path(art.cover).read_bytes() == PNG


def test_custom_cover_rejects_too_big(tmp_path):
    import pytest
    from gamehub.core.art import MAX_COVER_BYTES, set_custom_cover
    big = tmp_path / "big.png"
    with open(big, "wb") as f:
        f.write(PNG)
        f.truncate(MAX_COVER_BYTES + 1)
    with pytest.raises(ValueError):
        set_custom_cover("g1", big, tmp_path / "art")


def test_custom_cover_rejects_wrong_magic(tmp_path):
    import pytest
    from gamehub.core.art import set_custom_cover
    jpg_as_png = tmp_path / "a.png"
    jpg_as_png.write_bytes(b"GIF89a....")
    with pytest.raises(ValueError):
        set_custom_cover("g1", jpg_as_png, tmp_path / "art")


def _sg(url_out, image=PNG):
    def fake(url, headers):
        if "autocomplete" in url:
            return b'{"data":[{"id":1,"name":"Am I Nima"}]}'
        if "/grids/" in url:
            return ('{"data":[{"url":"%s"}]}' % url_out).encode()
        return image
    return fake


def test_sgdb_rejects_bad_image_urls():
    from gamehub.core.art import sgdb_cover
    for bad in ("file:///etc/passwd", "http://cdn.steamgriddb.com/a.png",
                "https://evil.example/a.png", "https://steamgriddb.com.evil.io/a.png"):
        assert sgdb_cover("Am I Nima", "K", _sg(bad)) is None
    assert sgdb_cover("Am I Nima", "K", _sg("https://cdn2.steamgriddb.com/a.png")) == PNG


def test_sgdb_rejects_oversized_image():
    from gamehub.core.art import MAX_COVER_BYTES, sgdb_cover
    big = PNG + b"0" * MAX_COVER_BYTES
    assert sgdb_cover("Am I Nima", "K", _sg("https://cdn.steamgriddb.com/a.png", big)) is None


def test_redirect_to_other_host_drops_authorization():
    import urllib.request
    from gamehub.core.art import _SafeRedirect
    req = urllib.request.Request("https://www.steamgriddb.com/api/v2/x",
                                 headers={"Authorization": "Bearer K"})
    h = _SafeRedirect()
    other = h.redirect_request(req, None, 302, "Found", {}, "https://evil.example/y")
    same = h.redirect_request(req, None, 302, "Found", {}, "https://www.steamgriddb.com/z")
    assert not other.has_header("Authorization")
    assert same.has_header("Authorization")


def test_fetch_art_removes_stale_covers_but_not_custom(tmp_path):
    (tmp_path / "cover.jpg").write_bytes(b"old")
    (tmp_path / "cover-custom.png").write_bytes(PNG)

    def off(url):
        raise URLError("x")
    _, _, art = fetch_art("Am I Nima", tmp_path, off, sgdb_key="K",
                          sgdb_fetch=_sg("https://cdn.steamgriddb.com/a.png"))
    assert art.cover.endswith("cover.png")
    assert not (tmp_path / "cover.jpg").exists()
    assert (tmp_path / "cover-custom.png").exists()

import json
from datetime import datetime

from gamehub.core import steamschema as ss

NOW = 1_800_000_000.0
KEY = "SECRETKEY"
API = ("https://api.steampowered.com/ISteamUserStats/GetSchemaForGame/v2/"
       f"?key={KEY}&appid=480&l=brazilian")
PCT = ("https://api.steampowered.com/ISteamUserStats/"
       "GetGlobalAchievementPercentagesForApp/v2/?gameid=480")
COMMUNITY = "https://steamcommunity.com/stats/480/achievements/?l=brazilian"

SCHEMA = {"game": {"availableGameStats": {"achievements": [
    {"name": "A", "displayName": "Alfa", "hidden": 0, "description": "Faça A",
     "icon": "https://cdn.steamstatic.com/a.jpg", "icongray": "https://cdn.steamstatic.com/ag.jpg"},
    {"name": "B", "displayName": "Beta", "hidden": 1,
     "icon": "https://cdn.steamstatic.com/b.jpg", "icongray": "https://cdn.steamstatic.com/bg.jpg"},
]}}}
PERCENTS = {"achievementpercentages": {"achievements": [
    {"name": "A", "percent": 40.5}, {"name": "B", "percent": "3.25"}]}}

HTML = """<html><body>
<div class="achieveRow ">
 <div class="achieveImgHolder"><img src="https://cdn.steamstatic.com/x.jpg"></div>
 <div class="achieveTxtHolder"><div class="achieveTxt"><h3>Primeiro &amp; Único</h3>
 <h5>Vença uma vez</h5></div></div>
 <div class="achievePercent">12.5%</div>
</div>
<div class="achieveRow"><div class="achieveTxt"><h5>sem nome</h5></div></div>
<div class="achieveRow"><div class="achieveImgHolder"><img src="https://cdn.steamstatic.com/y.jpg"></div>
 <div class="achieveTxt"><h3>Segundo</h3><h5></h5></div><div class="achievePercent">1,5%</div></div>
</body></html>"""


def _fetch(table):
    calls = []

    def fetch(url):
        calls.append(url)
        if url not in table:
            raise OSError("offline")
        v = table[url]
        return v if isinstance(v, bytes) else json.dumps(v).encode()
    fetch.calls = calls
    return fetch


def test_schema_with_key_parses_api_json(tmp_path):
    f = _fetch({API: SCHEMA, PCT: PERCENTS})
    infos = ss.fetch(480, key=KEY, fetch=f, cache_dir=tmp_path, now=lambda: NOW)
    assert [(i.api_name, i.name, i.hidden, i.percent) for i in infos] == [
        ("A", "Alfa", False, 40.5), ("B", "Beta", True, 3.25)]
    assert infos[0].icon_gray.endswith("ag.jpg")


def test_schema_without_key_parses_community_html(tmp_path):
    f = _fetch({COMMUNITY: HTML.encode(), PCT: PERCENTS})
    infos = ss.fetch(480, key=None, fetch=f, cache_dir=tmp_path, now=lambda: NOW)
    assert [(i.api_name, i.name, i.description, i.percent) for i in infos] == [
        ("", "Primeiro & Único", "Vença uma vez", 12.5), ("", "Segundo", "", 1.5)]
    assert infos[0].icon.endswith("x.jpg")
    assert not any("key=" in c for c in f.calls)


def test_schema_cache_used_offline(tmp_path):
    f = _fetch({API: SCHEMA, PCT: PERCENTS})
    ss.fetch(480, key=KEY, fetch=f, cache_dir=tmp_path, now=lambda: NOW)
    # fresh: no network at all
    f2 = _fetch({})
    assert len(ss.fetch(480, key=KEY, fetch=f2, cache_dir=tmp_path, now=lambda: NOW + 100)) == 2
    assert f2.calls == []
    # stale + offline: still the cache
    late = NOW + 31 * 86400
    assert len(ss.fetch(480, key=KEY, fetch=f2, cache_dir=tmp_path, now=lambda: late)) == 2
    assert f2.calls  # it tried
    # nothing cached + offline
    assert ss.fetch(999, key=None, fetch=f2, cache_dir=tmp_path, now=lambda: NOW) == []
    assert ss.cached(480, tmp_path)[0].name == "Alfa"


def test_corrupt_cache_is_missing(tmp_path):
    (tmp_path / "480.json").write_text("{x")
    assert ss.cached(480, tmp_path) == []
    f = _fetch({API: SCHEMA})
    assert len(ss.fetch(480, key=KEY, fetch=f, cache_dir=tmp_path, now=lambda: NOW)) == 2


def test_global_percent_merged(tmp_path):
    f = _fetch({API: SCHEMA})  # percentages endpoint fails: schema still returned
    infos = ss.fetch(480, key=KEY, fetch=f, cache_dir=tmp_path, now=lambda: NOW)
    assert [i.percent for i in infos] == [None, None]


def test_key_never_leaks_in_errors(tmp_path):
    def fetch(url):
        raise OSError(url)
    assert ss.fetch(480, key=KEY, fetch=fetch, cache_dir=tmp_path, now=lambda: NOW) == []


def test_icon_download_checks_host_magic_and_caches(tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 10
    f = _fetch({"https://cdn.steamstatic.com/a.png": png, "https://evil.example/a.png": png,
                "https://cdn.steamstatic.com/t.png": b"<html>"})
    p = ss.icon_path("https://cdn.steamstatic.com/a.png", tmp_path)
    assert p is None
    p = ss.download_icon("https://cdn.steamstatic.com/a.png", tmp_path, f)
    assert p.read_bytes() == png and p.suffix == ".png"
    assert ss.icon_path("https://cdn.steamstatic.com/a.png", tmp_path) == p
    assert ss.download_icon("https://evil.example/a.png", tmp_path, f) is None
    assert ss.download_icon("http://cdn.steamstatic.com/a.png", tmp_path, f) is None
    assert ss.download_icon("https://cdn.steamstatic.com/t.png", tmp_path, f) is None
    big = _fetch({"https://cdn.steamstatic.com/b.png": png + b"0" * 1_100_000})
    assert ss.download_icon("https://cdn.steamstatic.com/b.png", tmp_path, big) is None


def test_keyed_flag_refetches_when_key_added(tmp_path):
    ss.fetch(480, key=None, fetch=_fetch({COMMUNITY: HTML.encode()}), cache_dir=tmp_path,
             now=lambda: NOW)
    f = _fetch({API: SCHEMA, PCT: PERCENTS})
    infos = ss.fetch(480, key=KEY, fetch=f, cache_dir=tmp_path, now=lambda: NOW + 10)
    assert [i.api_name for i in infos] == ["A", "B"] and f.calls
    f2 = _fetch({})
    assert len(ss.fetch(480, key=KEY, fetch=f2, cache_dir=tmp_path, now=lambda: NOW + 20)) == 2
    assert f2.calls == []


def test_failed_keyed_fetch_falls_back_to_keyless_page(tmp_path):
    f = _fetch({COMMUNITY: HTML.encode()})  # API url raises (403)
    infos = ss.fetch(480, key=KEY, fetch=f, cache_dir=tmp_path, now=lambda: NOW)
    assert [i.name for i in infos] == ["Primeiro & Único", "Segundo"]


def test_icon_fetch_does_not_follow_redirects():
    import urllib.request
    h = ss._NoRedirect()
    req = urllib.request.Request("https://cdn.steamstatic.com/a.png")
    assert h.redirect_request(req, None, 302, "Found", {}, "https://evil.example/x") is None


def test_parser_closes_open_row_when_new_row_starts(tmp_path):
    html = ('<div class="achieveRow"><img src="https://cdn.steamstatic.com/1.jpg">'
            '<h3>Um</h3><h5>d1</h5>'  # missing </div>
            '<div class="achieveRow"><img src="https://cdn.steamstatic.com/2.jpg">'
            '<h3>Dois</h3><h5>d2</h5></div>')
    infos = ss._parse_community(html.encode())
    assert [(i.name, i.description) for i in infos] == [("Um", "d1"), ("Dois", "d2")]


def test_global_percent_merge_partial_and_unknown(tmp_path):
    pct = {"achievementpercentages": {"achievements": [
        {"name": "B", "percent": "7,5"}, {"name": "ZZZ", "percent": 1}, "junk"]}}
    f = _fetch({API: SCHEMA, PCT: pct})
    infos = ss.fetch(480, key=KEY, fetch=f, cache_dir=tmp_path, now=lambda: NOW)
    assert [i.percent for i in infos] == [None, 7.5]

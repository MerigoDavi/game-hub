import json
import os
import threading
from datetime import datetime

from gamehub.core import achievements as ach
from gamehub.core import session
from gamehub.core.achievements import AchievementInfo, Unlock, Watcher
from gamehub.core.bottles import Bottles
from gamehub.core.library import Game, Library

APPID = 480


def _game(cfg, appid=APPID):
    d = cfg.drive_c / "Games/G"
    d.mkdir(parents=True, exist_ok=True)
    g = Game(id="g", name="G", bottle="Jogos", program_name="G",
             exe_path=str(d / "G.exe"), install_dir=str(d), kind="portable",
             steam_appid=appid)
    lib = Library(cfg.library_file)
    lib.add(g)
    lib.save()
    return g


def _goldberg(cfg, data, user="steamuser", folder="Goldberg SteamEmu Saves"):
    p = cfg.drive_c / f"users/{user}/AppData/Roaming/{folder}/{APPID}/achievements.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))
    return p


def _codex(cfg, text):
    p = cfg.drive_c / f"users/Public/Documents/Steam/CODEX/{APPID}/achievements.ini"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def test_goldberg_json_parsed(cfg):
    g = _game(cfg)
    _goldberg(cfg, {"WIN": {"earned": True, "earned_time": 1700000000},
                    "LOSE": {"earned": False, "earned_time": 0}})
    u = ach.read_unlocks(g, cfg, APPID)
    assert set(u) == {"WIN"}
    assert u["WIN"].unlocked_at == datetime.fromtimestamp(1700000000)


def test_gse_folder_parsed(cfg):
    g = _game(cfg)
    _goldberg(cfg, {"A": {"earned": True, "earned_time": 0}}, folder="GSE Saves")
    assert ach.read_unlocks(g, cfg, APPID)["A"].unlocked_at is None


def test_codex_ini_parsed_skips_index(cfg):
    g = _game(cfg)
    _codex(cfg, "[SteamAchievements]\n00000=ACH_ONE\nCount=2\n\n"
                "[ACH_ONE]\nAchieved=1\nUnlockTime=1700000100\n\n"
                "[ACH_TWO]\nAchieved=0\nUnlockTime=0\n")
    u = ach.read_unlocks(g, cfg, APPID)
    assert set(u) == {"ACH_ONE"}
    assert u["ACH_ONE"].unlocked_at == datetime.fromtimestamp(1700000100)


def test_sources_merged_latest_time_wins(cfg):
    g = _game(cfg)
    _goldberg(cfg, {"A": {"earned": True, "earned_time": 1000},
                    "B": {"earned": True, "earned_time": 5000}})
    _codex(cfg, "[A]\nAchieved=1\nUnlockTime=2000\n[C]\nAchieved=1\nUnlockTime=3\n")
    u = ach.read_unlocks(g, cfg, APPID)
    assert set(u) == {"A", "B", "C"}
    assert u["A"].unlocked_at == datetime.fromtimestamp(2000)


def test_malformed_file_skipped(cfg):
    g = _game(cfg)
    p = cfg.drive_c / f"users/a/AppData/Roaming/GSE Saves/{APPID}/achievements.json"
    p.parent.mkdir(parents=True)
    p.write_text("{nope")
    _goldberg(cfg, {"OK": {"earned": True, "earned_time": 1}})
    _codex(cfg, "\x00\x01 not an ini [[[")
    assert set(ach.read_unlocks(g, cfg, APPID)) == {"OK"}


def test_read_never_modifies_files(cfg):
    g = _game(cfg)
    a = _goldberg(cfg, {"A": {"earned": True, "earned_time": 1}})
    b = _codex(cfg, "[A]\nAchieved=1\nUnlockTime=1\n")
    os.utime(a, (1, 1))
    os.utime(b, (2, 2))
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (a, b)]
    files = sorted(os.listdir(a.parent)) + sorted(os.listdir(b.parent))
    ach.read_unlocks(g, cfg, APPID)
    assert before == [(p.read_bytes(), p.stat().st_mtime_ns) for p in (a, b)]
    assert files == sorted(os.listdir(a.parent)) + sorted(os.listdir(b.parent))


def test_find_appid_from_file(cfg):
    g = _game(cfg, appid=None)
    assert ach.find_appid(g) is None
    (cfg.drive_c / "Games/G/steam_appid.txt").write_text("1234\n")
    assert ach.find_appid(g) == 1234
    (cfg.drive_c / "Games/G/steam_appid.txt").unlink()
    s = cfg.drive_c / "Games/G/steam_settings"
    s.mkdir()
    (s / "steam_appid.txt").write_text(" 77 ")
    assert ach.find_appid(g) == 77
    g.steam_appid = 5
    assert ach.find_appid(g) == 5


def test_new_unlocks():
    u = {"B": Unlock("B", datetime(2026, 1, 2)), "A": Unlock("A", datetime(2026, 1, 1)),
         "C": Unlock("C", None)}
    assert ach.new_unlocks(u, ["C"]) == ["A", "B"]
    assert ach.new_unlocks({}, ["x"]) == []


def _info(api, name="N", **kw):
    return AchievementInfo(api, name, kw.get("description", ""), "", "", kw.get("hidden", False),
                           kw.get("percent"))


def test_summary_and_rows_sorting():
    infos = [_info("A", percent=50.0), _info("B", percent=10.0),
             _info("C", percent=90.0, hidden=True, description="x"), _info("D", percent=None)]
    unlocks = {"B": Unlock("B", datetime(2026, 1, 1)), "D": Unlock("D", datetime(2026, 2, 1))}
    assert ach.summary(infos, unlocks) == (2, 4)
    rows = ach.build_rows(infos, unlocks)
    assert [r.api_name for r in rows] == ["D", "B", "C", "A"]
    assert rows[2].description == "Conquista secreta"


def test_rows_without_schema_prettify():
    rows = ach.build_rows([], {"ACH_FIRST_WIN": Unlock("ACH_FIRST_WIN", None)})
    assert rows[0].name == "First win" and rows[0].unlocked


def test_watcher_notifies_once(cfg):
    g = _game(cfg)
    polls = [{}, {"A": Unlock("A", None)}, {"A": Unlock("A", None)},
             {"A": Unlock("A", None), "B": Unlock("B", None)}]
    sent = []
    w = Watcher(g, cfg, read=lambda: polls.pop(0), notify=lambda t, b, i: sent.append((t, b)))
    w.seed()
    for _ in range(3):
        w.poll()
    assert sent == [("Conquista desbloqueada", "A"), ("Conquista desbloqueada", "B")]
    lib = Library(cfg.library_file)
    lib.load()
    assert lib.get("g").achievements_seen == ["A", "B"]


def test_watcher_seeds_existing_silently(cfg):
    g = _game(cfg)
    sent = []
    cur = {"OLD": Unlock("OLD", None)}
    w = Watcher(g, cfg, read=lambda: cur, notify=lambda *a: sent.append(a))
    w.seed()
    w.poll()
    assert sent == []
    cur["NEW"] = Unlock("NEW", None)
    w.poll()
    assert [s[1] for s in sent] == ["New"]
    lib = Library(cfg.library_file)
    lib.load()
    assert lib.get("g").achievements_seen == ["OLD", "NEW"]


def test_watcher_uses_cached_name_and_survives_notify_error(cfg):
    g = _game(cfg)
    (cfg.achievements_dir).mkdir(parents=True)
    (cfg.achievements_dir / f"{APPID}.json").write_text(json.dumps(
        {"fetched": 1, "items": [{"api_name": "A", "name": "Primeira", "description": "",
                                  "icon": "", "icon_gray": "", "hidden": False,
                                  "percent": None}]}))
    sent = []

    def boom(t, b, i):
        sent.append(b)
        raise OSError

    cur = {}
    w = Watcher(g, cfg, read=lambda: cur, notify=boom)
    w.seed()
    cur["A"] = Unlock("A", None)
    w.poll()
    assert sent == ["Primeira"]


def test_session_watcher_runs_during_play(cfg):
    g = _game(cfg)
    sent = []
    t = [1000.0]

    class Proc:
        def wait(self):
            _goldberg(cfg, {"Z": {"earned": True, "earned_time": 9}})
            threading.Event().wait(0.3)
            t[0] += 60
            return 0

    session.play(g, cfg=cfg, bottles=Bottles(cfg), popen=lambda a, n: Proc(),
                 clock=lambda: t[0], power=_NoPower,
                 notify=lambda title, body, icon: sent.append(body), watch_interval=0.02)
    assert sent == ["Z"]


class _NoPower:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_session_without_appid_starts_no_watcher(cfg):
    g = _game(cfg, appid=None)
    before = threading.active_count()
    session.play(g, cfg=cfg, bottles=Bottles(cfg), popen=lambda a, n: type("P", (), {"wait": lambda s: 0})(),
                 power=_NoPower, notify=lambda *a: 1 / 0)
    assert threading.active_count() == before


# ---- review round -------------------------------------------------------

def test_utf8_bom_ini_parsed(cfg):
    g = _game(cfg)
    p = cfg.drive_c / f"users/Public/Documents/Steam/CODEX/{APPID}/achievements.ini"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"\xef\xbb\xbf[A]\r\nAchieved=1\r\nUnlockTime=5\r\n")
    assert set(ach.read_unlocks(g, cfg, APPID)) == {"A"}


def test_utf16_ini_parsed_with_progress_keys(cfg):
    g = _game(cfg)
    p = cfg.drive_c / f"users/Public/Documents/Steam/RUNE/{APPID}/achievements.ini"
    p.parent.mkdir(parents=True)
    p.write_bytes("[A]\r\nAchieved=1\r\nCurProgress=3\r\nMaxProgress=10\r\nUnlockTime=5\r\n"
                  .encode("utf-16"))
    q = cfg.drive_c / f"users/Public/Documents/Steam/CODEX/{APPID}/achievements.ini"
    q.parent.mkdir(parents=True)
    q.write_bytes("[B]\nAchieved=1\nUnlockTime=6\n".encode("utf-16-be").join([b"\xfe\xff", b""]))
    assert set(ach.read_unlocks(g, cfg, APPID)) == {"A", "B"}


def test_json_bom_parsed(cfg):
    g = _game(cfg)
    p = _goldberg(cfg, {})
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps({"A": {"earned": True, "earned_time": 7}}).encode())
    assert set(ach.read_unlocks(g, cfg, APPID)) == {"A"}


def test_keyless_unmatched_names_dropped():
    infos = [_info("", "Primeira vitória"), _info("", "Chefe derrotado"), _info("", "Terceira")]
    unlocks = {"ACH_WIN_1": Unlock("ACH_WIN_1", datetime(2026, 1, 1)),
               "ACH_BOSS": Unlock("ACH_BOSS", None)}
    assert ach.summary(infos, unlocks) == (2, 3)
    rows = ach.build_rows(infos, unlocks)
    assert len(rows) == 5
    assert [r.unlocked for r in rows] == [True, True, False, False, False]
    assert [r.lock_known for r in rows] == [True, True, False, False, False]
    assert rows[0].name == "Win 1"


def test_keyless_name_collision_cannot_inflate():
    infos = [_info("", "Win!"), _info("", "WIN")]
    unlocks = {"WIN": Unlock("WIN", None)}
    assert ach.summary(infos, unlocks) == (1, 2)
    rows = ach.build_rows(infos, unlocks)
    assert sum(r.unlocked for r in rows) == 1 and len(rows) == 2


def test_row_icon_found_the_way_the_dialog_does(tmp_path):
    from gamehub.core import steamschema as ss
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 8
    url = "https://cdn.steamstatic.com/a.png"
    row = ach.Row("A", "A", "", True, None, None, url, "")
    assert ach.row_icon_url(row) == url
    ss.download_icon(url, tmp_path, lambda u: png)
    assert ss.icon_path(ach.row_icon_url(row), tmp_path) is not None
    locked = ach.Row("A", "A", "", False, None, None, url, url + "g")
    assert ach.row_icon_url(locked) == url + "g"


def test_watcher_baseline_silent_even_when_seen_nonempty(cfg):
    g = _game(cfg)
    g.achievements_seen = ["A"]
    Library(cfg.library_file).update_game("g", lambda x: x.achievements_seen.append("A"))
    sent = []
    cur = {"A": Unlock("A", None), "B": Unlock("B", None)}
    w = Watcher(g, cfg, read=lambda: cur, notify=lambda *a: sent.append(a))
    w.seed()
    w.poll()
    assert sent == []
    lib = Library(cfg.library_file)
    lib.load()
    assert lib.get("g").achievements_seen == ["A", "B"]


def test_watcher_failed_seed_baselines_at_first_good_poll(cfg):
    g = _game(cfg)
    calls = []

    def read():
        calls.append(1)
        if len(calls) == 1:
            raise OSError
        return {"OLD": Unlock("OLD", None)} if len(calls) == 2 else {
            "OLD": Unlock("OLD", None), "NEW": Unlock("NEW", None)}
    sent = []
    w = Watcher(g, cfg, read=read, notify=lambda t, b, i: sent.append(b))
    w.seed()
    w.poll()
    assert sent == []
    w.poll()
    assert sent == ["New"]


def test_notify_body_is_markup_escaped(monkeypatch):
    seen = []
    monkeypatch.setattr(ach.subprocess, "Popen", lambda argv, **kw: seen.append(argv))
    ach._notify("T", "A <b>&</b>", None)
    assert seen[0][-1] == "A &lt;b&gt;&amp;&lt;/b&gt;"


def test_decode_utf16le_without_bom():
    from gamehub.core.achievements import _decode
    assert _decode("[ACH_A]\nAchieved=1\n".encode("utf-16-le")).startswith("[ACH_A]")


def test_keyless_summary_capped_at_total():
    from gamehub.core.achievements import AchievementInfo, Unlock, summary
    infos = [AchievementInfo("", f"Nome {i}", "", "", "", False, None) for i in range(2)]
    unlocks = {f"ACH_{i}": Unlock(f"ACH_{i}", None) for i in range(5)}
    assert summary(infos, unlocks) == (2, 2)


JPG = b"\xff\xd8\xff\xe0" + b"0" * 32


def _local(cfg, items, images=("a.jpg", "a_g.jpg")):
    base = cfg.drive_c / "Games/G/steam_settings"
    (base / "achievement_images").mkdir(parents=True, exist_ok=True)
    for name in images:
        (base / "achievement_images" / name).write_bytes(JPG)
    (base / "achievements.json").write_text(json.dumps(items))
    return base


def test_local_schema_reads_goldberg_steam_settings(cfg):
    g = _game(cfg)
    base = _local(cfg, [
        {"name": "ACH_A", "displayName": {"english": "Alpha", "brazilian": "Alfa"},
         "description": "First", "hidden": 0,
         "icon": "achievement_images/a.jpg", "icongray": "achievement_images\\a_g.jpg"},
        {"name": "ACH_B", "displayName": "Beta", "hidden": "1", "icon": "../../escape.jpg"},
        {"displayName": "no api name"},
    ])
    infos = ach.local_schema(g)
    assert [i.api_name for i in infos] == ["ACH_A", "ACH_B"]
    a, b = infos
    assert a.name == "Alfa" and a.description == "First" and not a.hidden
    assert a.icon == str((base / "achievement_images/a.jpg").resolve())
    assert a.icon_gray == str((base / "achievement_images/a_g.jpg").resolve())
    assert b.hidden and b.icon == ""  # paths outside steam_settings are ignored


def test_card_summary_counts_total_from_local_schema(cfg):
    g = _game(cfg)
    _local(cfg, [{"name": "ACH_A"}, {"name": "ACH_B"}, {"name": "ACH_C"}])
    _goldberg(cfg, {"ACH_A": {"earned": True, "earned_time": 1700000000}})
    assert ach.card_summary(g, cfg) == (1, 3)


def test_merge_keeps_local_icons_and_takes_steam_texts():
    local = [AchievementInfo("A", "Alpha", "en", "/x/a.jpg", "/x/ag.jpg", False, None),
             AchievementInfo("B", "Beta", "", "/x/b.jpg", "", False, None)]
    steam = [AchievementInfo("A", "Alfa", "pt", "https://cdn.steamstatic.com/a.jpg", "", False, 12.5),
             AchievementInfo("other", "beta", "", "", "", False, 3.0)]
    a, b = ach.merge_schema(steam, local)
    assert (a.name, a.description, a.icon, a.icon_gray, a.percent) == (
        "Alfa", "pt", "/x/a.jpg", "/x/ag.jpg", 12.5)
    assert b.name == "Beta" and b.percent == 3.0  # matched by name
    assert ach.merge_schema(steam, []) == steam


def test_icon_file_local_and_cached(tmp_path):
    f = tmp_path / "a.jpg"
    f.write_bytes(JPG)
    assert ach.icon_file(str(f), tmp_path) == f
    assert ach.icon_file(str(tmp_path / "missing.jpg"), tmp_path) is None
    assert ach.icon_file("", tmp_path) is None
    assert ach.icon_file("https://cdn.steamstatic.com/x.jpg", tmp_path) is None


def test_user_stats_ini_in_game_folder(cfg):
    g = _game(cfg)
    p = cfg.drive_c / "Games/G/SteamData/user_stats.ini"
    p.parent.mkdir(parents=True)
    p.write_text('[ACHIEVEMENTS]\n"first" = {unlocked = true, time = 1700000000}\n'
                 '"second" = {unlocked = false, time = 0}\n[STATS]\n"x" = {unlocked = true}\n')
    got = ach.read_unlocks(g, cfg, APPID)
    assert list(got) == ["first"]
    assert got["first"].unlocked_at == datetime.fromtimestamp(1700000000)


def test_schema_and_appid_found_next_to_plugin_dll(cfg):
    g = _game(cfg, appid=None)
    plug = cfg.drive_c / "Games/G/G_Data/Plugins/x86_64"
    (plug / "steam_settings").mkdir(parents=True)
    (plug / "steam_api64.dll").write_bytes(b"MZ")
    (plug / "steam_settings/steam_appid.txt").write_text("480")
    (plug / "steam_settings/achievements.json").write_text(json.dumps([{"name": "A"}]))
    assert ach.find_appid(g) == 480
    assert [i.api_name for i in ach.local_schema(g)] == ["A"]
    assert ach.trackable(g, cfg, 480)


def test_drm_free_copy_is_not_trackable(cfg):
    g = _game(cfg)
    assert not ach.trackable(g, cfg, APPID)


def test_progress_reports_latest_unlock(cfg):
    g = _game(cfg)
    _local(cfg, [{"name": "ACH_A", "displayName": "Alpha", "icon": "achievement_images/a.jpg"},
                 {"name": "ACH_B", "displayName": "Beta"}])
    _goldberg(cfg, {"ACH_A": {"earned": True, "earned_time": 1700000500},
                    "ACH_B": {"earned": True, "earned_time": 1700000000}})
    p = ach.progress(g, cfg)
    assert (p.unlocked, p.total, p.last_name) == (2, 2, "Alpha")
    assert p.last_icon is not None and p.last_icon.name == "a.jpg"


def test_rarity_bands():
    assert ach.rarity(None) is None
    assert ach.rarity(3.0)[0] == "ultra"
    assert ach.rarity(12.0)[0] == "rare"
    assert ach.rarity(30.0)[0] == "uncommon"
    assert ach.rarity(70.0) is None


def test_secret_row_keeps_real_text_for_reveal():
    infos = [AchievementInfo("S", "Secret", "Beat the boss", "", "", True, None)]
    (r,) = ach.build_rows(infos, {})
    assert r.description == "Conquista secreta" and r.hidden_text == "Beat the boss"
    (r,) = ach.build_rows(infos, {"S": Unlock("S", None)})
    assert r.description == "Beat the boss" and r.hidden_text == ""



def test_read_unlocks_without_game_reads_bottle(cfg):
    """An uninstalled game's unlocks still live in the bottle."""
    _goldberg(cfg, {"A": {"earned": True, "earned_time": 1}}, folder="GSE Saves")
    assert set(ach.read_unlocks(None, cfg, APPID)) == {"A"}

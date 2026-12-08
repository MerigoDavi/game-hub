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

from gamehub.core.library import Game, Library
from gamehub.core.session import SessionResult
from gamehub.ui.runner import GameRunner


def test_finished_refreshes_playtime_from_disk_not_adds(cfg):
    lib = Library(cfg.library_file)
    lib.add(Game(id="g", name="G", bottle="Jogos", program_name="G",
                 exe_path="x", install_dir="y", kind="portable"))
    lib.save()
    # worker finished: session.play wrote 100 s to disk...
    from datetime import datetime
    lib.add_playtime("g", 100, datetime(2026, 1, 1))
    # ...and the window reloaded before the idle callback ran
    lib.load()
    got = []
    r = GameRunner(lib, None, lambda: None, lambda m: None,
                   on_finished=lambda gid, res, err: got.append((gid, res, err)))
    r.running.add("g")
    r._gen["g"] = 1
    res = SessionResult(seconds=100, returncode=0, quick_exit=False)
    r._finished("g", res, None, 1)
    assert lib.get("g").playtime_s == 100
    assert lib.get("g").last_played
    assert got == [("g", res, None)] and not r.running

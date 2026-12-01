from pathlib import Path

from gamehub.core.running import game_process_running


def _proc(root: Path, pid: int, *args: str) -> None:
    d = root / str(pid)
    d.mkdir(parents=True)
    (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in args) + b"\0")


def _exe(cfg) -> str:
    return str(cfg.drive_c / "Games/Am I Nima/Am I Nima.exe")


def test_detects_running_wine_process(cfg, tmp_path):
    proc = tmp_path / "proc"
    _proc(proc, 100, "/usr/bin/bash")
    _proc(proc, 200, r"C:\Games\Am I Nima\Am I Nima.exe")
    assert game_process_running(_exe(cfg), cfg, proc_root=proc)


def test_case_insensitive_windows_path(cfg, tmp_path):
    proc = tmp_path / "proc"
    _proc(proc, 200, r"c:\games\am i nima\AM I NIMA.EXE", "-some-arg")
    assert game_process_running(_exe(cfg), cfg, proc_root=proc)


def test_not_running(cfg, tmp_path):
    proc = tmp_path / "proc"
    _proc(proc, 100, "/usr/bin/bash")
    _proc(proc, 300, r"C:\Games\Am I Nima\UnityCrashHandler64.exe", "--attach")
    # the launcher's own command line mentions the program name but is not the game
    _proc(proc, 400, "bottles-cli", "run", "-b", "Jogos", "-p", "Am I Nima")
    assert not game_process_running(_exe(cfg), cfg, proc_root=proc)


def test_unreadable_entries_are_skipped(cfg, tmp_path):
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)          # non-numeric entry
    (proc / "500").mkdir()                       # pid without cmdline (exited)
    _proc(proc, 200, r"C:\Games\Am I Nima\Am I Nima.exe")
    assert game_process_running(_exe(cfg), cfg, proc_root=proc)


def test_exe_outside_drive_c_never_matches(cfg, tmp_path):
    proc = tmp_path / "proc"
    _proc(proc, 200, r"C:\Games\Am I Nima\Am I Nima.exe")
    assert not game_process_running("/elsewhere/x.exe", cfg, proc_root=proc)


from gamehub.core.running import windows_program_running


def test_windows_program_running(tmp_path):
    proc = tmp_path / "proc"
    _proc(proc, 1, "/usr/bin/bash")
    _proc(proc, 2, r"C:\windows\system32\services.exe")
    _proc(proc, 3, "wineserver")
    assert windows_program_running(proc) is None
    _proc(proc, 4, r"C:\Games\Am I Nima\Am I Nima.exe", "-monitor", "1")
    assert windows_program_running(proc) == "Am I Nima.exe"


def test_windows_program_running_no_proc(tmp_path):
    assert windows_program_running(tmp_path / "missing") is None


from gamehub.core.running import force_stop


class _B:
    def __init__(self):
        self.stopped = 0

    def stop(self):
        self.stopped += 1


def test_force_stop_waits_until_clear():
    seen = iter(["Game.exe", "Game.exe", None])
    b = _B()
    assert force_stop(b, is_running=lambda: next(seen), sleep=lambda s: None)
    assert b.stopped == 1


def test_force_stop_gives_up():
    assert not force_stop(_B(), is_running=lambda: "Hung.exe", sleep=lambda s: None,
                          timeout=2, step=0.5)

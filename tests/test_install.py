import threading
import time
import subprocess
from pathlib import Path

import pytest
import yaml

from gamehub.core import install as inst
from gamehub.core.bottles import Bottles
from gamehub.core.detect import Source
from gamehub.core.install import (
    InstallFailed,
    finish_install,
    import_existing,
    plan_install,
    run_install,
    silent_args,
    stage_installer,
)
from gamehub.core.library import Game, Library


class FakeProc:
    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0


class FakeBottles(Bottles):
    def __init__(self, cfg, on_run=None):
        super().__init__(cfg, runner=lambda argv: subprocess.CompletedProcess(argv, 0, "", ""))
        self.on_run = on_run
        self.runs = []
        self.added = []
        self.muted = 0
        self.forgotten = 0

    def run_installer(self, exe, args):
        self.muted += 1
        return self.run_exe(exe, args)

    def forget_installers(self):
        self.forgotten += 1

    def run_exe(self, exe, args):
        self.runs.append((exe, list(args)))
        if self.on_run:
            self.on_run(exe, args)
        return FakeProc()

    def add_program(self, name, exe):
        self.added.append((name, exe))


@pytest.fixture(autouse=True)
def fast_poll(monkeypatch):
    monkeypatch.setattr(inst, "POLL_INTERVAL", 0.01)


@pytest.fixture
def lib(cfg):
    return Library(cfg.library_file)


def mkfile(p: Path, data=b"x"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def test_silent_args_inno():
    assert silent_args("inno", r"C:\Games\X") == [
        "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", r"/DIR=C:\Games\X"]


def test_silent_args_nsis():
    assert silent_args("nsis", r"C:\Games\X") == ["/S", r"/D=C:\Games\X"]


def test_stage_generic_dir_copies_related_only(cfg, tmp_path):
    home = tmp_path / "home"
    dl = home / "Downloads"
    exe = mkfile(dl / "setup.exe")
    mkfile(dl / "setup-1.bin")
    mkfile(dl / "data.cab")
    mkfile(dl / "foo.pdf")
    src = Source("installer", dl, exe, "Setup")
    staged_exe, copy = stage_installer(src, cfg, home=home)
    assert copy == cfg.installers_dir / "setup"
    assert staged_exe == copy / "setup.exe"
    assert sorted(p.name for p in copy.iterdir()) == ["data.cab", "setup-1.bin", "setup.exe"]


def test_stage_named_folder_copies_all(cfg, tmp_path):
    home = tmp_path / "home"
    root = home / "Games" / "Cool Game"
    exe = mkfile(root / "setup.exe")
    mkfile(root / "sub" / "a.txt")
    src = Source("installer", root, exe, "Cool Game")
    staged_exe, copy = stage_installer(src, cfg, home=home)
    assert copy == cfg.installers_dir / "Cool Game"
    assert staged_exe == copy / "setup.exe"
    assert (copy / "sub" / "a.txt").is_file()
    # second stage of same name gets a suffix
    _, copy2 = stage_installer(src, cfg, home=home)
    assert copy2 == cfg.installers_dir / "Cool Game 2"


def test_stage_already_in_installers_dir(cfg):
    root = cfg.installers_dir / "X"
    exe = mkfile(root / "setup.exe")
    staged_exe, copy = stage_installer(Source("installer", root, exe, "X"), cfg)
    assert (staged_exe, copy) == (exe, None)


def test_stage_symlinked_source_in_installers_dir_is_already_staged(cfg, tmp_path):
    original = cfg.installers_dir / "Obra"
    exe = mkfile(original / "setup.exe")
    dl = tmp_path / "home" / "Downloads"
    dl.mkdir(parents=True)
    link = dl / "Obra"
    link.symlink_to(original)
    src = Source("installer", link, link / "setup.exe", "Obra")
    staged_exe, copy = stage_installer(src, cfg, home=tmp_path / "home")
    assert copy is None
    assert staged_exe.resolve() == exe.resolve()
    assert sorted(p.name for p in cfg.installers_dir.iterdir()) == ["Obra"]


def test_stage_symlinked_source_elsewhere_copies_real_dir(cfg, tmp_path):
    real = tmp_path / "elsewhere" / "Obra"
    mkfile(real / "setup.exe")
    link = tmp_path / "home" / "Obra"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)
    src = Source("installer", link, link / "setup.exe", "Obra")
    staged_exe, copy = stage_installer(src, cfg, home=tmp_path / "home")
    assert copy is not None and copy.is_dir() and not copy.is_symlink()
    assert (copy / "setup.exe").is_file()


def test_plan_install_unique(cfg, lib):
    src = Source("portable", Path("/nope"), None, "X")
    p = plan_install(src, "Am: I Nima", cfg, lib)
    assert p.target_dir == cfg.drive_c / "Games" / "Am I Nima"
    assert p.game_id == "am-i-nima"
    p.target_dir.mkdir(parents=True)
    assert plan_install(src, "Am: I Nima", cfg, lib).target_dir.name == "Am I Nima 2"


def portable_src(tmp_path):
    root = tmp_path / "home" / "Am I Nima"
    exe = mkfile(root / "Am I Nima.exe", b"x" * 100)
    (root / "Am I Nima_Data").mkdir()
    mkfile(root / "Am I Nima_Data" / "d.dat")
    return Source("portable", root, exe, "Am I Nima")


def test_install_portable(cfg, lib, tmp_path):
    b = FakeBottles(cfg)
    plan = plan_install(portable_src(tmp_path), "Am I Nima", cfg, lib)
    msgs = []
    game = run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: msgs.append((m, n)))
    assert game.status == "ok"
    assert game.kind == "portable"
    assert game.exe_path == str(cfg.drive_c / "Games/Am I Nima/Am I Nima.exe")
    assert game.install_dir == str(cfg.drive_c / "Games/Am I Nima")
    assert game.size_bytes >= 100
    assert b.added == [("Am I Nima", Path(game.exe_path))]
    assert (cfg.apps_dir / "gamehub-am-i-nima.desktop").is_file()
    assert ("Copiando…", None) in msgs
    assert lib.get("am-i-nima").status == "ok"


def installer_src(tmp_path, content=b"Inno Setup Setup Data"):
    root = tmp_path / "home" / "Obra Dinn"
    exe = mkfile(root / "setup.exe", content)
    return Source("installer", root, exe, "Obra Dinn")


def test_install_installer_in_target(cfg, lib, tmp_path):
    def on_run(exe, args):
        target = Path(cfg.drive_c / "Games" / "Obra Dinn")
        mkfile(target / "Obra.exe", b"y" * 50)
        mkfile(target / "unins000.exe")

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    game = run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    exe, args = b.runs[0]
    assert exe.parent.parent == cfg.installers_dir
    assert args == silent_args("inno", r"C:\Games\Obra Dinn")
    assert game.kind == "installer"
    assert game.exe_path.endswith("Games/Obra Dinn/Obra.exe")
    assert game.uninstaller.endswith("unins000.exe")
    assert game.staged_installer is None
    assert not (cfg.installers_dir / "Obra Dinn").exists()


def test_install_unknown_type_is_interactive(cfg, lib, tmp_path):
    def on_run(exe, args):
        mkfile(cfg.drive_c / "Games" / "Obra Dinn" / "Obra.exe")

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path, b"nothing"), "Obra Dinn", cfg, lib)
    run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert b.runs[0][1] == []


def test_installer_runs_muted_and_is_forgotten_after(cfg, lib, tmp_path):
    def on_run(exe, args):
        mkfile(cfg.drive_c / "Games" / "Obra Dinn" / "Obra.exe")

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert b.muted == 1
    assert b.forgotten == 1


def test_failed_installer_is_still_forgotten(cfg, lib, tmp_path):
    b = FakeBottles(cfg)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    with pytest.raises(InstallFailed):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert b.forgotten == 1


def test_install_finds_exe_outside_target(cfg, lib, tmp_path):
    base = cfg.drive_c / "Program Files (x86)" / "DODI-Repacks" / "X"

    def on_run(exe, args):
        mkfile(base / "X.exe", b"y" * 50)
        (base / "X_Data").mkdir()
        mkfile(base / "X_Data" / "a.dat")
        mkfile(base / "unins000.exe")
        mkfile(cfg.drive_c / "windows" / "noise.exe")

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path), "X", cfg, lib)
    game = run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert game.install_dir == str(base)
    assert game.exe_path == str(base / "X.exe")
    assert game.status == "ok"


def test_install_failure_marks_failed(cfg, lib, tmp_path):
    b = FakeBottles(cfg)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    with pytest.raises(InstallFailed):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    game = lib.get(plan.game_id)
    assert game.status == "failed"
    assert game.staged_installer
    assert Path(game.staged_installer).exists()
    assert Library(cfg.library_file) is not None


def test_install_tie_returns_candidates_then_finish(cfg, lib, tmp_path):
    def on_run(exe, args):
        t = cfg.drive_c / "Games" / "Obra Dinn"
        mkfile(t / "One.exe", b"a" * 10)
        mkfile(t / "Two.exe", b"a" * 10)

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    res = run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert isinstance(res, list) and len(res) == 2
    game = finish_install(plan, res[0], cfg=cfg, lib=lib, bottles=b)
    assert game.status == "ok"
    assert game.exe_path == str(res[0])
    assert game.staged_installer is None


def test_program_name_unique(cfg, lib, tmp_path):
    cfg.bottle_yml.write_text(yaml.safe_dump({"External_Programs": {"u": {
        "name": "Am I Nima", "path": "/x/a.exe", "folder": "/x"}}}))
    b = FakeBottles(cfg)
    plan = plan_install(portable_src(tmp_path), "Am I Nima", cfg, lib)
    game = run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert game.program_name == "Am I Nima 2"
    assert b.added[0][0] == "Am I Nima 2"


def test_import_existing(cfg, lib):
    dc = cfg.drive_c
    nima = dc / "Games/Am I Nima"
    obra = dc / "Program Files (x86)/DODI-Repacks/Return of the Obra Dinn"
    mkfile(nima / "Am I Nima.exe")
    mkfile(obra / "ObraDinn.exe")
    mkfile(obra / "unins000.exe")
    cfg.bottle_yml.write_text(yaml.safe_dump({"External_Programs": {
        "a": {"name": "Am I Nima", "executable": "Am I Nima.exe", "folder": str(nima),
              "path": str(nima / "Am I Nima.exe")},
        "b": {"name": "Return of the Obra Dinn", "executable": "ObraDinn.exe",
              "folder": str(obra), "path": str(obra / "ObraDinn.exe")},
    }}))
    cfg.apps_dir.mkdir(parents=True)
    (cfg.apps_dir / "obra-dinn.desktop").write_text("x")
    (cfg.apps_dir / "am-i-nima.desktop").write_text("x")
    b = FakeBottles(cfg)
    games = import_existing(cfg, lib, b)
    assert len(games) == 2
    by = {g.name: g for g in games}
    assert by["Return of the Obra Dinn"].kind == "installer"
    assert by["Return of the Obra Dinn"].uninstaller == str(obra / "unins000.exe")
    assert by["Am I Nima"].kind == "portable"
    assert by["Am I Nima"].uninstaller is None
    assert by["Am I Nima"].status == "ok"
    assert not (cfg.apps_dir / "obra-dinn.desktop").exists()
    assert (cfg.apps_dir / "gamehub-am-i-nima.desktop").is_file()
    assert lib.meta["imported"] is True
    lib2 = Library(cfg.library_file)
    lib2.load()
    assert len(lib2.games()) == 2
    assert import_existing(cfg, lib, b) == []


def test_import_skips_existing_program(cfg, lib):
    nima = cfg.drive_c / "Games/Am I Nima"
    mkfile(nima / "Am I Nima.exe")
    cfg.bottle_yml.write_text(yaml.safe_dump({"External_Programs": {
        "a": {"name": "Am I Nima", "folder": str(nima), "path": str(nima / "Am I Nima.exe")}}}))
    lib.add(Game(id="x", name="X", bottle="Jogos", program_name="Am I Nima",
                 exe_path="", install_dir="", kind="portable"))
    assert import_existing(cfg, lib, FakeBottles(cfg)) == []


def test_stage_failure_cleans_partial_copy(cfg, lib, tmp_path, monkeypatch):
    def bad_cp(src, dst, cancel=None):
        Path(dst).mkdir(parents=True, exist_ok=True)
        raise subprocess.CalledProcessError(1, ["cp"])

    monkeypatch.setattr(inst, "_cp", bad_cp)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    with pytest.raises(InstallFailed):
        run_install(plan, cfg=cfg, lib=lib, bottles=FakeBottles(cfg),
                    progress=lambda m, n: None)
    assert not (cfg.installers_dir / "Obra Dinn").exists()
    assert lib.get(plan.game_id).status == "failed"


def test_finish_install_failure_marks_failed(cfg, lib, tmp_path):
    def on_run(exe, args):
        t = cfg.drive_c / "Games" / "Obra Dinn"
        mkfile(t / "One.exe", b"a" * 10)
        mkfile(t / "Two.exe", b"a" * 10)

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    res = run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)

    def boom(name, exe):
        raise RuntimeError("nope")

    b.add_program = boom
    with pytest.raises(InstallFailed) as ei:
        finish_install(plan, res[0], cfg=cfg, lib=lib, bottles=b)
    assert isinstance(ei.value.__cause__, RuntimeError)
    assert lib.get(plan.game_id).status == "failed"


class HangProc:
    def __init__(self):
        self.done = threading.Event()
        self.terminated = False

    def terminate(self):
        self.terminated = True
        self.done.set()

    def poll(self):
        return 0 if self.done.is_set() else None

    def wait(self, timeout=None):
        self.done.wait(10)
        return 0


class HangBottles(FakeBottles):
    def __init__(self, cfg, on_run=None):
        super().__init__(cfg, on_run)
        self.stopped = 0
        self.proc = HangProc()

    def run_exe(self, exe, args):
        self.runs.append((exe, list(args)))
        if self.on_run:
            self.on_run(exe, args)
        return self.proc

    def stop(self):
        self.stopped += 1


def test_silent_stall_raises_and_stops_bottle(cfg, lib, tmp_path, monkeypatch):
    monkeypatch.setattr(inst, "STALL_GRACE", 0.05)
    monkeypatch.setattr(inst, "STALL_SECONDS", 0.1)
    b = HangBottles(cfg)
    plan = plan_install(installer_src(tmp_path, b"Inno Setup Setup Data"), "Obra Dinn", cfg, lib)
    with pytest.raises(InstallFailed, match="travou"):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None,
                    wait=lambda p: p.wait())
    assert b.proc.terminated and b.stopped == 1
    assert lib.get(plan.game_id).status == "failed"


def test_growing_target_never_stalls(cfg, lib, tmp_path, monkeypatch):
    monkeypatch.setattr(inst, "STALL_GRACE", 0.0)
    monkeypatch.setattr(inst, "STALL_SECONDS", 0.15)
    b = HangBottles(cfg)
    target = tmp_path / "t"
    target.mkdir()
    stop = threading.Event()

    def grow():
        n = 0
        while not stop.is_set():
            n += 1
            (target / "f").write_bytes(b"x" * n)
            time.sleep(0.02)
    threading.Thread(target=grow, daemon=True).start()
    threading.Timer(0.6, b.proc.done.set).start()
    inst._wait_with_progress(b.proc, lambda p: p.wait(), target, lambda m, n: None,
                             bottles=b, stall=True)
    stop.set()
    assert not b.proc.terminated and b.stopped == 0


def test_temp_dir_activity_prevents_stall(cfg, monkeypatch):
    monkeypatch.setattr(inst, "STALL_GRACE", 0.0)
    monkeypatch.setattr(inst, "STALL_SECONDS", 1.0)  # roomy: slow CI runners
    b = HangBottles(cfg)
    temp = cfg.drive_c / "users" / "u" / "AppData" / "Local" / "Temp"
    temp.mkdir(parents=True)
    target = cfg.drive_c / "Games" / "T"
    stop = threading.Event()

    def grow():
        n = 0
        while not stop.is_set():
            n += 1
            (temp / "x").write_bytes(b"x" * n)
            time.sleep(0.02)
    threading.Thread(target=grow, daemon=True).start()
    threading.Timer(2.5, b.proc.done.set).start()
    inst._wait_with_progress(b.proc, lambda p: p.wait(), target, lambda m, n: None,
                             bottles=b, stall=True, cfg=cfg)
    stop.set()
    assert not b.proc.terminated and b.stopped == 0


class StubbornProc(HangProc):
    def __init__(self):
        super().__init__()
        self.killed = False

    def terminate(self):
        self.terminated = True  # ignores it

    def kill(self):
        self.killed = True
        self.done.set()

    def wait(self, timeout=None):
        if timeout is not None:
            if not self.done.wait(0.05):
                raise subprocess.TimeoutExpired("x", timeout)
            return 0
        self.done.wait(10)
        return 0


def test_stall_escalates_to_kill(cfg, lib, tmp_path, monkeypatch):
    monkeypatch.setattr(inst, "STALL_GRACE", 0.05)
    monkeypatch.setattr(inst, "STALL_SECONDS", 0.1)
    b = HangBottles(cfg)
    b.proc = StubbornProc()
    plan = plan_install(installer_src(tmp_path, b"Inno Setup Setup Data"), "Obra Dinn", cfg, lib)
    with pytest.raises(InstallFailed, match="travou"):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None,
                    wait=lambda p: p.wait())
    assert b.proc.terminated and b.proc.killed and b.stopped == 1


def test_fallback_never_picks_a_preexisting_game(cfg, lib, tmp_path):
    # Critical #1: a pre-existing game next to the new one must never be registered as it
    pf = cfg.drive_c / "Program Files (x86)"
    obra = pf / "Obra" / "Return of the Obra Dinn"
    mkfile(obra / "New Game.exe", b"o" * 500)  # name match + biggest: would win ranking
    (obra / "New Game_Data").mkdir()
    ng = pf / "NewPub" / "New Game" / "bin"

    def on_run(exe, args):
        mkfile(ng / "ng.exe", b"n" * 10)
        mkfile(pf / "Common Files" / "Helper" / "helper.exe", b"h" * 10)

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path, b"nothing"), "New Game", cfg, lib)
    res = run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    picked = res if isinstance(res, list) else [Path(res.exe_path)]
    assert all(not p.is_relative_to(obra) for p in picked)
    if not isinstance(res, list):
        assert not Path(res.install_dir).is_relative_to(obra)


def test_finish_refuses_folder_of_another_game(cfg, lib, tmp_path):
    other = cfg.drive_c / "Games" / "Obra"
    exe = mkfile(other / "Obra.exe")
    lib.add(Game(id="obra", name="Obra", bottle="Jogos", program_name="Obra",
                 exe_path=str(exe), install_dir=str(other), kind="installer"))
    lib.save()
    b = FakeBottles(cfg)
    plan = plan_install(installer_src(tmp_path), "New", cfg, lib)
    lib.add(Game(id=plan.game_id, name="New", bottle="Jogos", program_name="New",
                 exe_path="", install_dir=str(plan.target_dir), kind="installer",
                 status="installing"))
    with pytest.raises(InstallFailed):
        finish_install(plan, exe, cfg=cfg, lib=lib, bottles=b)
    assert b.added == []
    assert lib.get(plan.game_id).status == "failed"
    assert lib.get("obra").install_dir == str(other)


def test_portable_exe_in_generic_dir_copies_only_its_files(cfg, lib, tmp_path):
    # Important #3: never copy all of ~/Downloads into the bottle
    home = tmp_path / "home"
    dl = home / "Downloads"
    exe = mkfile(dl / "Cool.exe", b"x" * 100)
    mkfile(dl / "Cool_Data" / "d.dat")
    mkfile(dl / "UnityPlayer.dll")
    mkfile(dl / "MonoBleedingEdge" / "m.dll")
    mkfile(dl / "taxes.pdf")
    mkfile(dl / "Other Game" / "o.exe")
    src = Source("portable", dl, exe, "Cool")
    plan = plan_install(src, "Cool", cfg, lib)
    game = run_install(plan, cfg=cfg, lib=lib, bottles=FakeBottles(cfg),
                       progress=lambda m, n: None, home=home)
    copied = sorted(p.name for p in Path(game.install_dir).iterdir())
    assert copied == ["Cool.exe", "Cool_Data", "MonoBleedingEdge", "UnityPlayer.dll"]


def test_portable_generic_dir_without_exe_fails(cfg, lib, tmp_path):
    home = tmp_path / "home"
    dl = home / "Downloads"
    mkfile(dl / "taxes.pdf")
    src = Source("portable", dl, None, "X")
    plan = plan_install(src, "X", cfg, lib)
    with pytest.raises(InstallFailed):
        run_install(plan, cfg=cfg, lib=lib, bottles=FakeBottles(cfg),
                    progress=lambda m, n: None, home=home)
    assert not plan.target_dir.exists()


def test_interactive_retry_keeps_tracking_the_staged_copy(cfg, lib, tmp_path):
    # Important #5: if the retry fails too, "Remover" must still know the hub's copy
    b = FakeBottles(cfg)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    with pytest.raises(InstallFailed):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    staged = Path(lib.get(plan.game_id).staged_installer)
    retry = inst.retry_plan(plan, staged)
    assert retry.source.root == staged and retry.source.exe == staged / "setup.exe"
    with pytest.raises(InstallFailed):
        run_install(retry, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None,
                    interactive=True)
    assert lib.get(plan.game_id).staged_installer == str(staged)
    assert staged.exists()


def test_interactive_retry_success_removes_staged_copy(cfg, lib, tmp_path):
    b = FakeBottles(cfg)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    with pytest.raises(InstallFailed):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    staged = Path(lib.get(plan.game_id).staged_installer)
    b.on_run = lambda exe, args: mkfile(plan.target_dir / "Obra.exe")
    game = run_install(inst.retry_plan(plan, staged), cfg=cfg, lib=lib, bottles=b,
                       progress=lambda m, n: None, interactive=True)
    assert game.status == "ok" and game.staged_installer is None
    assert not staged.exists()


def test_failed_card_does_not_block_reinstall(cfg, lib, tmp_path):
    # Re-review N1: a leftover failed entry must not block the same game's reinstall
    b = FakeBottles(cfg)
    plan = plan_install(installer_src(tmp_path), "Foo Game", cfg, lib)
    with pytest.raises(InstallFailed):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert lib.get(plan.game_id).status == "failed"
    plan2 = plan_install(installer_src(tmp_path), "Foo Game", cfg, lib)
    assert plan2.target_dir != plan.target_dir  # claimed by the failed card
    b.on_run = lambda exe, args: mkfile(plan2.target_dir / "Foo.exe")
    game = run_install(plan2, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None)
    assert game.status == "ok"


def test_finish_ignores_overlap_with_failed_entries(cfg, lib, tmp_path):
    folder = cfg.drive_c / "Games" / "Foo"
    exe = mkfile(folder / "Foo.exe")
    lib.add(Game(id="old", name="Foo", bottle="Jogos", program_name="Foo", exe_path="",
                 install_dir=str(folder), kind="installer", status="failed"))
    plan = plan_install(installer_src(tmp_path), "Foo", cfg, lib)
    lib.add(Game(id=plan.game_id, name="Foo", bottle="Jogos", program_name="Foo 2",
                 exe_path="", install_dir=str(plan.target_dir), kind="installer",
                 status="installing"))
    game = finish_install(plan, exe, cfg=cfg, lib=lib, bottles=FakeBottles(cfg))
    assert game.status == "ok"


# ---- cancel -----------------------------------------------------------------
def _hash_tree(root: Path) -> dict[str, str]:
    import hashlib
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class SlowCp:
    """Stands in for a long `cp`: leaves a partial destination, runs until killed."""
    made: list = []

    def __init__(self, argv, **kw):
        self.args = argv
        self.killed = threading.Event()
        Path(argv[-1]).mkdir(parents=True, exist_ok=True)
        (Path(argv[-1]) / "half").write_bytes(b"h")
        SlowCp.made.append(self)

    def wait(self, timeout=None):
        if self.killed.wait(timeout if timeout is not None else 10):
            return -9
        raise subprocess.TimeoutExpired(self.args, timeout)

    def poll(self):
        return -9 if self.killed.is_set() else None

    def kill(self):
        self.killed.set()


@pytest.fixture
def slow_cp(monkeypatch):
    SlowCp.made = []
    monkeypatch.setattr(inst.subprocess, "Popen", SlowCp)
    return SlowCp


def test_cancel_during_copy_cleans_up(cfg, lib, tmp_path, slow_cp):
    root = tmp_path / "games" / "Obra"
    mkfile(root / "Obra.exe", b"g" * 100)
    src = Source("portable", root, root / "Obra.exe", "Obra")
    cancel = threading.Event()
    b = HangBottles(cfg)
    plan = plan_install(src, "Obra", cfg, lib)
    threading.Timer(0.3, cancel.set).start()
    with pytest.raises(inst.InstallCancelled):
        run_install(plan, cfg=cfg, lib=lib, bottles=b,
                    progress=lambda m, n: None, cancel=cancel)
    assert slow_cp.made and slow_cp.made[0].killed.is_set()
    assert lib.get(plan.game_id) is None
    assert not plan.target_dir.exists()
    assert b.stopped == 0  # no installer ran: a game opened meanwhile must survive
    assert (root / "Obra.exe").read_bytes() == b"g" * 100


def test_cancel_during_staging_removes_staged_copy(cfg, lib, tmp_path, slow_cp):
    cancel = threading.Event()
    b = HangBottles(cfg)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    threading.Timer(0.3, cancel.set).start()
    with pytest.raises(inst.InstallCancelled):
        run_install(plan, cfg=cfg, lib=lib, bottles=b,
                    progress=lambda m, n: None, cancel=cancel)
    assert slow_cp.made and slow_cp.made[0].killed.is_set()
    assert lib.get(plan.game_id) is None
    assert not any(cfg.installers_dir.iterdir())
    assert b.stopped == 0 and not b.runs


def test_cancel_during_installer_stops_bottle(cfg, lib, tmp_path):
    cancel = threading.Event()

    def on_run(exe, args):
        mkfile(cfg.drive_c / "Games" / "Obra Dinn" / "half.dat")
        threading.Timer(0.1, cancel.set).start()
    b = HangBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path), "Obra Dinn", cfg, lib)
    with pytest.raises(inst.InstallCancelled):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None,
                    cancel=cancel)
    assert b.proc.terminated and b.stopped >= 1
    assert lib.get(plan.game_id) is None
    assert not plan.target_dir.exists()
    assert not any(cfg.installers_dir.iterdir())


def test_cancel_never_touches_source(cfg, lib, tmp_path):
    src = installer_src(tmp_path)
    mkfile(src.root / "data.bin", b"d" * 30)
    before = _hash_tree(src.root)
    cancel = threading.Event()
    b = HangBottles(cfg, lambda e, a: threading.Timer(0.05, cancel.set).start())
    plan = plan_install(src, "Obra Dinn", cfg, lib)
    with pytest.raises(inst.InstallCancelled):
        run_install(plan, cfg=cfg, lib=lib, bottles=b, progress=lambda m, n: None,
                    cancel=cancel)
    assert _hash_tree(src.root) == before


def test_cancel_after_finish_is_ignored(cfg, lib, tmp_path):
    root = tmp_path / "games" / "Obra"
    mkfile(root / "Obra.exe", b"g" * 100)
    src = Source("portable", root, root / "Obra.exe", "Obra")
    cancel = threading.Event()
    plan = plan_install(src, "Obra", cfg, lib)
    game = run_install(plan, cfg=cfg, lib=lib, bottles=FakeBottles(cfg),
                       progress=lambda m, n: None, cancel=cancel)
    cancel.set()
    assert lib.get(plan.game_id).status == "ok" and game.status == "ok"
    assert plan.target_dir.exists()


def test_game_root_deep_exe(cfg):
    games = cfg.drive_c / "Games"
    exe = games / "Hollow" / "Hollow" / "Binaries" / "Win64" / "Hollow-Win64-Shipping.exe"
    assert inst.game_root(exe, games) == games / "Hollow"


def test_game_root_outside_games_dir(cfg):
    games = cfg.drive_c / "Games"
    exe = cfg.drive_c / "Program Files" / "X" / "X.exe"
    assert inst.game_root(exe, games) == exe.parent


def _other_app_unins(cfg, parent):
    other = parent / "Other"
    mkfile(other / "unins000.exe")
    mkfile(other / "data.bin", b"z" * 500)


def test_finish_install_exe_in_program_files_does_not_adopt_other_uninstaller(cfg, lib, tmp_path):
    def on_run(exe, args):
        t = cfg.drive_c / "Games" / "Solo"
        mkfile(t / "One.exe", b"a" * 10)
        mkfile(t / "Two.exe", b"a" * 10)

    b = FakeBottles(cfg, on_run)
    plan = plan_install(installer_src(tmp_path), "Solo", cfg, lib)
    assert isinstance(run_install(plan, cfg=cfg, lib=lib, bottles=b,
                                  progress=lambda m, n: None), list)
    pf = cfg.drive_c / "Program Files"
    exe = pf / "Solo.exe"
    mkfile(exe, b"a" * 7)
    _other_app_unins(cfg, pf)
    game = finish_install(plan, exe, cfg=cfg, lib=lib, bottles=b)
    assert game.install_dir == str(pf)
    assert game.uninstaller is None and game.save_dir is None
    assert game.size_bytes == 7


def test_import_existing_shallow_folder_has_no_uninstaller(cfg, lib):
    pf = cfg.drive_c / "Program Files"
    exe = pf / "Solo.exe"
    mkfile(exe, b"a" * 5)
    _other_app_unins(cfg, pf)
    cfg.bottle_yml.write_text(yaml.safe_dump({"External_Programs": {
        "a": {"name": "Solo", "folder": str(pf), "path": str(exe)}}}))
    cfg.apps_dir.mkdir(parents=True)
    (g,) = import_existing(cfg, lib, FakeBottles(cfg))
    assert g.uninstaller is None and g.kind == "portable" and g.size_bytes == 5

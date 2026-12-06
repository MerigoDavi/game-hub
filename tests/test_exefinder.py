from pathlib import Path

from gamehub.core.exefinder import pick_exe, rank_exes


def _touch(path: Path, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def test_unity_exe_wins(tmp_path):
    folder = tmp_path / "Return of the Obra Dinn"
    _touch(folder / "ObraDinn.exe", 1000)
    (folder / "ObraDinn_Data").mkdir()
    _touch(folder / "UnityCrashHandler64.exe", 2000)
    _touch(folder / "Uninstall" / "unins000.exe", 3000)
    _touch(folder / "UnityPlayer.dll", 10)

    assert pick_exe(folder, "Return of the Obra Dinn") == folder / "ObraDinn.exe"


def test_ignored_only_returns_none(tmp_path):
    folder = tmp_path / "Game"
    _touch(folder / "Uninstall" / "unins000.exe")

    assert pick_exe(folder, "Game") is None
    assert rank_exes(folder, "Game") == []


def test_tie_returns_list(tmp_path):
    folder = tmp_path / "Zeta"
    a = _touch(folder / "a.exe", 100)
    b = _touch(folder / "b.exe", 100)

    result = pick_exe(folder, "Zeta")
    assert isinstance(result, list)
    assert len(result) == 2
    assert set(result) == {a, b}


def test_single_candidate_returns_path(tmp_path):
    folder = tmp_path / "Solo"
    exe = _touch(folder / "whatever.exe")

    assert pick_exe(folder, "Solo") == exe


def test_depth_limit(tmp_path):
    folder = tmp_path / "Deep"
    too_deep = _touch(folder / "a" / "b" / "c" / "d" / "e" / "f" / "Deep.exe", 5000)
    ok = _touch(folder / "a" / "b" / "c" / "d" / "e" / "Deep.exe", 10)

    paths = [p for p, _ in rank_exes(folder, "Deep")]
    assert ok in paths
    assert too_deep not in paths


def test_ignore_globs_case_insensitive(tmp_path):
    folder = tmp_path / "Game"
    _touch(folder / "VCREDIST_x64.exe")
    _touch(folder / "DXSETUP.exe")
    _touch(folder / "Game_Setup.exe")
    _touch(folder / "Game.exe")

    assert [p for p, _ in rank_exes(folder, "Game")] == [folder / "Game.exe"]


def test_unreal_prefers_root_stub(tmp_path):
    folder = tmp_path / "Hollow"
    _touch(folder / "Hollow.exe", 200)
    (folder / "Engine").mkdir()
    _touch(folder / "Hollow" / "Binaries" / "Win64" / "Hollow-Win64-Shipping.exe", 90000)

    assert pick_exe(folder, "Hollow") == folder / "Hollow.exe"


def test_unreal_without_stub_picks_shipping(tmp_path):
    folder = tmp_path / "Hollow"
    _touch(folder / "Hollow" / "Binaries" / "Win64" / "Hollow-Win64-Shipping.exe", 90000)
    _touch(folder / "Tools" / "a" / "b" / "helper.exe", 100)

    assert pick_exe(folder, "Hollow") == (
        folder / "Hollow" / "Binaries" / "Win64" / "Hollow-Win64-Shipping.exe"
    )

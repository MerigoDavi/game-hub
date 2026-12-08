from pathlib import Path

from gamehub.core import disk
from gamehub.core.detect import Source


def _file(p: Path, n: int) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * n)


def test_needed_installer_factor(tmp_path):
    root = tmp_path / "Setup"
    _file(root / "setup.exe", 600)
    _file(root / "data.bin", 400)
    src = Source("installer", root, root / "setup.exe", "Jogo")
    assert disk.needed_bytes(src, home=tmp_path / "home") == 2500


def test_needed_portable_counts_copied_files_only(tmp_path):
    home = tmp_path / "home"
    dl = home / "Downloads"
    _file(dl / "Game.exe", 100)
    _file(dl / "Game_Data" / "a.bin", 200)
    _file(dl / "helper.dll", 50)
    _file(dl / "unrelated.iso", 10_000)
    src = Source("portable", dl, dl / "Game.exe", "Game")
    assert disk.needed_bytes(src, home=home) == 350
    own = tmp_path / "Own"
    _file(own / "Game.exe", 100)
    _file(own / "big.pak", 900)
    assert disk.needed_bytes(Source("portable", own, own / "Game.exe", "G"),
                             home=home) == 1000


def test_free_bytes_nonexistent_target_uses_parent(tmp_path):
    deep = tmp_path / "a" / "b" / "c"
    assert disk.free_bytes(deep) == disk.free_bytes(tmp_path) > 0


def test_check_reports_shortfall(tmp_path, monkeypatch):
    root = tmp_path / "G"
    _file(root / "g.exe", 100)
    src = Source("portable", root, root / "g.exe", "G")
    monkeypatch.setattr(disk, "free_bytes", lambda p: 50)
    assert disk.check(src, tmp_path, home=tmp_path / "h") == (False, 100, 50)


def test_needed_installer_in_generic_dir_counts_own_files_only(tmp_path):
    home = tmp_path / "home"
    dl = home / "Downloads"
    _file(dl / "setup.exe", 100)
    _file(dl / "setup-1.bin", 300)
    _file(dl / "extra.bin", 100)
    _file(dl / "movie.mkv", 50_000)
    src = Source("installer", dl, dl / "setup.exe", "Jogo")
    assert disk.needed_bytes(src, home=home) == int(500 * 2.5)

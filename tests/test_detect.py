from pathlib import Path

import pytest

from gamehub.core.detect import (
    ArchiveError,
    classify,
    clean_name,
    installer_type,
    is_generic_dir,
    safe_folder_name,
)

INNO = b"MZ" + b"\0" * 100 + b"Inno Setup Setup Data (5.5.0) (u)" + b"\0" * 50


@pytest.mark.parametrize("raw,expected", [
    ("Return of the Obra Dinn [DODI Repack]", "Return of the Obra Dinn"),
    ("Am.I.Nima", "Am I Nima"),
    ("Hollow_Knight v1.5.78 (GOG)", "Hollow Knight"),
    ("Some Game-FitGirl Repack Build 12345", "Some Game"),
])
def test_clean_name(raw, expected):
    assert clean_name(raw) == expected


def test_safe_folder_name():
    assert safe_folder_name('Game: Part 2? ') == "Game Part 2"
    assert safe_folder_name("???") == "Jogo"
    assert safe_folder_name("a.b. ") == "a.b"


def test_safe_folder_name_is_plain_ascii():
    # repack tools (FitGirl unarc) break on paths with symbols like ™
    assert safe_folder_name("NieR Replicant™ ver.1.22474487139") == "NieR Replicant ver.1.22474487139"
    assert safe_folder_name("Pokémon® Ação © 2") == "Pokemon Acao 2"
    assert safe_folder_name("Jogo ★ Estrela") == "Jogo Estrela"
    assert safe_folder_name("ゲーム") == "Jogo"


def test_inno_detected(tmp_path):
    exe = tmp_path / "x.exe"
    exe.write_bytes(INNO)
    assert installer_type(exe) == "inno"


def test_nsis_and_none(tmp_path):
    a = tmp_path / "a.exe"
    a.write_bytes(b"MZ" + b"Nullsoft Install System")
    b = tmp_path / "b.exe"
    b.write_bytes(b"MZ" + b"nothing")
    assert installer_type(a) == "nsis"
    assert installer_type(b) is None


def test_classify_installer_folder(tmp_path):
    d = tmp_path / "X [DODI Repack]"
    d.mkdir()
    (d / "ObraDinn.exe").write_bytes(INNO)
    (d / "data1.doi").write_bytes(b"0")
    s = classify(d)
    assert s.kind == "installer"
    assert s.exe == d / "ObraDinn.exe"
    assert s.root == d
    assert s.suggested_name == "X"


def test_classify_setup_name(tmp_path):
    d = tmp_path / "Foo"
    d.mkdir()
    (d / "setup.exe").write_bytes(b"MZ")
    assert classify(d).kind == "installer"


def test_classify_selected_exe(tmp_path):
    d = tmp_path / "Foo"
    d.mkdir()
    exe = d / "ObraDinn.exe"
    exe.write_bytes(INNO)
    s = classify(exe)
    assert s.kind == "installer" and s.root == d and s.exe == exe
    assert s.suggested_name == "Foo"


def test_classify_portable_unity(tmp_path):
    top = tmp_path / "Am.I.Nima"
    game = top / "game"
    (game / "Am I Nima_Data").mkdir(parents=True)
    (game / "Am I Nima.exe").write_bytes(b"MZ")
    (game / "UnityPlayer.dll").write_bytes(b"MZ")
    (top / "readme.txt").write_text("x")
    s = classify(top)
    assert s.kind == "portable"
    assert s.root == game
    assert s.exe == game / "Am I Nima.exe"
    assert s.suggested_name == "Am I Nima"


def test_generic_dir_uses_exe_stem(tmp_path):
    home = tmp_path
    d = home / "Downloads"
    d.mkdir()
    (d / "Cool.Game.exe").write_bytes(b"MZ")
    (d / "UnityPlayer.dll").write_bytes(b"MZ")
    s = classify(d / "Cool.Game.exe", home=home)
    assert s.suggested_name == "Cool Game"


def test_is_generic_dir(tmp_path):
    assert is_generic_dir(tmp_path, tmp_path)
    assert is_generic_dir(tmp_path / "Downloads", tmp_path)
    assert not is_generic_dir(tmp_path / "Games", tmp_path)


def test_no_exe(tmp_path):
    with pytest.raises(ValueError, match="Nenhum .exe encontrado"):
        classify(tmp_path)


@pytest.mark.parametrize("n", ["a.rar", "a.zip", "a.7z", "a.iso"])
def test_archive_rejected(tmp_path, n):
    with pytest.raises(ArchiveError, match="Extraia o arquivo primeiro"):
        classify(tmp_path / n)


def test_generic_dir_without_a_clear_exe_is_refused(tmp_path):
    d = tmp_path / "Downloads"
    d.mkdir()
    (d / "a.exe").write_bytes(b"MZ")
    (d / "b.exe").write_bytes(b"MZ")
    with pytest.raises(ValueError, match="pasta do jogo"):
        classify(d, home=tmp_path)


def test_symlinked_downloads_is_still_generic(tmp_path):
    real = tmp_path / "disk2" / "Downloads"
    real.mkdir(parents=True)
    home = tmp_path / "home"
    home.mkdir()
    (home / "Downloads").symlink_to(real)
    assert is_generic_dir(home / "Downloads", home)
    assert is_generic_dir(real, home)
    assert not is_generic_dir(tmp_path / "disk2", home)

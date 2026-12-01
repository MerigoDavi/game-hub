from gamehub.core import desktop
from gamehub.core.desktop import LEGACY_DESKTOP, remove_entry, remove_legacy, write_entry
from gamehub.core.library import Art, Game


def make_game(**kw):
    base = dict(id="obra-dinn", name="Return of the Obra Dinn", bottle="Jogos",
                program_name="Obra Dinn", exe_path="C:\\x.exe", install_dir="C:\\x",
                kind="installer")
    base.update(kw)
    return Game(**base)


def test_write_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop.subprocess, "run", lambda *a, **k: None)
    apps = tmp_path / "apps"
    p = write_entry(make_game(), "flatpak run x", None, apps)
    assert p == apps / "gamehub-obra-dinn.desktop"
    lines = p.read_text().splitlines()
    assert lines[0] == "[Desktop Entry]"
    for l in ("Type=Application", "Name=Return of the Obra Dinn", "Exec=flatpak run x",
              "Icon=applications-games", "Categories=Game;", "X-GameHub-Id=obra-dinn"):
        assert l in lines


def test_write_entry_icon_and_newline_name(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop.subprocess, "run", lambda *a, **k: None)
    p = write_entry(make_game(name="A\nB"), "x", "/c.png", tmp_path)
    lines = p.read_text().splitlines()
    assert "Name=A B" in lines and "Icon=/c.png" in lines


def test_update_db_missing_is_ignored(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(desktop.subprocess, "run", boom)
    assert write_entry(make_game(), "x", None, tmp_path).exists()


def test_remove_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop.subprocess, "run", lambda *a, **k: None)
    p = write_entry(make_game(), "x", None, tmp_path)
    remove_entry("obra-dinn", tmp_path)
    assert not p.exists()


def test_remove_entry_ignores_foreign(tmp_path):
    p = tmp_path / "gamehub-foo.desktop"
    p.write_text("[Desktop Entry]\nName=Foo\n")
    remove_entry("foo", tmp_path)
    assert p.exists()
    p.write_text("[Desktop Entry]\nX-GameHub-Id=foo2\n")
    remove_entry("foo", tmp_path)
    assert p.exists()
    remove_entry("missing", tmp_path)


def test_remove_legacy(tmp_path):
    for n in LEGACY_DESKTOP:
        (tmp_path / n).write_text("x")
    keep = tmp_path / "other.desktop"
    keep.write_text("x")
    assert sorted(remove_legacy(tmp_path)) == sorted(LEGACY_DESKTOP)
    assert keep.exists() and remove_legacy(tmp_path) == []

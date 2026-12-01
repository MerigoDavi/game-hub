import pytest

from gamehub.core.safety import UnsafeDelete, safe_rmtree


def test_refuses_drive_c_root(cfg):
    with pytest.raises(UnsafeDelete):
        safe_rmtree(cfg.drive_c, cfg)
    assert cfg.drive_c.exists()


def test_refuses_home(cfg, tmp_path):
    with pytest.raises(UnsafeDelete):
        safe_rmtree(tmp_path, cfg)
    assert tmp_path.exists()


@pytest.mark.parametrize("rel", ["Games", "Program Files (x86)", "users", "windows"])
def test_refuses_top_level(cfg, rel):
    d = cfg.drive_c / rel
    d.mkdir()
    with pytest.raises(UnsafeDelete):
        safe_rmtree(d, cfg)
    assert d.exists()


def test_refuses_windows_and_users_subtrees(cfg):
    w = cfg.drive_c / "windows/system32"
    w.mkdir(parents=True)
    u = cfg.drive_c / "users/bob/Documents"
    u.mkdir(parents=True)
    for p in (w, u):
        with pytest.raises(UnsafeDelete):
            safe_rmtree(p, cfg, allow_save_dir=True)
        assert p.exists()


def test_symlink_in_drive_c_only_link_removed(cfg, tmp_path):
    # was test_refuses_symlink_escape: a link inside drive_c is now unlinked (never followed)
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "f").write_text("x")
    (cfg.drive_c / "Games").mkdir()
    evil = cfg.drive_c / "Games/evil"
    evil.symlink_to(precious)
    safe_rmtree(evil, cfg)
    assert not evil.is_symlink()
    assert (precious / "f").exists()


def test_symlink_outside_allow_list_refused(cfg, tmp_path):
    precious = tmp_path / "precious"
    precious.mkdir()
    link = tmp_path / "link"
    link.symlink_to(precious)
    with pytest.raises(UnsafeDelete):
        safe_rmtree(link, cfg)
    assert link.is_symlink() and precious.exists()


def test_staged_symlink_to_original_removes_only_link(cfg):
    cfg.installers_dir.mkdir(parents=True)
    original = cfg.installers_dir / "Obra"
    original.mkdir()
    (original / "setup.exe").write_text("x")
    link = cfg.installers_dir / "Obra 2"
    link.symlink_to(original)
    safe_rmtree(link, cfg, staged={link})
    assert not link.is_symlink() and not link.exists()
    assert (original / "setup.exe").is_file()


def test_refuses_dotdot_escape(cfg, tmp_path):
    (cfg.drive_c / "Games/X").mkdir(parents=True)
    with pytest.raises(UnsafeDelete):
        safe_rmtree(cfg.drive_c / "Games/X/../../..", cfg)


def test_allows_game_dir(cfg):
    d = cfg.drive_c / "Games/X"
    d.mkdir(parents=True)
    (d / "a.exe").write_text("x")
    safe_rmtree(d, cfg)
    assert not d.exists()
    assert (cfg.drive_c / "Games").exists()


def test_allows_nested_program_files(cfg):
    d = cfg.drive_c / "Program Files (x86)/DODI-Repacks/Obra Dinn"
    d.mkdir(parents=True)
    safe_rmtree(d, cfg)
    assert not d.exists()
    safe_rmtree(cfg.drive_c / "Program Files (x86)/DODI-Repacks", cfg)


def test_allows_file(cfg):
    f = cfg.drive_c / "Games/x.txt"
    f.parent.mkdir()
    f.write_text("x")
    safe_rmtree(f, cfg)
    assert not f.exists()


def test_missing_is_noop(cfg):
    safe_rmtree(cfg.drive_c / "Games/nope", cfg)


def test_save_dir_needs_flag(cfg):
    low = cfg.drive_c / "users/bob/AppData/LocalLow"
    d = low / "HO! Games/Am I Nima"
    d.mkdir(parents=True)
    with pytest.raises(UnsafeDelete):
        safe_rmtree(d, cfg)
    assert d.exists()
    with pytest.raises(UnsafeDelete):
        safe_rmtree(low, cfg, allow_save_dir=True)
    safe_rmtree(d, cfg, allow_save_dir=True)
    assert not d.exists()
    with pytest.raises(UnsafeDelete):
        safe_rmtree(low / "HO! Games", cfg, allow_save_dir=True)


def test_save_dir_flag_does_not_allow_other_appdata(cfg):
    d = cfg.drive_c / "users/bob/AppData/Roaming/Foo"
    d.mkdir(parents=True)
    with pytest.raises(UnsafeDelete):
        safe_rmtree(d, cfg, allow_save_dir=True)


def test_data_dir(cfg):
    sub = cfg.data_dir / "art/x"
    sub.mkdir(parents=True)
    safe_rmtree(sub, cfg)
    assert not sub.exists()
    with pytest.raises(UnsafeDelete):
        safe_rmtree(cfg.data_dir, cfg)


def test_staged(cfg, tmp_path):
    cfg.installers_dir.mkdir()
    copy = cfg.installers_dir / "setup-copy"
    copy.mkdir()
    other = cfg.installers_dir / "user-original"
    other.mkdir()
    with pytest.raises(UnsafeDelete):
        safe_rmtree(other, cfg)
    safe_rmtree(copy, cfg, staged={copy})
    assert not copy.exists() and other.exists()


def test_staged_must_be_inside_installers(cfg, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(UnsafeDelete):
        safe_rmtree(outside, cfg, staged={outside})
    with pytest.raises(UnsafeDelete):
        safe_rmtree(cfg.installers_dir, cfg, staged={cfg.installers_dir})


def test_save_dir_needs_company_and_product(cfg):
    low = cfg.drive_c / "users/bob/AppData/LocalLow"
    company = low / "Studio"
    product = company / "Game"
    product.mkdir(parents=True)
    with pytest.raises(UnsafeDelete):
        safe_rmtree(company, cfg, allow_save_dir=True)
    assert company.exists()
    safe_rmtree(product, cfg, allow_save_dir=True)
    assert not product.exists()


def test_windows_guard_even_if_data_dir_contains_drive_c(cfg):
    import dataclasses
    w = cfg.drive_c / "windows/system32"
    w.mkdir(parents=True)
    bad = dataclasses.replace(cfg, data_dir=cfg.drive_c.parent)
    with pytest.raises(UnsafeDelete):
        safe_rmtree(w, bad)
    assert w.exists()

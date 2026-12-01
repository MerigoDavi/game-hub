from gamehub.config import load_config


def test_defaults(tmp_path):
    c = load_config(home=tmp_path)
    assert c.bottle == "Jogos"
    assert c.bottle_dir == tmp_path / ".var/app/com.usebottles.bottles/data/bottles/bottles/Jogos"
    assert c.installers_dir == tmp_path / "Games/Instaladores"
    assert c.library_file == tmp_path / ".local/share/game-hub/library.json"


def test_override_bottle(tmp_path):
    (tmp_path / ".config/game-hub").mkdir(parents=True)
    (tmp_path / ".config/game-hub/config.json").write_text('{"bottle": "JogosTeste"}')
    assert load_config(home=tmp_path).bottle == "JogosTeste"


def test_corrupt_config_falls_back_to_defaults(tmp_path):
    (tmp_path / ".config/game-hub").mkdir(parents=True)
    (tmp_path / ".config/game-hub/config.json").write_text("{oops")
    errors = []
    c = load_config(home=tmp_path, errors=errors)
    assert c.bottle == "Jogos" and errors


def test_non_object_config_falls_back(tmp_path):
    (tmp_path / ".config/game-hub").mkdir(parents=True)
    (tmp_path / ".config/game-hub/config.json").write_text("[]")
    assert load_config(home=tmp_path).bottle == "Jogos"

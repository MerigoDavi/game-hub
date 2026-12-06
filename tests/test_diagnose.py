from gamehub.core import diagnose
from gamehub.core.library import Game


def make_game(**kw):
    base = dict(id="g", name="Cool Game", bottle="Jogos", program_name="Cool Game",
                exe_path="C:\\Games\\CoolGame\\CoolGame.exe", install_dir="x", kind="portable")
    base.update(kw)
    return Game(**base)


def test_missing_vcruntime():
    h = diagnose.hints(["0024:err:module:import_dll Library VCRUNTIME140.dll (which is needed by L\"C:\\\\g.exe\") not found"])
    assert h[0].title == "Falta a DLL VCRUNTIME140.dll"
    assert "Visual C++" in h[0].fix


def test_could_not_load_d3dx9():
    h = diagnose.hints(["wine: could not load d3dx9_43.dll"])
    assert "DirectX 9" in h[0].fix


def test_dotnet():
    h = diagnose.hints(["err:mscoree:CLRRuntimeInfo_GetRuntimeHost Could not load .NET Framework"])
    assert any(".NET" in x.fix for x in h)


def test_vulkan():
    h = diagnose.hints(["err:vulkan:vkCreateInstance failed VK_ERROR_INCOMPATIBLE_DRIVER"])
    assert "DXVK" in h[0].fix and "Vulkan" in h[0].title


def test_repack_crc():
    h = diagnose.hints(["Unarc.dll returned an error code: -12 ISDone.dll CRC"])
    assert "sys-wine" in h[0].fix


def test_unity_crash():
    h = diagnose.hints(["Crash!!! SymbolInfo:"])
    assert "Unity" in h[0].title


def test_nothing_found():
    assert diagnose.hints(["all fine"]) == []


def test_hints_dedupe_and_cap():
    log = "\n".join([
        "err:module:import_dll Library a.dll not found",
        "err:module:import_dll Library a.dll not found",
        "err:module:import_dll Library b.dll not found",
        "err:module:import_dll Library c.dll not found",
        "err:module:import_dll Library d.dll not found",
        "vkCreateInstance",
    ])
    h = diagnose.hints([log])
    assert [x.title for x in h] == [f"Falta a DLL {c}.dll" for c in "abcd"]


def test_collect_reads_launch_log(cfg):
    logs = cfg.data_dir / "logs"
    logs.mkdir(parents=True)
    (logs / "cool-game.log").write_text("\n".join(f"l{i}" for i in range(500)))
    (label, text), = diagnose.collect(make_game(), cfg, tail_lines=10)
    assert label == "Registro de abertura"
    assert text.splitlines() == [f"l{i}" for i in range(490, 500)]


def test_collect_finds_unity_log(cfg):
    base = cfg.drive_c / "users" / "steamuser" / "AppData" / "LocalLow"
    mine = base / "Studio" / "Cool Game"
    other = base / "Studio" / "Other"
    mine.mkdir(parents=True)
    other.mkdir(parents=True)
    (mine / "Player.log").write_text("Crash!!!")
    (other / "Player.log").write_text("nope")
    got = diagnose.collect(make_game(), cfg)
    assert got == [("Registro do Unity", "Crash!!!")]


def test_collect_empty(cfg):
    assert diagnose.collect(make_game(), cfg) == []

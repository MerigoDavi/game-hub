from gamehub.core.bottles import CLI, Bottles
from gamehub.core.library import Game, Library
from gamehub.core.monitor import is_unity, launch_args


def _game(cfg, monitor=None, unity=True):
    d = cfg.drive_c / "Games/Am I Nima"
    d.mkdir(parents=True, exist_ok=True)
    if unity:
        (d / "UnityPlayer.dll").write_bytes(b"x")
    return Game(id="am-i-nima", name="Am I Nima", bottle="Jogos", program_name="Am I Nima",
                exe_path=str(d / "Am I Nima.exe"), install_dir=str(d), kind="portable",
                monitor=monitor)


def test_is_unity(cfg):
    assert is_unity(_game(cfg))
    other = _game(cfg, unity=False)
    (cfg.drive_c / "Games/Am I Nima/UnityPlayer.dll").unlink()
    assert not is_unity(other)


def test_unity_dll_next_to_exe_in_subfolder(cfg):
    g = _game(cfg, unity=False)
    sub = cfg.drive_c / "Games/Am I Nima/bin"
    sub.mkdir()
    (sub / "UnityPlayer.dll").write_bytes(b"x")
    g.exe_path = str(sub / "Am I Nima.exe")
    assert is_unity(g)


def test_launch_args_for_chosen_monitor(cfg):
    assert launch_args(_game(cfg, monitor=2)) == [
        "-monitor", "2", "-screen-fullscreen", "1", "-window-mode", "borderless"]


def test_no_args_when_automatic_or_not_unity(cfg):
    assert launch_args(_game(cfg, monitor=None)) == []
    g = _game(cfg, monitor=1, unity=False)
    (cfg.drive_c / "Games/Am I Nima/UnityPlayer.dll").unlink()
    assert launch_args(g) == []


def test_run_argv_appends_args_after_separator(cfg):
    argv = Bottles(cfg).run_argv("Am I Nima", ["-monitor", "1"])
    assert argv == CLI + ["run", "-b", "Jogos", "-p", "Am I Nima", "--", "-monitor", "1"]
    assert Bottles(cfg).run_argv("Am I Nima") == CLI + ["run", "-b", "Jogos", "-p", "Am I Nima"]


def test_monitor_field_roundtrip(cfg):
    lib = Library(cfg.library_file)
    lib.add(_game(cfg, monitor=1))
    lib.save()
    again = Library(cfg.library_file)
    again.load()
    assert again.get("am-i-nima").monitor == 1


from gamehub.core.monitor import monitor_choices, primary_connector

MONITORS_XML = """<monitors version="2">
  <configuration>
    <logicalmonitor><x>0</x><y>0</y><scale>1</scale><primary>yes</primary>
      <monitor><monitorspec><connector>HDMI-1</connector></monitorspec></monitor></logicalmonitor>
    <logicalmonitor><x>199</x><y>1080</y><scale>1.25</scale>
      <monitor><monitorspec><connector>eDP-1</connector></monitorspec></monitor></logicalmonitor>
  </configuration>
</monitors>"""


def test_primary_connector_matches_current_monitors():
    laptop_only = ("<configuration><logicalmonitor><primary>yes</primary><monitor><monitorspec>"
                   "<connector>eDP-1</connector></monitorspec></monitor></logicalmonitor>"
                   "</configuration>")
    xml = MONITORS_XML.replace("<configuration>", laptop_only + "<configuration>", 1)
    assert primary_connector(xml, ["HDMI-1", "eDP-1"]) == "HDMI-1"
    assert primary_connector(xml, ["eDP-1"]) == "eDP-1"
    assert primary_connector("garbage", ["eDP-1"]) is None


def test_choices_put_primary_first_and_label_laptop():
    assert monitor_choices(["eDP-1", "HDMI-1"], "HDMI-1") == [
        (1, "Monitor externo (HDMI-1)"), (2, "Tela do notebook (eDP-1)")]


def test_choices_without_primary_keep_order():
    assert monitor_choices(["eDP-1", "DP-2"], None) == [
        (1, "Tela do notebook (eDP-1)"), (2, "Monitor externo (DP-2)")]

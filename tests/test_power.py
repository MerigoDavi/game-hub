from gi.repository import GLib

from gamehub.core.power import PowerHold


class FakeBus:
    def __init__(self, fail_first=False):
        self.calls = []
        self.fail_first = fail_first

    def call_sync(self, name, path, iface, method, params, *a):
        self.calls.append((name, path, method, params.unpack()))
        if self.fail_first and name.startswith("org.freedesktop"):
            raise GLib.Error("no service")
        return GLib.Variant("(u)", (7,)) if method == "HoldProfile" else None


def test_power_hold_releases_cookie():
    bus = FakeBus()
    with PowerHold(bus_get=lambda: bus):
        pass
    assert bus.calls[0][2:] == ("HoldProfile", ("performance", "Jogo aberto", "io.github.gamehub"))
    assert bus.calls[1][2:] == ("ReleaseProfile", (7,))


def test_power_hold_falls_back_to_hadess():
    bus = FakeBus(fail_first=True)
    with PowerHold(bus_get=lambda: bus):
        pass
    assert bus.calls[-2][0] == "net.hadess.PowerProfiles"
    assert bus.calls[-1][:3] == ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "ReleaseProfile")


def test_power_hold_without_service_is_noop():
    class Dead:
        def call_sync(self, *a):
            raise GLib.Error("nope")

    with PowerHold(bus_get=lambda: Dead()):
        pass

    def boom():
        raise GLib.Error("no bus")

    with PowerHold(bus_get=boom):
        pass

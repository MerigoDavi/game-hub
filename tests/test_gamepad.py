import pytest

pytest.importorskip("gi")
from gamehub.ui import gamepad as g  # noqa: E402


class Ev:
    def __init__(self, **k):
        self.k = k

    def get_button(self):
        return True, self.k["b"]

    def get_absolute(self):
        return True, self.k["a"], self.k["v"]

    def get_hat(self):
        return True, self.k["a"], self.k["v"]


class Dev:
    def __init__(self):
        self.h, self.gone = {}, []

    def connect(self, name, fn):
        self.h[name] = fn
        return name

    def disconnect(self, hid):
        self.gone.append(hid)
        self.h.pop(hid, None)

    def get_name(self):
        return "Fake"

    def fire(self, name, ev):
        self.h[name](self, ev)


class Mon:
    def __init__(self, devs):
        self.devs, self.h, self.gone = devs, {}, []

    def connect(self, name, fn):
        self.h[name] = fn
        return name

    def disconnect(self, hid):
        self.gone.append(hid)

    def iterate(self):
        items = list(self.devs)

        class It:
            def next(_s):
                return (True, items.pop()) if items else (False, None)
        return It()


def make(devs, allow=None):
    acts, evs = [], []
    w = g.GamepadWatcher(acts.append, lambda n, s: evs.append((n, s)),
                         allow or (lambda: True), monitor=Mon(devs))
    return w, acts, evs


def test_button_maps_to_action_and_event():
    d = Dev()
    w, acts, evs = make([d])
    d.fire("button-press-event", Ev(b=0x130))
    d.fire("button-release-event", Ev(b=0x130))
    assert acts == ["activate"] and evs == [("south", "down"), ("south", "up")]


def test_gate_blocks_actions_not_events():
    d = Dev()
    w, acts, evs = make([d], allow=lambda: False)
    d.fire("button-press-event", Ev(b=0x131))
    assert acts == [] and evs == [("east", "down")]


def test_removed_pad_releases_held_buttons_and_only_its_axes():
    a, b = Dev(), Dev()
    w, acts, evs = make([a, b])
    a.fire("button-press-event", Ev(b=0x131))
    b.fire("absolute-axis-event", Ev(a=0, v=0.9))
    evs.clear()
    w._remove(a)
    assert ("east", "up") in evs
    assert w._held == "right"  # b's stick untouched
    w._remove(b)
    assert w._held is None


def test_blocked_repeat_clears_held(monkeypatch):
    d = Dev()
    allow = [True]
    w, acts, _ = make([d], allow=lambda: allow[0])
    monkeypatch.setattr(g.GLib, "timeout_add", lambda ms, fn: 1)
    monkeypatch.setattr(g.GLib, "source_remove", lambda i: None)
    d.fire("absolute-axis-event", Ev(a=1, v=0.9))
    assert w._held == "down" and acts == ["down"]
    allow[0] = False
    assert w._repeat() is False
    assert w._held is None
    allow[0] = True
    d.fire("absolute-axis-event", Ev(a=1, v=0.9))  # still pushed: counts as a fresh crossing
    assert acts == ["down", "down"]


def test_close_disconnects_everything():
    d = Dev()
    m = Mon([d])
    w = g.GamepadWatcher(lambda a: None, monitor=m)
    w.close()
    assert len(d.gone) == 4 and len(m.gone) == 2
    assert w.device_names() == []

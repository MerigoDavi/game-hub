"""Game pad input through libmanette (optional). Importing this never fails."""
from __future__ import annotations

from typing import Callable

from gi.repository import GLib

from gamehub.core import padmap

try:
    import gi
    gi.require_version("Manette", "0.2")
    from gi.repository import Manette
except (ValueError, ImportError):
    Manette = None

# Manette 0.2 reports mapped buttons as Linux evdev codes (input-event-codes.h).
BUTTON_NAMES = {
    0x130: "south", 0x131: "east", 0x133: "north", 0x134: "west",
    0x136: "leftshoulder", 0x137: "rightshoulder",
    0x138: "lefttrigger", 0x139: "righttrigger",
    0x13A: "select", 0x13B: "start", 0x13C: "mode",
    0x13D: "leftstick", 0x13E: "rightstick",
    0x220: "dpad-up", 0x221: "dpad-down", 0x222: "dpad-left", 0x223: "dpad-right",
}
AXIS_NAMES = {0: "leftx", 1: "lefty", 2: "lefttrigger", 3: "rightx", 4: "righty",
              5: "righttrigger"}
HAT_X, HAT_Y = 16, 17  # ABS_HAT0X / ABS_HAT0Y
REPEAT_MS = 250


class GamepadWatcher:
    """on_action(action) gets "up/down/left/right/activate/back/menu" while `can_forward()`.
    on_event(name, "down"|"up") gets every button (and stick direction) for the test dialog.
    on_devices(names) fires when pads come or go."""

    def __init__(self, on_action: Callable[[str], None],
                 on_event: Callable[[str, str], None] | None = None,
                 can_forward: Callable[[], bool] | None = None,
                 monitor=None):
        self.on_action = on_action
        self.on_event = on_event
        self.on_devices: Callable[[list[str]], None] | None = None
        self.can_forward = can_forward or (lambda: True)
        self._devices: list = []
        self._axes = {"leftx": 0.0, "lefty": 0.0}
        self._held: str | None = None  # stick direction currently held
        self._timer = 0
        self._monitor = monitor
        if monitor is None and Manette is not None:
            self._monitor = Manette.Monitor.new()
        if self._monitor is not None:
            self._monitor.connect("device-connected", lambda _m, d: self._add(d))
            self._monitor.connect("device-disconnected", lambda _m, d: self._remove(d))
            it = self._monitor.iterate()
            while True:
                ok, dev = it.next()
                if not ok:
                    break
                self._add(dev, announce=False)

    @staticmethod
    def available() -> bool:
        return Manette is not None

    def device_names(self) -> list[str]:
        return [d.get_name() for d in self._devices]

    # ---- devices ----------------------------------------------------------
    def _add(self, dev, announce: bool = True) -> None:
        if dev in self._devices:
            return
        self._devices.append(dev)
        dev.connect("button-press-event", lambda _d, ev: self._button(ev, "down"))
        dev.connect("button-release-event", lambda _d, ev: self._button(ev, "up"))
        dev.connect("absolute-axis-event", lambda _d, ev: self._absolute(ev))
        dev.connect("hat-axis-event", lambda _d, ev: self._hat(ev))
        if announce:
            self._devices_changed()

    def _remove(self, dev) -> None:
        if dev in self._devices:
            self._devices.remove(dev)
            self._stop_stick()
            self._devices_changed()

    def _devices_changed(self) -> None:
        if self.on_devices:
            self.on_devices(self.device_names())

    # ---- events -----------------------------------------------------------
    def _event(self, name: str, state: str) -> None:
        if self.on_event:
            self.on_event(name, state)

    def _forward(self, action: str | None) -> None:
        if action and self.can_forward():
            self.on_action(action)

    def _button(self, ev, state: str) -> None:
        ok, code = ev.get_button()
        name = BUTTON_NAMES.get(code) if ok else None
        if name is None:
            return
        self._event(name, state)
        if state == "down":
            self._forward(padmap.action_for(name))

    def _hat(self, ev) -> None:
        ok, axis, value = ev.get_hat()
        if not ok or axis not in (HAT_X, HAT_Y):
            return
        names = ("dpad-left", "dpad-right") if axis == HAT_X else ("dpad-up", "dpad-down")
        for name in names:  # release both first so a flip left->right lights only one
            self._event(name, "up")
        if value:
            name = names[1] if value > 0 else names[0]
            self._event(name, "down")
            self._forward(padmap.action_for(name))

    def _absolute(self, ev) -> None:
        ok, axis, value = ev.get_absolute()
        name = AXIS_NAMES.get(axis) if ok else None
        if name in self._axes:
            self._axes[name] = value
            self._stick_changed()

    # ---- left stick: one action on crossing the dead zone, then slow repeat ----
    def _stick_dir(self) -> str | None:
        x, y = self._axes["leftx"], self._axes["lefty"]
        axis, value = ("leftx", x) if abs(x) >= abs(y) else ("lefty", y)
        return padmap.axis_to_dir(axis, value)

    def _stick_changed(self) -> None:
        new = self._stick_dir()
        if new == self._held:
            return
        if self._held:
            self._event(f"stick-{self._held}", "up")
        self._held = new
        self._stop_timer()
        if new:
            self._event(f"stick-{new}", "down")
            self._forward(new)
            self._timer = GLib.timeout_add(REPEAT_MS * 2, self._repeat)

    def _repeat(self) -> bool:
        if not self._held:
            self._timer = 0
            return False
        self._forward(self._held)
        self._timer = GLib.timeout_add(REPEAT_MS, self._repeat)
        return False

    def _stop_timer(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _stop_stick(self) -> None:
        self._axes = {"leftx": 0.0, "lefty": 0.0}
        self._stick_changed()

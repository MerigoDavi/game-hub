"""Game pad button/axis names -> hub actions. Pure: no GTK, no libmanette."""
from __future__ import annotations

DEAD_ZONE = 0.5

_BUTTONS = {
    "dpad-up": "up", "dpad-down": "down", "dpad-left": "left", "dpad-right": "right",
    "south": "activate", "east": "back", "start": "menu",
}
_AXES = {"leftx": ("left", "right"), "lefty": ("up", "down")}


def action_for(button: str) -> str | None:
    return _BUTTONS.get(button)


def axis_to_dir(axis: str, value: float) -> str | None:
    """Left stick -> direction once it passes the dead zone (|value| >= 0.5)."""
    pair = _AXES.get(axis)
    if pair is None or abs(value) < DEAD_ZONE:
        return None
    return pair[1] if value > 0 else pair[0]

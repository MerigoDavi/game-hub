import pytest

from gamehub.core import padmap


@pytest.mark.parametrize("button,action", [
    ("dpad-up", "up"), ("dpad-down", "down"), ("dpad-left", "left"), ("dpad-right", "right"),
    ("south", "activate"), ("east", "back"), ("start", "menu"),
])
def test_action_for_known(button, action):
    assert padmap.action_for(button) == action


@pytest.mark.parametrize("button", ["north", "west", "select", "mode", "", "nope"])
def test_action_for_unmapped(button):
    assert padmap.action_for(button) is None


@pytest.mark.parametrize("axis,value,expected", [
    ("leftx", 0.5, "right"), ("leftx", -0.5, "left"),
    ("leftx", 0.49, None), ("leftx", -0.49, None), ("leftx", 0.0, None),
    ("lefty", 0.5, "down"), ("lefty", -0.5, "up"),
    ("lefty", 0.49, None), ("lefty", -0.49, None),
    ("leftx", 1.0, "right"), ("lefty", -1.0, "up"),
])
def test_axis_to_dir(axis, value, expected):
    assert padmap.axis_to_dir(axis, value) == expected


@pytest.mark.parametrize("axis", ["rightx", "righty", "lefttrigger", "", "x"])
def test_axis_to_dir_other_axes_ignored(axis):
    assert padmap.axis_to_dir(axis, 1.0) is None

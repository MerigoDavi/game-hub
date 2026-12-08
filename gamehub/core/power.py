"""Hold the "performance" power profile while a game is open (best effort)."""
from __future__ import annotations

from typing import Callable

from gi.repository import Gio, GLib
from gamehub.i18n import _

_SERVICES = (
    ("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"),
    ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles"),
)
_APP_ID = "io.github.gamehub"


def _system_bus():
    return Gio.bus_get_sync(Gio.BusType.SYSTEM)


class PowerHold:
    def __init__(self, bus_get: Callable[[], object] = _system_bus, reason: str | None = None):
        self._bus_get = bus_get
        self._reason = reason or _("Jogo aberto")
        self._bus = None
        self._service: tuple[str, str] | None = None
        self._cookie: int | None = None

    def __enter__(self) -> "PowerHold":
        try:
            self._bus = self._bus_get()
        except GLib.Error:
            return self
        args = GLib.Variant("(sss)", ("performance", self._reason, _APP_ID))
        for name, path in _SERVICES:
            try:
                res = self._bus.call_sync(name, path, name, "HoldProfile", args,
                                          GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 2000, None)
                self._cookie = res.unpack()[0]
                self._service = (name, path)
                break
            except GLib.Error:
                continue
        return self

    def __exit__(self, *exc) -> None:
        if self._cookie is None or self._service is None:
            return
        name, path = self._service
        try:
            self._bus.call_sync(name, path, name, "ReleaseProfile",
                                GLib.Variant("(u)", (self._cookie,)),
                                None, Gio.DBusCallFlags.NONE, 2000, None)
        except GLib.Error:
            pass

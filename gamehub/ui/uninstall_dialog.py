from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from gamehub.i18n import _


class UninstallDialog(Adw.AlertDialog):
    """Confirm uninstall; calls on_confirm(delete_saves) only for "Desinstalar"."""

    def __init__(self, game, on_confirm: Callable[[bool], None]):
        super().__init__(heading=_("Desinstalar {name}?").format(name=game.name))
        self._check: Gtk.CheckButton | None = None
        if game.save_dir:
            self._check = Gtk.CheckButton(label=_("Apagar também os saves"), active=False)
            self.set_extra_child(self._check)
        self.add_response("cancel", _("Cancelar"))
        self.add_response("uninstall", _("Desinstalar"))
        self.set_response_appearance("uninstall", Adw.ResponseAppearance.DESTRUCTIVE)
        self.set_default_response("cancel")
        self.set_close_response("cancel")
        self.connect("response", lambda _d, r: on_confirm(self.delete_saves) if r == "uninstall" else None)

    @property
    def delete_saves(self) -> bool:
        return bool(self._check and self._check.get_active())

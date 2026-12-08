from __future__ import annotations

import subprocess
import threading
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from gamehub.core.bottles import Bottles
from gamehub.core.components import COMMON_DEPS
from gamehub.i18n import _


class BottleDialog(Adw.PreferencesDialog):
    """Wine version and common dependencies of the bottle (shared by all games)."""

    def __init__(self, bottles: Bottles, toast: Callable[[str], None],
                 on_busy: Callable[[str | None], bool] = lambda _l: True,
                 sync_dir: Path | None = None,
                 on_sync_dir: Callable[[Path | None], None] | None = None,
                 sgdb_key: str | None = None,
                 on_sgdb_key: Callable[[str | None], bool] | None = None,
                 check_updates: bool = True,
                 on_check_updates: Callable[[bool], bool] | None = None,
                 steam_key: str | None = None,
                 on_steam_key: Callable[[str | None], bool] | None = None):
        super().__init__(title=_("Preferências da garrafa"), content_width=520, content_height=640)
        self._bottles = bottles
        self._toast = toast
        self._on_busy = on_busy  # label while a bottle task runs, None when it ends
        self._sync_dir = sync_dir
        self._on_sync_dir = on_sync_dir
        self._runners: list[str] = []
        self._current = ""
        self._reverting = False
        self._busy_dep: str | None = None
        self._rows: dict[str, tuple[Adw.ActionRow, Gtk.Button, Gtk.Spinner]] = {}

        page = Adw.PreferencesPage()
        self.add(page)

        wine = Adw.PreferencesGroup(title=_("Wine"))
        page.add(wine)
        self._combo = Adw.ComboRow(title=_("Versão do Wine"),
                                   subtitle=_("Vale para todos os jogos da garrafa"))
        self._combo.set_model(Gtk.StringList.new([]))
        self._combo.set_sensitive(False)
        self._combo.connect("notify::selected", self._on_selected)
        wine.add(self._combo)

        deps = Adw.PreferencesGroup(
            title=_("Dependências"),
            description=_("Componentes do Windows que alguns jogos precisam. Instalar não remove nada."))
        page.add(deps)
        installed = set(bottles.installed_dependencies())
        for dep, label in COMMON_DEPS:
            row = Adw.ActionRow(title=_(label))
            spinner = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
            btn = Gtk.Button(label=_("Instalar"), valign=Gtk.Align.CENTER)
            btn.connect("clicked", lambda _b, d=dep: self._install(d))
            row.add_suffix(spinner)
            row.add_suffix(btn)
            deps.add(row)
            self._rows[dep] = (row, btn, spinner)
            self._show_state(dep, dep in installed)

        if on_sync_dir is not None:
            sg = Adw.PreferencesGroup(title=_("Saves"))
            page.add(sg)
            self._sync_row = Adw.ActionRow(title=_("Pasta de backup dos saves"))
            choose = Gtk.Button(label=_("Escolher…"), valign=Gtk.Align.CENTER)
            choose.connect("clicked", lambda *_: self._choose_sync())
            self._clear_btn = Gtk.Button(label=_("Limpar"), valign=Gtk.Align.CENTER)
            self._clear_btn.connect("clicked", lambda *_: self._set_sync(None))
            self._sync_row.add_suffix(choose)
            self._sync_row.add_suffix(self._clear_btn)
            sg.add(self._sync_row)
            self._show_sync()

        if on_sgdb_key is not None:
            cg = Adw.PreferencesGroup(
                title=_("Capas"),
                description=_("Com uma chave, o Game Hub busca capas no SteamGridDB quando a Steam não tem."))
            page.add(cg)
            self._key_row = Adw.PasswordEntryRow(title=_("Chave do SteamGridDB (opcional)"))
            self._key_row.set_text(sgdb_key or "")
            self._key_row.set_show_apply_button(True)
            self._saved_key = sgdb_key or ""

            def apply_key(row) -> None:
                new = row.get_text().strip()
                if on_sgdb_key(new or None):
                    self._saved_key = new
                else:
                    row.set_text(self._saved_key)
            self._key_row.connect("apply", apply_key)
            cg.add(self._key_row)

        if on_steam_key is not None:
            ag = Adw.PreferencesGroup(
                title=_("Conquistas"),
                description=_("Com uma chave da API Steam, as conquistas ganham nome, "
                              "descrição e ícone certinhos."))
            page.add(ag)
            self._steam_row = Adw.PasswordEntryRow(title=_("Chave da API Steam (opcional)"))
            self._steam_row.set_text(steam_key or "")
            self._steam_row.set_show_apply_button(True)
            self._saved_steam = steam_key or ""

            def apply_steam(row) -> None:
                new = row.get_text().strip()
                if on_steam_key(new or None):
                    self._saved_steam = new
                else:
                    row.set_text(self._saved_steam)
            self._steam_row.connect("apply", apply_steam)
            ag.add(self._steam_row)

        if on_check_updates is not None:
            ug = Adw.PreferencesGroup(title=_("Atualizações"))
            page.add(ug)
            sw = Adw.SwitchRow(title=_("Avisar quando houver versão nova"),
                               subtitle=_("Olha o GitHub no máximo uma vez por dia"))
            sw.set_active(check_updates)
            state = {"on": check_updates, "reverting": False}

            def toggled(row, _p) -> None:
                if state["reverting"]:
                    return
                new = row.get_active()
                if on_check_updates(new):
                    state["on"] = new
                else:
                    state["reverting"] = True
                    row.set_active(state["on"])
                    state["reverting"] = False
            sw.connect("notify::active", toggled)
            ug.add(sw)

        more = Adw.PreferencesGroup()
        page.add(more)
        open_row = Adw.ActionRow(title=_("Abrir no Bottles"), subtitle=_("Para mais opções da garrafa"),
                                 activatable=True)
        open_row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        open_row.connect("activated", lambda *_: self._open_bottles())
        more.add(open_row)

        threading.Thread(target=self._load_runners, daemon=True).start()

    # ---- save backup folder -------------------------------------------
    def _show_sync(self) -> None:
        self._sync_row.set_subtitle(str(self._sync_dir) if self._sync_dir
                                    else _("Nenhuma. Os saves são copiados para lá ao fechar o jogo"))
        self._clear_btn.set_visible(self._sync_dir is not None)

    def _set_sync(self, path: Path | None) -> None:
        self._sync_dir = path
        self._on_sync_dir(path)
        self._show_sync()

    def _choose_sync(self) -> None:
        dlg = Gtk.FileDialog(title=_("Pasta de backup dos saves"))

        def done(d, res) -> None:
            try:
                gfile = d.select_folder_finish(res)
            except GLib.Error:
                return
            if gfile and gfile.get_path():
                self._set_sync(Path(gfile.get_path()))
        dlg.select_folder(self.get_root(), None, done)

    # ---- Wine version --------------------------------------------------
    def _load_runners(self) -> None:
        try:
            runners = self._bottles.list_runners()
        except Exception:
            runners = []
        GLib.idle_add(self._runners_loaded, runners, self._bottles.current_runner())

    def _runners_loaded(self, runners: list[str], current: str) -> bool:
        if not runners:
            self._combo.set_subtitle(_("Não foi possível listar as versões"))
            return False
        if current and current not in runners:
            runners = [current, *runners]
        self._runners, self._current = runners, current
        self._reverting = True
        self._combo.set_model(Gtk.StringList.new(runners))
        if current in runners:
            self._combo.set_selected(runners.index(current))
        self._reverting = False
        self._combo.set_sensitive(True)
        return False

    def _on_selected(self, *_args):
        if self._reverting or not self._runners:
            return
        name = self._runners[self._combo.get_selected()]
        if name == self._current:
            return
        alert = Adw.AlertDialog(
            heading=_("Trocar a versão do Wine?"),
            body=_("Todos os jogos da garrafa passam a usar {name}. "
                   "Se algum não abrir, é só voltar para a versão anterior.").format(name=name))
        alert.add_response("cancel", _("Cancelar"))
        alert.add_response("switch", _("Trocar"))
        alert.set_response_appearance("switch", Adw.ResponseAppearance.SUGGESTED)
        alert.set_default_response("cancel")
        alert.set_close_response("cancel")
        alert.connect("response", lambda _a, r, n=name: self._switch(n) if r == "switch"
                      else self._revert())
        alert.present(self)

    def _revert(self) -> None:
        self._reverting = True
        if self._current in self._runners:
            self._combo.set_selected(self._runners.index(self._current))
        self._reverting = False

    def _switch(self, name: str) -> None:
        if not self._on_busy(_("Trocando a versão do Wine… aguarde")):
            self._revert()
            return
        self._combo.set_sensitive(False)

        def work() -> None:
            try:
                self._bottles.set_runner(name)
                err = None
            except Exception as exc:
                err = str(exc)
            GLib.idle_add(self._switched, name, err)

        threading.Thread(target=work, daemon=True).start()

    def _switched(self, name: str, err: str | None) -> bool:
        self._combo.set_sensitive(True)
        self._on_busy(None)
        if err is None:
            self._current = name
            self._toast(_("Versão do Wine trocada para {name}").format(name=name))
        else:
            self._revert()
            self._toast(_("Não deu para trocar a versão do Wine: {err}").format(err=err))
        return False

    # ---- dependencies --------------------------------------------------
    def _show_state(self, dep: str, installed: bool, busy: bool = False) -> None:
        row, btn, spinner = self._rows[dep]
        spinner.set_visible(busy)
        spinner.set_spinning(busy)
        btn.set_visible(not busy and not installed)
        row.set_subtitle(_("Instalando… pode levar alguns minutos") if busy
                         else _("Instalada") if installed else "")
        btn.set_sensitive(self._busy_dep is None)

    def _install(self, dep: str) -> None:
        if self._busy_dep:
            return
        if not self._on_busy(_("Instalando dependência… aguarde")):
            return
        try:
            done = set(self._bottles.installed_dependencies())
        except Exception:
            self._on_busy(None)
            self._toast(_("Não deu para ler a garrafa"))
            return
        self._busy_dep = dep
        for other in self._rows:
            self._show_state(other, other in done, busy=other == dep)

        def work() -> None:
            try:
                self._bottles.install_dependency(dep)
                err = None
            except Exception as exc:
                err = str(exc)
            GLib.idle_add(self._installed, dep, err)

        threading.Thread(target=work, daemon=True).start()

    def _installed(self, dep: str, err: str | None) -> bool:
        self._busy_dep = None
        self._on_busy(None)
        try:
            done = set(self._bottles.installed_dependencies())
        except Exception:
            done = set()
        for other in self._rows:
            self._show_state(other, other in done)
        label = self._rows[dep][0].get_title()
        self._toast(_("{label} instalado").format(label=label) if err is None
                    else _("Não deu para instalar {label}: {err}").format(label=label, err=err))
        return False

    def _open_bottles(self) -> None:
        try:
            subprocess.Popen(["flatpak", "run", "com.usebottles.bottles"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self._toast(_("Não consegui abrir o Bottles"))

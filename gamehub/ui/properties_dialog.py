from __future__ import annotations

import dataclasses
import subprocess
import threading
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from gamehub.core import mangohud
from gamehub.core.gamesettings import parse_env
from gamehub.core.library import GameSettings
from gamehub.i18n import _

BOTTLES = "com.usebottles.bottles"


def _flatpak(*args: str) -> str:
    done = subprocess.run(["flatpak", *args], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or "flatpak falhou")
    return done.stdout


def probe_mangohud() -> tuple[str | None, bool]:
    """(extension branch for the Bottles runtime, whether MangoHud is installed). Blocking."""
    try:
        ref = mangohud.runtime_ref(_flatpak("info", BOTTLES))
        if ref is None:
            return None, False
        branch = mangohud.vulkan_layer_branch(_flatpak("info", "-m", ref))
        if branch is None:
            return None, False
        listing = _flatpak("list", "--columns=application,branch")
        return branch, mangohud.installed(listing, branch)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None, False


class PropertiesDialog(Adw.PreferencesDialog):
    """Per-game options. Changes are applied when the dialog closes."""

    def __init__(self, game, on_save: Callable[[GameSettings], None],
                 on_invalid_env: Callable[[], None] | None = None):
        super().__init__(title=_("Propriedades"), content_width=520, content_height=640)
        self._original: GameSettings = game.settings
        self._on_save = on_save
        self._on_invalid_env = on_invalid_env
        s = self._original
        self._branch: str | None = None

        page = Adw.PreferencesPage()
        self.add(page)

        perf = Adw.PreferencesGroup(title=_("Desempenho"))
        page.add(perf)
        self._gamemode = self._switch(perf, _("Modo jogo"), _("Prioriza o jogo no sistema"), s.gamemode)
        self._gpu = self._switch(perf, _("Placa de vídeo dedicada"),
                                 _("Usa a GPU mais potente, se houver"), s.discrete_gpu)
        self._dxvk = self._switch(perf, "DXVK", _("Melhora jogos que usam DirectX 9 a 11"), s.dxvk)
        self._vkd3d = self._switch(perf, "VKD3D", _("Melhora jogos que usam DirectX 12"), s.vkd3d)
        self._fsr = self._switch(perf, "FSR", _("Aumenta a nitidez em resoluções menores"), s.fsr)

        screen = Adw.PreferencesGroup(title=_("Tela"))
        page.add(screen)
        self._mango = self._switch(screen, _("Mostrar FPS (MangoHud)"),
                                   _("Exibe desempenho em tempo real sobre o jogo"), s.mangohud)
        self._install_btn = Gtk.Button(label=_("Instalar"), valign=Gtk.Align.CENTER,
                                       css_classes=["suggested-action"])
        self._install_btn.connect("clicked", lambda *_: self._install_mangohud())
        # own row: a suffix of the (insensitive) switch row would be insensitive too
        self._install_row = Adw.ActionRow(title=_("MangoHud não está instalado"),
                                          subtitle=_("Baixa uma vez e vale para todos os jogos"),
                                          visible=False)
        self._install_row.add_suffix(self._install_btn)
        screen.add(self._install_row)
        self._mango.set_sensitive(False)
        self._mango.set_subtitle(_("Verificando…"))

        net = Adw.PreferencesGroup(title=_("Internet"))
        page.add(net)
        self._offline = self._switch(net, _("Jogar offline"),
                                     _("Bloqueia o acesso do jogo à internet"), s.offline)

        adv = Adw.PreferencesGroup(title=_("Avançado"))
        page.add(adv)
        self._args = Adw.EntryRow(title=_("Argumentos"), text=s.args)
        adv.add(self._args)

        env_group = Adw.PreferencesGroup(
            title=_("Variáveis de ambiente"),
            description=_("Uma por linha, no formato NOME=valor"))
        page.add(env_group)
        self._env = Gtk.TextView(wrap_mode=Gtk.WrapMode.NONE, monospace=True, top_margin=10,
                                 bottom_margin=10, left_margin=12, right_margin=12,
                                 accepts_tab=False)
        self._env.get_buffer().set_text("\n".join(f"{k}={v}" for k, v in s.env.items()))
        scroll = Gtk.ScrolledWindow(min_content_height=96, max_content_height=160,
                                    propagate_natural_height=True, child=self._env,
                                    hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        frame = Gtk.Frame(child=scroll)
        frame.add_css_class("card")
        env_group.add(frame)
        self._error = Gtk.Label(xalign=0, wrap=True, visible=False, margin_top=6,
                                css_classes=["error", "caption"])
        env_group.add(self._error)
        self._env.get_buffer().connect("changed", lambda *_: self._validate_env())

        self.connect("closed", lambda *_: self._save())
        threading.Thread(target=self._probe_worker, daemon=True).start()

    @staticmethod
    def _switch(group, title: str, subtitle: str, active: bool) -> Adw.SwitchRow:
        row = Adw.SwitchRow(title=title, subtitle=subtitle, active=active)
        group.add(row)
        return row

    # ---- MangoHud ------------------------------------------------------
    def _probe_worker(self) -> None:
        result = probe_mangohud()
        GLib.idle_add(self._probe_done, *result)

    def _probe_done(self, branch: str | None, present: bool) -> bool:
        self._branch = branch
        self._apply_mangohud_state(present)
        return False

    def _apply_mangohud_state(self, present: bool) -> None:
        if self._branch is None:
            self._mango.set_subtitle(_("Não foi possível verificar o MangoHud"))
            self._mango.set_sensitive(self._mango.get_active())  # can still be turned off
        elif present:
            self._mango.set_subtitle(_("Exibe desempenho em tempo real sobre o jogo"))
            self._mango.set_sensitive(True)
            self._install_row.set_visible(False)
        else:
            self._mango.set_subtitle(_("Exibe desempenho em tempo real sobre o jogo"))
            self._mango.set_sensitive(False)
            self._install_row.set_visible(True)
            self._install_btn.set_sensitive(True)
            self._install_btn.set_label(_("Instalar"))

    def _install_mangohud(self) -> None:
        if self._branch is None:
            return
        self._install_btn.set_sensitive(False)
        self._install_btn.set_label(_("Instalando…"))
        ref = mangohud.extension_ref(self._branch)

        def work() -> None:
            try:
                _flatpak("install", "--user", "-y", "flathub", ref)
                ok = True
            except (OSError, RuntimeError, subprocess.SubprocessError):
                ok = False
            GLib.idle_add(self._install_done, ok)
        threading.Thread(target=work, daemon=True).start()

    def _install_done(self, ok: bool) -> bool:
        if ok:
            self._apply_mangohud_state(True)
            self._mango.set_active(True)
        else:
            self._apply_mangohud_state(False)
            self._mango.set_subtitle(_("Não deu para instalar. Verifique a internet e tente de novo"))
        return False

    # ---- env + save -----------------------------------------------------
    def _env_text(self) -> str:
        buf = self._env.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)

    def _validate_env(self) -> dict[str, str] | None:
        try:
            env = parse_env(self._env_text())
        except ValueError as exc:
            self._error.set_label(str(exc))
            self._error.set_visible(True)
            return None
        self._error.set_visible(False)
        return env

    def collect(self) -> GameSettings:
        """Current form values; an invalid env block keeps the stored environment."""
        env = self._validate_env()
        return dataclasses.replace(
            self._original,
            gamemode=self._gamemode.get_active(), discrete_gpu=self._gpu.get_active(),
            dxvk=self._dxvk.get_active(), vkd3d=self._vkd3d.get_active(),
            fsr=self._fsr.get_active(), mangohud=self._mango.get_active(),
            offline=self._offline.get_active(), args=self._args.get_text().strip(),
            env=env if env is not None else dict(self._original.env))

    def _save(self) -> None:
        new = self.collect()
        if self._error.get_visible() and self._on_invalid_env:
            self._on_invalid_env()
        if new != self._original:
            self._on_save(new)

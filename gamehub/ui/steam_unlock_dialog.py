"""Unlock or re-lock achievements on the user's Steam account: pick a game, flip switches,
save. All text is plain (no markup): names come from Steam and from game manifests."""
from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from gamehub.core import steamschema, steamunlock
from gamehub.core.steamunlock import SteamGame, UnlockError
from gamehub.i18n import _, ngettext


def _plain_row(cls, **kw):
    row = cls(**kw)
    row.set_use_markup(False)
    return row


class SteamUnlockDialog(Adw.Dialog):
    def __init__(self, cfg, toast, earned=None):
        super().__init__(title=_("Desbloquear conquistas"), content_width=560,
                         content_height=680)
        self._cfg = cfg
        self._toast = toast
        self._earned = earned or (lambda appid: {})  # appid -> {api name: when} from Game Hub
        self._closed = False
        self.connect("closed", lambda *_: setattr(self, "_closed", True))
        self._nav = Adw.NavigationView()
        self.set_child(self._nav)
        self._nav.add(self._games_page())

    # --- page 1: which game ------------------------------------------------------------
    def _games_page(self) -> Adw.NavigationPage:
        page = Adw.PreferencesPage()
        intro = Adw.PreferencesGroup(
            description=_("Marca conquistas na sua conta Steam, como se o jogo as tivesse "
                          "desbloqueado. A Steam precisa estar aberta e o jogo fechado."))
        page.add(intro)
        group = Adw.PreferencesGroup(title=_("Jogos instalados pela Steam"))
        games = steamunlock.installed_games()
        if not games:
            group.add(_plain_row(Adw.ActionRow, title=_("Nenhum jogo da Steam encontrado")))
        for g in games:
            row = _plain_row(Adw.ActionRow, title=g.name, subtitle=f"appid {g.appid}",
                             activatable=True)
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _r, g=g: self._open_game(g))
            group.add(row)
        page.add(group)
        other = Adw.PreferencesGroup(
            title=_("Outro jogo da sua conta"),
            description=_("O número do jogo aparece no endereço da loja: "
                          "store.steampowered.com/app/NÚMERO"))
        entry = Adw.EntryRow(title=_("Appid"), show_apply_button=True,
                             input_purpose=Gtk.InputPurpose.DIGITS)

        def go(e):
            text = e.get_text().strip()
            if text.isdigit() and int(text) > 0:
                self._open_game(SteamGame(int(text), f"appid {text}"))
            else:
                self._toast(_("Digite só o número do jogo."))
        entry.connect("apply", go)
        entry.connect("entry-activated", go)
        other.add(entry)
        page.add(other)
        tv = Adw.ToolbarView(content=page)
        tv.add_top_bar(Adw.HeaderBar())
        return Adw.NavigationPage(title=_("Desbloquear conquistas"), child=tv)

    # --- page 2: the achievements -----------------------------------------------------
    def _open_game(self, game: SteamGame) -> None:
        AchievementsPage(self, game).push()

    @property
    def nav(self):
        return self._nav


class AchievementsPage:
    def __init__(self, dialog: SteamUnlockDialog, game: SteamGame):
        self.d = dialog
        self.game = game
        self.state: dict[str, bool] = {}
        self.switches: dict[str, Adw.SwitchRow] = {}
        self.stack = Gtk.Stack()
        spinner = Adw.Spinner(width_request=32, height_request=32,
                              halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.stack.add_named(spinner, "loading")
        self.status = Adw.StatusPage(icon_name="dialog-warning-symbolic")
        self.stack.add_named(self.status, "error")
        self.save = Gtk.Button(label=_("Salvar na Steam"), sensitive=False)
        self.save.add_css_class("suggested-action")
        self.save.connect("clicked", lambda *_: self._confirm())
        self.tv = Adw.ToolbarView(content=self.stack)
        header = Adw.HeaderBar()
        header.pack_end(self.save)
        self.tv.add_top_bar(header)
        self.page = Adw.NavigationPage(title=game.name, child=self.tv)

    def push(self) -> None:
        self.d.nav.push(self.page)
        self._load()

    def _load(self) -> None:
        self.stack.set_visible_child_name("loading")
        self.save.set_sensitive(False)
        cfg, appid = self.d._cfg, self.game.appid

        def work():
            try:
                state = steamunlock.read_state(appid)
            except UnlockError as e:
                GLib.idle_add(self._error, str(e))
                return
            try:
                earned = self.d._earned(appid)
            except Exception:
                earned = {}
            infos = [] if all(a.name for a in state) else \
                steamschema.cached(appid, cfg.achievements_dir)
            GLib.idle_add(self._show, state, {i.api_name: i for i in infos},
                          steamunlock.recommended(state, earned))
        threading.Thread(target=work, daemon=True).start()

    def _error(self, msg: str) -> bool:
        if not self.d._closed:
            self.status.set_title(_("Não deu para ler as conquistas"))
            self.status.set_description(msg)
            self.stack.set_visible_child_name("error")
        return False

    def _show(self, state, infos, rec) -> bool:
        if self.d._closed:
            return False
        self.state = {a.api_name: a.achieved for a in state}
        page = Adw.PreferencesPage()
        done = sum(self.state.values())
        summary = Adw.PreferencesGroup(
            description=_("{done} de {total} desbloqueadas na sua conta.").format(
                done=done, total=len(state)))
        page.add(summary)
        picks = Adw.PreferencesGroup(
            title=_("Recomendadas"),
            description=_("Você já tem estas no Game Hub. Já vêm marcadas: é só salvar."))
        todo = Adw.PreferencesGroup(title=_("Bloqueadas"))
        have = Adw.PreferencesGroup(title=_("Desbloqueadas"))
        self.switches.clear()
        def title(a):
            info = infos.get(a.api_name)
            return a.name or (info.name if info else "") or a.api_name

        def desc(a):
            info = infos.get(a.api_name)
            return a.description or (info.description if info else "") or a.api_name
        for a in sorted(state, key=lambda a: title(a).casefold()):
            sub = desc(a)
            if a.api_name in rec:
                when = rec[a.api_name]
                note = (_("No Game Hub desde {date}").format(date=when.strftime("%d/%m/%Y"))
                        if when else _("Desbloqueada no Game Hub"))
                sub = f"{note} · {sub}"
            row = _plain_row(Adw.SwitchRow, title=title(a), subtitle=sub)
            row.set_active(a.achieved or a.api_name in rec)
            row.connect("notify::active", lambda *_: self._changed())
            self.switches[a.api_name] = row
            (have if a.achieved else picks if a.api_name in rec else todo).add(row)
        if rec:
            page.add(picks)
        if len(rec) < sum(not v for v in self.state.values()):
            page.add(todo)
        if done:
            page.add(have)
        self.stack.add_named(page, "list")
        old = self.stack.get_child_by_name("list")
        if old is not None and old is not page:
            self.stack.remove(old)
        self.stack.set_visible_child(page)
        self._changed()
        return False

    def _diff(self) -> tuple[list[str], list[str]]:
        unlock = [n for n, r in self.switches.items() if r.get_active() and not self.state[n]]
        lock = [n for n, r in self.switches.items() if not r.get_active() and self.state[n]]
        return unlock, lock

    def _changed(self) -> None:
        unlock, lock = self._diff()
        self.save.set_sensitive(bool(unlock or lock))

    def _confirm(self) -> None:
        unlock, lock = self._diff()
        parts = []
        if unlock:
            parts.append(ngettext("Desbloquear {n} conquista", "Desbloquear {n} conquistas",
                                  len(unlock)).format(n=len(unlock)))
        if lock:
            parts.append(ngettext("Bloquear de novo {n} conquista",
                                  "Bloquear de novo {n} conquistas", len(lock)).format(n=len(lock)))
        names = [self.switches[n].get_title() for n in unlock + lock]
        alert = Adw.AlertDialog(heading=_("Salvar na sua conta Steam?"),
                                body="\n".join(parts) + "\n\n" + "\n".join(names))
        alert.set_body_use_markup(False)
        alert.add_response("cancel", _("Cancelar"))
        alert.add_response("save", _("Salvar"))
        alert.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        alert.set_default_response("cancel")
        alert.connect("response", lambda _a, r: r == "save" and self._apply(unlock, lock))
        alert.present(self.d)

    def _apply(self, unlock: list[str], lock: list[str]) -> None:
        self.save.set_sensitive(False)
        self.stack.set_visible_child_name("loading")
        appid = self.game.appid

        def work():
            try:
                steamunlock.apply(appid, unlock, lock)
                err = None
            except UnlockError as e:
                err = str(e)
            GLib.idle_add(done, err)

        def done(err):
            if err:
                self.d._toast(err)
            else:
                self.d._toast(_("Salvo na Steam."))
            self._load()
            return False
        threading.Thread(target=work, daemon=True).start()

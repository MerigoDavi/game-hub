from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk

from gamehub.core.diagnose import Hint
from gamehub.i18n import _


class DiagnoseDialog(Adw.Dialog):
    """Why a game may not open: suggested fixes first, then the raw logs."""

    def __init__(self, game_name: str, hints: list[Hint], logs: list[tuple[str, str]]):
        super().__init__(title=_("Diagnóstico"), content_width=560, content_height=620)
        self._logs = logs

        page = Adw.PreferencesPage()
        summary = Adw.PreferencesGroup(title=game_name)
        page.add(summary)
        if hints:
            for hint in hints:
                row = Adw.ActionRow(title=hint.title, subtitle=hint.fix, title_lines=0,
                                    subtitle_lines=0)
                row.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
                summary.add(row)
        else:
            summary.set_description(
                _("Não achei nada conhecido nos registros. Veja o texto abaixo "
                  "ou copie e procure o erro."))

        if logs:
            group = Adw.PreferencesGroup(title=_("Registros"))
            copy = Gtk.Button(label=_("Copiar log"), valign=Gtk.Align.CENTER)
            copy.add_css_class("flat")
            copy.connect("clicked", self._copy)
            group.set_header_suffix(copy)
            for label, text in logs:
                expander = Adw.ExpanderRow(title=label)
                view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                    wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=8,
                                    bottom_margin=8, left_margin=12, right_margin=12)
                view.get_buffer().set_text(text)
                scroll = Gtk.ScrolledWindow(min_content_height=200, max_content_height=300,
                                            propagate_natural_height=True,
                                            child=view)
                holder = Adw.PreferencesRow(activatable=False, child=scroll)
                expander.add_row(holder)
                group.add(expander)
            page.add(group)

        view = Adw.ToolbarView(content=page)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def _copy(self, button: Gtk.Button) -> None:
        text = "\n\n".join(f"== {label} ==\n{body}" for label, body in self._logs)
        Gdk.Display.get_default().get_clipboard().set(text)
        button.set_label(_("Copiado"))

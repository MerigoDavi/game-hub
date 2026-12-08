import os
import sys


def _run() -> int:
    try:
        import gi
        import yaml  # noqa: F401
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw  # noqa: F401
    except (ImportError, ValueError):
        from gamehub.i18n import _
        print(_("Game Hub: faltam o PyGObject, o PyYAML, o GTK 4 ou a libadwaita. "
                "Rode ./install.sh para ver o comando de instalação da sua distro."), file=sys.stderr)
        return 1
    from gamehub.ui.app import main
    return main(os.environ.get("GAMEHUB_HOME"))


if __name__ == "__main__":
    sys.exit(_run())

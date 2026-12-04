"""Installs one Bottles dependency headless. Runs INSIDE the Bottles Flatpak:

    flatpak run --command=python3 com.usebottles.bottles bottles_deps.py <bottle> <dep>

Exit 0 on success; on failure exit 1 and the last stderr line is the reason.
"""
import sys
import warnings

PKGDATA = "/app/share/bottles"
APP_ID = "com.usebottles.bottles"


def fail(msg: str) -> None:
    sys.stderr.write(f"{' '.join(str(msg).split())}\n")
    sys.exit(1)


def main(argv: list[str]) -> None:
    if len(argv) != 2:
        fail("uso: bottles_deps.py <garrafa> <dependência>")
    bottle, dep = argv
    warnings.filterwarnings("ignore")
    sys.path.insert(1, PKGDATA)
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gio
        from bottles.backend.managers.manager import Manager
        manager = Manager(g_settings=Gio.Settings.new(APP_ID), is_cli=True)
        manager.check_app_dirs()
        manager.check_bottles()
        config = manager.local_bottles.get(bottle)
        if config is None:
            fail(f"garrafa '{bottle}' não encontrada")
        manifest = manager.dependency_manager.get_dependency(dep)
        if not isinstance(manifest, dict):
            fail(f"dependência '{dep}' não existe no catálogo")
        res = manager.dependency_manager.install(config, [dep, manifest])
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - surface any backend failure as one line
        fail(f"{type(exc).__name__}: {exc}")
    if not res.ok:
        fail(getattr(res, "message", "") or "a instalação falhou")


if __name__ == "__main__":
    main(sys.argv[1:])

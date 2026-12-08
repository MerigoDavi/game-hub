import re
from pathlib import Path

from gamehub import __version__

ROOT = Path(__file__).parents[1]


def _grep(rel, pattern):
    m = re.search(pattern, (ROOT / rel).read_text(encoding="utf-8"), re.M)
    assert m, rel
    return m.group(1)


def test_versions_agree():
    assert _grep("pyproject.toml", r'^version = "(.*)"') == __version__
    assert _grep("packaging/rpm/game-hub.spec", r"^Version:\s*(\S+)") == __version__
    assert _grep("packaging/arch/PKGBUILD", r"^pkgver=(\S+)") == __version__
    assert _grep("packaging/aur/PKGBUILD", r"^pkgver=(\S+)") == __version__
    assert _grep("debian/changelog", r"^game-hub \(([0-9.]+)-\d+\)") == __version__

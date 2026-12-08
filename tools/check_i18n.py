#!/usr/bin/env python3
"""Fail if a string wrapped in _()/ngettext() is missing from po/en.po or untranslated.

Usage: tools/check_i18n.py [--update]   (--update rewrites po/game-hub.pot and merges en.po)
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PO = ROOT / "po"


def extract(out: Path) -> None:
    files = [l.strip() for l in (PO / "POTFILES").read_text().splitlines()
             if l.strip() and not l.startswith("#")]
    subprocess.run(
        ["xgettext", "--language=Python", "--keyword=_", "--keyword=N_", "--keyword=ngettext:1,2",
         "--from-code=UTF-8", "--add-comments=TRANSLATORS",
         "--no-location", "--package-name=game-hub", "-o", str(out), *files],
        check=True, cwd=ROOT)


def main() -> int:
    if "--update" in sys.argv:
        extract(PO / "game-hub.pot")
        subprocess.run(["msgmerge", "--update", "--no-fuzzy-matching", "--backup=none", "--no-location",
                        str(PO / "en.po"), str(PO / "game-hub.pot")], check=True)
        return 0
    problems = []
    listed = {l.strip() for l in (PO / "POTFILES").read_text().splitlines() if l.strip()}
    for path in sorted((ROOT / "gamehub").rglob("*.py")):
        rel = str(path.relative_to(ROOT))
        text = path.read_text(encoding="utf-8")
        if rel not in listed and re.search(r"\b(_|N_|ngettext)\(\"", text) \
                and path.name != "i18n.py":
            problems.append(f"{rel} uses _() but is not in po/POTFILES")
    with tempfile.TemporaryDirectory() as tmp:
        pot = Path(tmp) / "code.pot"
        extract(pot)
        res = subprocess.run(["msgcmp", "--use-untranslated", str(PO / "en.po"), str(pot)],
                             capture_output=True, text=True)
        if res.returncode != 0:
            problems.append("missing from en.po:\n" + res.stderr)
        for flag in ("--untranslated", "--only-fuzzy"):
            res = subprocess.run(["msgattrib", flag, "--no-obsolete", str(PO / "en.po")],
                                 capture_output=True, text=True)
            if 'msgid "' in res.stdout.replace('msgid ""', ""):
                problems.append(f"en.po entries ({flag}):\n" + res.stdout)
    if problems:
        print("\n".join(problems))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

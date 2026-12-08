import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gamehub import i18n

ROOT = Path(__file__).resolve().parents[1]


def test_missing_translation_falls_back_to_portuguese(monkeypatch, tmp_path):
    monkeypatch.setattr(i18n, "LOCALEDIR", tmp_path / "nope")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    i18n.reset()
    assert i18n._("Jogar") == "Jogar"
    assert i18n.ngettext("{n} jogo", "{n} jogos", 2) == "{n} jogos"


@pytest.mark.skipif(shutil.which("msgfmt") is None, reason="msgfmt missing")
def test_english_when_mo_present(monkeypatch, tmp_path):
    po = tmp_path / "en.po"
    po.write_text(
        'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
        '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n'
        'msgid "Jogar"\nmsgstr "Play"\n\n'
        'msgid "{n} jogo"\nmsgid_plural "{n} jogos"\nmsgstr[0] "{n} game"\nmsgstr[1] "{n} games"\n',
        encoding="utf-8")
    out = tmp_path / "en" / "LC_MESSAGES"
    out.mkdir(parents=True)
    subprocess.run(["msgfmt", str(po), "-o", str(out / "game-hub.mo")], check=True)
    monkeypatch.setattr(i18n, "LOCALEDIR", tmp_path)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    i18n.reset()
    assert i18n._("Jogar") == "Play"
    assert i18n.ngettext("{n} jogo", "{n} jogos", 2) == "{n} games"
    monkeypatch.setenv("LANGUAGE", "pt:en")
    i18n.reset()
    assert i18n._("Jogar") == "Jogar"
    monkeypatch.setenv("LANGUAGE", "en:pt")
    i18n.reset()
    assert i18n._("Jogar") == "Play"


@pytest.mark.skipif(shutil.which("xgettext") is None, reason="xgettext missing")
def test_all_strings_translated():
    res = subprocess.run([sys.executable, str(ROOT / "tools/check_i18n.py")],
                         capture_output=True, text=True, cwd=ROOT)
    assert res.returncode == 0, res.stdout + res.stderr

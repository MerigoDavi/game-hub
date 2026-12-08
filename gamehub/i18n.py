"""Translation helpers. Source strings are pt-BR; English comes from po/en.po."""
from __future__ import annotations

import gettext as _gettext
import os
from pathlib import Path

import gamehub

DOMAIN = "game-hub"
LOCALEDIR = Path(gamehub.__file__).parent / "locale"

_translation: _gettext.NullTranslations | None = None
_override: str | None = None  # the language chosen in the app; None follows the system
LANGUAGES = ("pt", "en")
_CODES = {"pt": "pt_BR", "en": "en"}


def set_language(code: str | None) -> None:
    """Use `code` ("pt"/"en") instead of the system language; None goes back to it."""
    global _override, _translation
    code = code if code in LANGUAGES else None
    if code != _override:
        _override = code
        _translation = None


def _languages() -> list[str]:
    """Ordered language codes: the app's choice, else the environment (LANGUAGE first)."""
    if _override:
        return [_CODES[_override]]
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if not value:
            continue
        langs = []
        for part in value.split(":"):
            part = part.split(".")[0].split("@")[0].strip()
            if part:
                langs.append(part)
        if langs:
            return langs
    return []


def _build() -> _gettext.NullTranslations:
    for lang in _languages():
        base = lang.split("_")[0].lower()
        if lang in ("C", "POSIX") or base == "pt":
            # the source language: msgid is the answer
            return _gettext.NullTranslations()
        try:
            return _gettext.translation(DOMAIN, str(LOCALEDIR), languages=[lang])
        except (OSError, ValueError):
            if base != lang:
                try:
                    return _gettext.translation(DOMAIN, str(LOCALEDIR), languages=[base])
                except (OSError, ValueError):
                    pass
    return _gettext.NullTranslations()


def reset() -> None:
    """Forget the cached translation (tests, language changes)."""
    global _translation
    _translation = None


def _t() -> _gettext.NullTranslations:
    global _translation
    if _translation is None:
        _translation = _build()
    return _translation


def _(msg: str) -> str:
    return _t().gettext(msg)


def ngettext(singular: str, plural: str, n: int) -> str:
    return _t().ngettext(singular, plural, n)


def N_(msg: str) -> str:
    """Mark a string for extraction without translating it (module-level constants)."""
    return msg

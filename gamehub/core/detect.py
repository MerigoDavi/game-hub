"""Source detection (installer vs portable) and name cleanup."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from gamehub.i18n import _

ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".iso"}
GENERIC_DIRS = {"Downloads", "Área de trabalho", "Desktop", "Documentos", "Documents"}
_SCAN_BYTES = 8 * 1024 * 1024
_INSTALLER_NAME = re.compile(r"^(setup|install)", re.I)


class ArchiveError(Exception):
    def __init__(self, message: str | None = None):
        super().__init__(message or _("Extraia o arquivo primeiro e arraste a pasta"))


@dataclass
class Source:
    kind: Literal["installer", "portable"]
    root: Path
    exe: Path | None
    suggested_name: str

    def to_dict(self) -> dict:
        return {"kind": self.kind, "root": str(self.root),
                "exe": str(self.exe) if self.exe else None,
                "suggested_name": self.suggested_name}

    @classmethod
    def from_dict(cls, d: dict) -> "Source":
        if not isinstance(d, dict):
            raise ValueError("source must be an object")
        kind, root, exe, name = (d.get("kind"), d.get("root"), d.get("exe"),
                                 d.get("suggested_name"))
        if kind not in ("installer", "portable"):
            raise ValueError("bad kind")
        if not isinstance(root, str) or not root:
            raise ValueError("bad root")
        if exe is not None and not isinstance(exe, str):
            raise ValueError("bad exe")
        if not isinstance(name, str):
            raise ValueError("bad name")
        return cls(kind, Path(root), Path(exe) if exe else None, name)


def clean_name(raw: str) -> str:
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", raw)
    s = re.sub(r"[-\s]*\b(?:FitGirl|DODI|GOG|CODEX|PLAZA|SKIDROW)\b[^-]*?\bRepack\b", " ", s, flags=re.I)
    s = re.sub(r"\bv\d+(?:\.\d+)*[a-z]?\b", " ", s, flags=re.I)
    s = re.sub(r"\bBuild\s*\d+\b", " ", s, flags=re.I)
    s = re.sub(r"\bRepack\b", " ", s, flags=re.I)
    s = re.sub(r"[._]+", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" -–—")


def safe_folder_name(name: str) -> str:
    """Plain-ASCII folder name: repack tools (FitGirl's unarc) fail on paths with ™ or accents."""
    s = re.sub(r"[\u2122\u00ae\u00a9]", "", name)  # ™ ® ©: NFKD would turn ™ into "TM"
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "", s)
    s = re.sub(r" {2,}", " ", s)
    s = s.strip().rstrip(". ").strip()
    return s or "Jogo"


def installer_type(exe: Path) -> Literal["inno", "nsis"] | None:
    try:
        with open(exe, "rb") as f:
            data = f.read(_SCAN_BYTES)
    except OSError:
        return None
    if b"Inno Setup Setup Data" in data:
        return "inno"
    if b"Nullsoft" in data:
        return "nsis"
    return None


def is_generic_dir(p: Path, home: Path) -> bool:
    """~ or a catch-all folder in it (Downloads, Desktop…), as written or after resolving
    symlinks on either side (e.g. ~/Downloads -> /disk2/Downloads)."""
    p, home = Path(p), Path(home)
    generic = [home] + [home / n for n in GENERIC_DIRS]
    if p in generic:
        return True
    try:
        real = p.resolve()
        return any(real == g.resolve() for g in generic)
    except OSError:
        return False


def _exes(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".exe")


def _is_installer(exe: Path) -> bool:
    return installer_type(exe) is not None or bool(_INSTALLER_NAME.match(exe.stem))


def _portable_exe(folder: Path, exes: list[Path]) -> Path | None:
    """Exe sitting next to <stem>_Data/ or UnityPlayer.dll, if any."""
    has_unity = (folder / "UnityPlayer.dll").exists()
    for e in exes:
        if (folder / f"{e.stem}_Data").is_dir():
            return e
    if has_unity and exes:
        return exes[0]
    return None


def _name(chosen: Path, exe: Path | None, home: Path) -> str:
    if is_generic_dir(chosen, home) and exe is not None:
        return clean_name(exe.stem)
    return clean_name(chosen.name)


def classify(path: Path, home: Path | None = None) -> Source:
    path = Path(path)
    home = home if home is not None else Path.home()
    if path.suffix.lower() in ARCHIVE_EXTS:
        raise ArchiveError()

    if path.is_file():
        folder, exes = path.parent, [path]
        chosen = folder
    else:
        chosen = folder = path
        exes = _exes(folder)
        if not exes:
            subs = [d for d in folder.iterdir() if d.is_dir()]
            with_exe = [d for d in subs if _exes(d)]
            if len(subs) == 1 or len(with_exe) == 1:
                sub = with_exe[0] if with_exe else subs[0]
                if _exes(sub):
                    folder, exes = sub, _exes(sub)
        if not exes:
            raise ValueError(_("Nenhum .exe encontrado"))

    pexe = _portable_exe(folder, exes)
    if pexe is not None:
        return Source("portable", folder, pexe, _name(chosen, pexe, home))
    installers = [e for e in exes if _is_installer(e)]
    if installers:
        exe = path if path.is_file() else installers[0]
        return Source("installer", folder, exe, _name(chosen, exe, home))
    exe = exes[0] if len(exes) == 1 else None
    if exe is None and is_generic_dir(folder, home):
        raise ValueError(_("Escolha a pasta do jogo, não uma pasta geral como Downloads"))
    return Source("portable", folder, exe, _name(chosen, exe or exes[0], home))

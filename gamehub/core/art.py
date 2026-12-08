from __future__ import annotations

import json
import os
import re
import shutil
import urllib.parse
import urllib.request
from collections.abc import Callable
from difflib import SequenceMatcher
import tempfile
from pathlib import Path

from gamehub.core.library import Art
from gamehub.i18n import _

SEARCH_URL = "https://store.steampowered.com/api/storesearch/"
CDN = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/{file}"
_SKIP = ("soundtrack", "dlc", "ost", "demo")
_USER_AGENT = "game-hub/0.1"
_TIMEOUT = 10
SGDB_API = "https://www.steamgriddb.com/api/v2"
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
MAX_COVER_BYTES = 20 * 1024 * 1024
CUSTOM_PREFIX = "cover-custom"


def _urlopen_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        return resp.read()


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward Authorization to another host on redirect."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and (urllib.parse.urlsplit(newurl).hostname
                                != urllib.parse.urlsplit(req.full_url).hostname):
            new.remove_header("Authorization")
        return new


def _sgdb_urlopen(url: str, headers: dict) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "game-hub", **headers})
    opener = urllib.request.build_opener(_SafeRedirect)
    with opener.open(req, timeout=_TIMEOUT) as resp:
        return resp.read(MAX_COVER_BYTES + 1)


def _sgdb_url_ok(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host == "steamgriddb.com"
                                        or host.endswith(".steamgriddb.com"))


def _drop_other_covers(folder: Path, keep: Path) -> None:
    for old in folder.glob("cover.*"):  # cover-custom.* does not match
        if old != keep:
            try:
                old.unlink()
            except OSError:
                pass


def _image_ext(data: bytes) -> str | None:
    """Extension implied by the magic bytes, or None when it is not a supported image."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def is_custom_cover(path: str | None) -> bool:
    return bool(path) and Path(path).name.startswith(CUSTOM_PREFIX + ".")


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def remove_custom_cover(game_id: str, art_dir: Path) -> None:
    folder = Path(art_dir) / game_id
    if folder.is_dir():
        for old in folder.glob(CUSTOM_PREFIX + ".*"):
            try:
                old.unlink()
            except OSError:
                pass


def set_custom_cover(game_id: str, image: Path, art_dir: Path) -> Path:
    """Copy a user-chosen image to art_dir/<id>/cover-custom.<ext>. ValueError when unusable."""
    image = Path(image)
    if image.suffix.lower() not in IMAGE_EXTS:
        raise ValueError(_("Formato de imagem não suportado"))
    try:
        if image.stat().st_size > MAX_COVER_BYTES:
            raise ValueError(_("Imagem grande demais (máximo 20 MB)"))
        with open(image, "rb") as f:
            data = f.read(MAX_COVER_BYTES + 1)
    except OSError as exc:
        raise ValueError(_("Não consegui ler a imagem: {exc}").format(exc=exc)) from exc
    if len(data) > MAX_COVER_BYTES:
        raise ValueError(_("Imagem grande demais (máximo 20 MB)"))
    ext = _image_ext(data)
    if ext is None:
        raise ValueError(_("O arquivo não é uma imagem válida"))
    dest = Path(art_dir) / game_id / f"{CUSTOM_PREFIX}{ext}"
    _write_atomic(dest, data)
    for other in dest.parent.glob(CUSTOM_PREFIX + ".*"):
        if other != dest:
            try:
                other.unlink()
            except OSError:
                pass
    return dest


def sgdb_cover(name: str, key: str,
               fetch: Callable[[str, dict], bytes] = _sgdb_urlopen) -> bytes | None:
    """Portrait cover from SteamGridDB, or None. Never raises."""
    if not key or not name:
        return None
    auth = {"Authorization": f"Bearer {key}"}
    try:
        found = json.loads(fetch(f"{SGDB_API}/search/autocomplete/{urllib.parse.quote(name, safe='')}", auth))
        item = pick_result(found.get("data") or [], name)
        if not item:
            return None
        grids = json.loads(fetch(f"{SGDB_API}/grids/game/{int(item['id'])}?dimensions=600x900", auth))
        url = next((g["url"] for g in grids.get("data") or []
                    if isinstance(g, dict) and isinstance(g.get("url"), str)), None)
        if not url or not _sgdb_url_ok(url):
            return None
        data = fetch(url, {})  # image CDN: no key sent
    except Exception:
        return None
    if not isinstance(data, bytes) or len(data) > MAX_COVER_BYTES:
        return None
    return data if _image_ext(data) else None


def _norm(text: str) -> str:
    text = re.sub(r"[^a-z0-9 ]+", "", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def pick_result(items: list[dict], name: str) -> dict | None:
    target = _norm(name)
    best, best_ratio = None, 0.0
    for item in items:
        words = _norm(item.get("name", "")).split()
        if any(w in _SKIP for w in words):
            continue
        ratio = SequenceMatcher(None, target, _norm(item.get("name", ""))).ratio()
        if ratio > best_ratio:
            best, best_ratio = item, ratio
    return best if best_ratio >= 0.6 else None


def _download(http_get: Callable[[str], bytes], url: str, path: Path) -> str | None:
    try:
        data = http_get(url)
    except Exception:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return str(path.resolve())


def fetch_art(
    name: str,
    dest: Path,
    http_get: Callable[[str], bytes] = _urlopen_get,
    sgdb_key: str | None = None,
    sgdb_fetch: Callable[[str, dict], bytes] = _sgdb_urlopen,
) -> tuple[int | None, str | None, Art]:
    """Steam art first; SteamGridDB cover as fallback when a key is given.

    Never touches cover-custom.*."""
    appid, sname, art = _fetch_steam(name, dest, http_get)
    if art.cover is None and sgdb_key:
        data = sgdb_cover(name, sgdb_key, sgdb_fetch)
        if data:
            path = Path(dest) / f"cover{_image_ext(data)}"
            try:
                _write_atomic(path, data)
                art.cover = str(path.resolve())
                _drop_other_covers(path.parent, path)
            except OSError:
                pass
    return appid, sname, art


def _fetch_steam(
    name: str,
    dest: Path,
    http_get: Callable[[str], bytes],
) -> tuple[int | None, str | None, Art]:
    query = urllib.parse.urlencode({"term": name, "l": "english", "cc": "US"})
    try:
        payload = json.loads(http_get(f"{SEARCH_URL}?{query}"))
        item = pick_result(payload.get("items", []), name)
    except Exception:
        return None, None, Art()
    if not item:
        return None, None, Art()
    appid = int(item["id"])
    dest = Path(dest)

    def url(file: str) -> str:
        return CDN.format(appid=appid, file=file)

    cover = _download(http_get, url("library_600x900.jpg"), dest / "cover.jpg")
    hero = _download(http_get, url("library_hero.jpg"), dest / "hero.jpg") or _download(
        http_get, url("header.jpg"), dest / "hero.jpg"
    )
    logo = _download(http_get, url("logo.png"), dest / "logo.png")
    return appid, item.get("name"), Art(cover=cover, hero=hero, logo=logo)


def extract_icon(exe_or_dir: Path, dest: Path) -> str | None:
    folder = Path(exe_or_dir)
    if folder.is_file():
        folder = folder.parent
    if not folder.is_dir():
        return None
    candidates = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".ico", ".png")]
    if not candidates:
        return None
    best = max(candidates, key=lambda p: p.stat().st_size)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"icon{best.suffix.lower()}"
    shutil.copyfile(best, target)
    return str(target)

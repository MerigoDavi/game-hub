from __future__ import annotations

import json
import re
import shutil
import urllib.parse
import urllib.request
from collections.abc import Callable
from difflib import SequenceMatcher
from pathlib import Path

from gamehub.core.library import Art

SEARCH_URL = "https://store.steampowered.com/api/storesearch/"
CDN = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/{file}"
_SKIP = ("soundtrack", "dlc", "ost", "demo")
_USER_AGENT = "game-hub/0.1"
_TIMEOUT = 10


def _urlopen_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        return resp.read()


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

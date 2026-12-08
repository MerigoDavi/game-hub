"""Achievement names, descriptions, icons and global percentages from Steam, cached on disk.

The Steam API key travels in the query string (Steam requires it): never log a URL."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from html.parser import HTMLParser
from dataclasses import dataclass
from pathlib import Path


log = logging.getLogger(__name__)



@dataclass
class AchievementInfo:
    api_name: str
    name: str
    description: str
    icon: str
    icon_gray: str
    hidden: bool
    percent: float | None


TTL = 30 * 86400
_TIMEOUT = 8
MAX_DOC = 4 * 1024 * 1024
MAX_ICON = 1024 * 1024
ICON_HOSTS = (".steamstatic.com", ".akamaihd.net", ".steampowered.com", ".steamcommunity.com")
SCHEMA_URL = ("https://api.steampowered.com/ISteamUserStats/GetSchemaForGame/v2/"
              "?key={key}&appid={appid}&l={lang}")
PERCENT_URL = ("https://api.steampowered.com/ISteamUserStats/"
               "GetGlobalAchievementPercentagesForApp/v2/?gameid={appid}")
COMMUNITY_URL = "https://steamcommunity.com/stats/{appid}/achievements/?l={lang}"


def urlopen_get(url: str, limit: int = MAX_DOC) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "game-hub"})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        return resp.read(limit + 1)


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _info_from(raw) -> AchievementInfo | None:
    try:
        pct = raw.get("percent")
        return AchievementInfo(str(raw["api_name"]), str(raw["name"]),
                               str(raw.get("description") or ""), str(raw.get("icon") or ""),
                               str(raw.get("icon_gray") or ""), bool(raw.get("hidden")),
                               float(pct) if pct is not None else None)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _load(appid: int, cache_dir: Path) -> tuple[float, list[AchievementInfo], bool] | None:
    try:
        data = json.loads((Path(cache_dir) / f"{appid}.json").read_text(encoding="utf-8"))
        items = [i for i in map(_info_from, data["items"]) if i is not None]
        return float(data["fetched"]), items, data.get("keyed") is True
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cached(appid: int, cache_dir: Path) -> list[AchievementInfo]:
    """The cached schema whatever its age; [] when missing or corrupt. No network."""
    got = _load(appid, cache_dir)
    return got[1] if got else []


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", ".").replace("%", "").strip())
    except ValueError:
        return None


def _parse_api(data: bytes) -> list[AchievementInfo]:
    stats = json.loads(data)["game"]["availableGameStats"]["achievements"]
    out = []
    for a in stats:
        if not isinstance(a, dict) or "name" not in a:
            continue
        out.append(AchievementInfo(str(a["name"]), str(a.get("displayName") or a["name"]),
                                   str(a.get("description") or ""), str(a.get("icon") or ""),
                                   str(a.get("icongray") or ""), bool(a.get("hidden")), None))
    return out


class _Community(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[dict] = []
        self._row: dict | None = None
        self._depth = 0
        self._field: str | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div":
            if "achieveRow" in (a.get("class") or "").split():
                if self._row is not None:  # previous row never closed
                    self.rows.append(self._row)
                self._row, self._depth, self._field = {}, 1, None
                return
            if self._row is not None:
                self._depth += 1
                if "achievePercent" in (a.get("class") or "").split():
                    self._field = "percent"
        elif self._row is not None:
            if tag == "img" and a.get("src") and "icon" not in self._row:
                self._row["icon"] = a["src"]
            elif tag == "h3":
                self._field = "name"
            elif tag == "h5":
                self._field = "description"

    def handle_data(self, data):
        if self._row is not None and self._field:
            self._row[self._field] = self._row.get(self._field, "") + data

    def handle_endtag(self, tag):
        if self._row is None:
            return
        if tag in ("h3", "h5"):
            self._field = None
        elif tag == "div":
            self._field = None
            self._depth -= 1
            if self._depth == 0:
                self.rows.append(self._row)
                self._row = None


def _parse_community(data: bytes) -> list[AchievementInfo]:
    parser = _Community()
    parser.feed(data.decode("utf-8", errors="replace"))
    out = []
    for r in parser.rows:
        name = r.get("name", "").strip()
        if not name:
            continue
        out.append(AchievementInfo("", name, r.get("description", "").strip(),
                                   r.get("icon", ""), "", False,
                                   _num(r["percent"]) if r.get("percent") else None))
    return out


def _merge_percent(infos: list[AchievementInfo], data: bytes) -> None:
    rows = json.loads(data)["achievementpercentages"]["achievements"]
    pct = {str(r["name"]): _num(r.get("percent")) for r in rows if isinstance(r, dict)}
    for info in infos:
        if info.api_name in pct:
            info.percent = pct[info.api_name]


def fetch(appid: int, *, key: str | None, fetch: Callable[[str], bytes],
          cache_dir: Path, lang: str = "brazilian",
          now: Callable[[], float] = time.time) -> list[AchievementInfo]:
    """Schema + global percentages. Fresh cache (30 days) is returned without network;
    any network error falls back to the cache, or []. Never raises, never logs URLs."""
    cache_dir = Path(cache_dir)
    got = _load(appid, cache_dir)
    if got and now() - got[0] < TTL and (got[2] or not key):
        return got[1]
    infos, keyed = [], False
    if key:
        try:
            infos = _parse_api(fetch(SCHEMA_URL.format(
                key=urllib.parse.quote(key, safe=""), appid=appid, lang=lang)))
            keyed = bool(infos)
        except Exception:
            log.debug("keyed schema fetch failed for %s", appid)  # e.g. 403: try the page
    if not infos:
        try:
            infos = _parse_community(fetch(COMMUNITY_URL.format(appid=appid, lang=lang)))
        except Exception:
            log.debug("achievement schema fetch failed for %s", appid)
    if not infos:
        return got[1] if got else []
    try:
        _merge_percent(infos, fetch(PERCENT_URL.format(appid=appid)))
    except Exception:
        log.debug("global percentages unavailable for %s", appid)
    try:
        payload = {"fetched": now(), "keyed": keyed, "items": [i.__dict__ for i in infos]}
        _atomic_write(cache_dir / f"{appid}.json", json.dumps(payload).encode("utf-8"))
    except OSError:
        pass
    return infos


def _icon_ok(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host.endswith(s) for s in ICON_HOSTS)


def _ext(data: bytes) -> str | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    return None


def icon_path(url: str, cache_dir: Path) -> Path | None:
    """The cached icon file for `url`, or None when it is not downloaded yet."""
    if not url:
        return None
    stem = hashlib.sha1(url.encode()).hexdigest()
    for ext in (".png", ".jpg"):
        p = Path(cache_dir) / "icons" / (stem + ext)
        if p.is_file():
            return p
    return None


def download_icon(url: str, cache_dir: Path, fetch: Callable[[str], bytes]) -> Path | None:
    """Download one icon (https, Steam hosts only, JPEG/PNG only, <= 1 MB). Cached."""
    if not url or not _icon_ok(url):
        return None
    have = icon_path(url, cache_dir)
    if have:
        return have
    try:
        data = fetch(url)
        ext = _ext(data)
        if ext is None or len(data) > MAX_ICON:
            return None
        dest = Path(cache_dir) / "icons" / (hashlib.sha1(url.encode()).hexdigest() + ext)
        _atomic_write(dest, data)
        return dest
    except Exception:
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def icon_fetch(url: str) -> bytes:
    """Icons come straight from the allowed host: a redirect is an error."""
    req = urllib.request.Request(url, headers={"User-Agent": "game-hub"})
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=_TIMEOUT) as resp:
        return resp.read(MAX_ICON + 1)

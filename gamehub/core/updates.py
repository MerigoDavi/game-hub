from __future__ import annotations

import json
import re
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta

API_URL = "https://api.github.com/repos/MerigoDavi/game-hub/releases/latest"
URL_PREFIX = "https://github.com/MerigoDavi/game-hub/"
INTERVAL = timedelta(hours=24)
_TIMEOUT = 5


def parse_version(s: str) -> tuple[int, ...]:
    """'v0.2.0' -> (0, 2, 0). ValueError when it is not a dotted number."""
    s = s.strip()
    if s[:1] in ("v", "V"):
        s = s[1:]
    if not re.fullmatch(r"\d+(\.\d+)*", s):
        raise ValueError(s)
    return tuple(int(p) for p in s.split("."))


def urlopen_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": "game-hub", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        return resp.read(1024 * 1024)


def due(last_check: str | None, now: datetime) -> bool:
    try:
        return not last_check or now - datetime.fromisoformat(last_check) >= INTERVAL
    except (TypeError, ValueError):
        return True


def check(current: str, fetch: Callable[[str], bytes] = urlopen_get, *,
          last_check: str | None, now: datetime) -> tuple[str, str] | None:
    """(tag, html_url) of a newer release, or None. At most once per 24 h; never raises."""
    if not due(last_check, now):
        return None
    try:
        data = json.loads(fetch(API_URL))
        tag, url = data["tag_name"], data["html_url"]
        if data.get("draft") or data.get("prerelease"):
            return None
        if not (isinstance(tag, str) and isinstance(url, str) and url.startswith(URL_PREFIX)):
            return None
        return (tag, url) if parse_version(tag) > parse_version(current) else None
    except Exception:
        return None

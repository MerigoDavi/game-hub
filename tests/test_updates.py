import json
from datetime import datetime, timedelta, timezone

from gamehub.core import updates

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
URL = "https://github.com/MerigoDavi/game-hub/releases/tag/v0.3.0"


def _fetch(tag="v0.3.0", url=URL, **extra):
    body = json.dumps({"tag_name": tag, "html_url": url, **extra}).encode()
    calls = []

    def fetch(u):
        calls.append(u)
        return body
    fetch.calls = calls
    return fetch


def test_parse_version():
    assert updates.parse_version("v0.2.0") == (0, 2, 0)
    assert updates.parse_version("1.10") == (1, 10)


def test_newer_detected():
    f = _fetch()
    assert updates.check("0.2.0", f, last_check=None, now=NOW) == ("v0.3.0", URL)
    assert f.calls == ["https://api.github.com/repos/MerigoDavi/game-hub/releases/latest"]


def test_same_or_older_none():
    assert updates.check("0.3.0", _fetch(), last_check=None, now=NOW) is None
    assert updates.check("0.4.0", _fetch(), last_check=None, now=NOW) is None


def test_check_offline_returns_none():
    def boom(_u):
        raise OSError("offline")
    assert updates.check("0.2.0", boom, last_check=None, now=NOW) is None
    assert updates.check("0.2.0", lambda _u: b"not json", last_check=None, now=NOW) is None


def test_check_throttled_24h():
    f = _fetch()
    recent = (NOW - timedelta(hours=3)).isoformat()
    assert updates.check("0.2.0", f, last_check=recent, now=NOW) is None
    assert f.calls == []
    old = (NOW - timedelta(hours=25)).isoformat()
    assert updates.check("0.2.0", f, last_check=old, now=NOW) is not None
    assert updates.check("0.2.0", f, last_check="lixo", now=NOW) is not None


def test_foreign_url_or_prerelease_ignored():
    assert updates.check("0.2.0", _fetch(url="https://evil.example/x"), last_check=None, now=NOW) is None
    assert updates.check("0.2.0", _fetch(prerelease=True), last_check=None, now=NOW) is None
    assert updates.check("0.2.0", _fetch(draft=True), last_check=None, now=NOW) is None
    assert updates.check("0.2.0", _fetch(tag="nightly"), last_check=None, now=NOW) is None

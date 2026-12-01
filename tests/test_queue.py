from pathlib import Path

from gamehub.core.detect import Source
from gamehub.core.queue import InstallQueue


def _src(name):
    return Source("installer", Path(f"/dl/{name}"), Path(f"/dl/{name}/setup.exe"), name)


def test_fifo_and_placeholders():
    q = InstallQueue()
    a = q.add(_src("A"), "Game A", payload="fa")
    b = q.add(_src("B"), "Game B")
    assert a.key != b.key and len(q) == 2
    cards = q.placeholders("Jogos")
    assert [(c.id, c.name, c.status) for c in cards] == [
        (a.key, "Game A", "queued"), (b.key, "Game B", "queued")]
    assert q.pop() is a and q.pop() is b and q.pop() is None


def test_cancel_and_has_source():
    q = InstallQueue()
    a = q.add(_src("A"), "Game A")
    assert q.has_source("/dl/A") and q.has_source("/dl/A/setup.exe")
    assert not q.has_source("/dl/B")
    assert q.cancel(a.key) is a and q.cancel(a.key) is None
    assert len(q) == 0 and not q.has_source("/dl/A")


def test_keys_stay_unique_after_cancel():
    q = InstallQueue()
    a = q.add(_src("A"), "A")
    q.cancel(a.key)
    assert q.add(_src("B"), "B").key != a.key

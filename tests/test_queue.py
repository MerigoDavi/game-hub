import json
from pathlib import Path
from types import SimpleNamespace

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


def _real_src(tmp_path, name):
    root = tmp_path / name
    root.mkdir()
    return Source("installer", root, root / "setup.exe", name)


def test_queue_roundtrip(tmp_path):
    cover = tmp_path / "c.jpg"
    cover.write_bytes(b"x")
    art = SimpleNamespace(cover=str(cover))
    q = InstallQueue()
    q.add(_real_src(tmp_path, "A"), "Game A", SimpleNamespace(result=(1, "A", art)))
    q.add(_real_src(tmp_path, "B"), "Game B", SimpleNamespace(result=None))
    f = tmp_path / "sub" / "queue.json"
    q.save(f)
    q2 = InstallQueue()
    assert q2.load(f) == []
    a, b = list(q2)
    assert (a.name, a.source, a.cover) == ("Game A", q.pop().source, str(cover))
    assert (b.name, b.cover) == ("Game B", None)
    assert not list(f.parent.glob("*.tmp"))


def test_queue_load_skips_missing_source(tmp_path):
    q = InstallQueue()
    q.add(_real_src(tmp_path, "A"), "A")
    q.add(Source("portable", tmp_path / "gone", None, "G"), "Gone")
    f = tmp_path / "queue.json"
    q.save(f)
    q2 = InstallQueue()
    msgs = q2.load(f)
    assert [i.name for i in q2] == ["A"] and len(msgs) == 1 and "Gone" in msgs[0]


def test_queue_load_skips_bad_items(tmp_path):
    f = tmp_path / "queue.json"
    q = InstallQueue()
    f.write_text("not json{")
    assert len(q.load(f)) == 1 and len(q) == 0
    f.write_text('{"items": 5}')
    assert len(q.load(f)) == 1
    good = _real_src(tmp_path, "A").to_dict()
    f.write_text(json.dumps({"items": [
        7, {"name": 1, "source": good}, {"name": "x"},
        {"name": "x", "source": {"kind": "weird", "root": "/", "exe": None, "suggested_name": "x"}},
        {"name": "x", "source": {**good, "root": 3}},
        {"name": "ok", "source": good, "cover": 4},
        {"name": "fine", "source": good}]}))
    msgs = q.load(f)
    assert [i.name for i in q] == ["fine"] and len(msgs) == 6
    assert q.load(tmp_path / "none.json") == []


def test_queue_keys_continue_after_load(tmp_path):
    q = InstallQueue()
    q.add(_real_src(tmp_path, "A"), "A")
    q.add(_real_src(tmp_path, "B"), "B")
    f = tmp_path / "queue.json"
    q.save(f)
    q2 = InstallQueue()
    q2.load(f)
    new = q2.add(_real_src(tmp_path, "C"), "C")
    keys = [i.key for i in q2]
    assert len(set(keys)) == 3 and keys[-1] == new.key


def test_queue_load_then_add_then_save_keeps_both(tmp_path):
    f = tmp_path / "queue.json"
    q = InstallQueue()
    q.add(_real_src(tmp_path, "A"), "A")
    q.save(f)
    q2 = InstallQueue()
    q2.load(f)
    q2.add(_real_src(tmp_path, "B"), "B")
    q2.save(f)
    q3 = InstallQueue()
    q3.load(f)
    assert [i.name for i in q3] == ["A", "B"]


def test_queue_load_drops_cover_outside_art_dir(tmp_path):
    art = tmp_path / "art"
    (art / ".fila-1").mkdir(parents=True)
    inside = art / ".fila-1" / "c.jpg"
    inside.write_bytes(b"x")
    outside = tmp_path / "precious.jpg"
    outside.write_bytes(b"x")
    f = tmp_path / "queue.json"
    src = _real_src(tmp_path, "A").to_dict()
    f.write_text(json.dumps({"items": [
        {"name": "in", "source": src, "cover": str(inside)},
        {"name": "out", "source": src, "cover": str(outside)}]}))
    q = InstallQueue()
    q.load(f, art)
    assert [i.cover for i in q] == [str(inside), None]

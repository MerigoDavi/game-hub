"""Install queue: games waiting their turn (installs run one at a time in the bottle)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from gamehub.core.detect import Source
from gamehub.core.library import Game
from gamehub.i18n import _


@dataclass
class QueuedItem:
    key: str  # "fila-N", shelf-only id
    source: Source
    name: str
    payload: object = None  # UI data (the art fetch)
    cover: str | None = None  # finished cover restored from disk (set by load)


def _inside(path: Path, base: Path | None) -> bool:
    if base is None:
        return True
    try:
        path.resolve().relative_to(Path(base).resolve())
        return True
    except ValueError:
        return False


class InstallQueue:
    def __init__(self) -> None:
        self._items: list[QueuedItem] = []
        self._n = 0

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self):
        return iter(list(self._items))

    def add(self, source: Source, name: str, payload: object = None) -> QueuedItem:
        self._n += 1
        item = QueuedItem(f"fila-{self._n}", source, name, payload)
        self._items.append(item)
        return item

    def has_source(self, path: str | Path) -> bool:
        p = Path(path)
        return any(p in (Path(i.source.root), Path(i.source.exe or "")) for i in self._items)

    def cancel(self, key: str) -> QueuedItem | None:
        for i, item in enumerate(self._items):
            if item.key == key:
                return self._items.pop(i)
        return None

    def pop(self) -> QueuedItem | None:
        return self._items.pop(0) if self._items else None

    def placeholders(self, bottle: str) -> list[Game]:
        """Shelf cards for the waiting games (never saved to the library)."""
        return [Game(id=i.key, name=i.name, bottle=bottle, program_name=i.name, exe_path="",
                     install_dir="", kind=i.source.kind, status="queued")
                for i in self._items]

    def save(self, path: Path) -> None:
        """Write the waiting games atomically (source, name, finished cover if any)."""
        items = []
        for i in self._items:
            res = getattr(i.payload, "result", None)
            cover = None
            try:
                cover = res[2].cover
            except (TypeError, IndexError, AttributeError):
                pass
            items.append({"source": i.source.to_dict(), "name": i.name,
                          "cover": cover or i.cover})
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        os.replace(tmp, path)

    def load(self, path: Path, art_dir: Path | None = None) -> list[str]:
        """Append saved items; return a message for each one skipped.

        A cover outside art_dir (when given) is dropped, never trusted."""
        path = Path(path)
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            raw = data["items"]
            if not isinstance(raw, list):
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError):
            return [_("A fila salva estava ilegível e foi ignorada.")]
        msgs: list[str] = []
        for entry in raw:
            try:
                name = entry["name"]
                cover = entry.get("cover")
                if not isinstance(name, str) or not name:
                    raise ValueError("name")
                if cover is not None and not isinstance(cover, str):
                    raise ValueError("cover")
                src = Source.from_dict(entry["source"])
            except (ValueError, KeyError, TypeError, AttributeError):
                msgs.append(_("Um item da fila estava danificado e foi ignorado."))
                continue
            if not Path(src.root).exists():
                msgs.append(_("{name} saiu da fila: a pasta não existe mais.").format(name=name))
                continue
            if cover and not (Path(cover).exists() and _inside(Path(cover), art_dir)):
                cover = None
            self.add(src, name).cover = cover
        return msgs

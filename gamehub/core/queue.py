"""Install queue: games waiting their turn (installs run one at a time in the bottle)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from gamehub.core.detect import Source
from gamehub.core.library import Game


@dataclass
class QueuedItem:
    key: str  # "fila-N", shelf-only id
    source: Source
    name: str
    payload: object = None  # UI data (the art fetch)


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

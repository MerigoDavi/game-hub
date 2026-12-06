"""pt-BR formatting for playtime, dates and sizes."""
from __future__ import annotations

from datetime import datetime

_MONTHS = ("jan.", "fev.", "mar.", "abr.", "mai.", "jun.",
           "jul.", "ago.", "set.", "out.", "nov.", "dez.")


def playtime(seconds: int) -> str:
    if seconds <= 0:
        return "Nunca jogado"
    if seconds < 60:
        return "menos de 1 min"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    if hours >= 10:
        return f"{hours} h"
    return f"{hours} h {rest:02d} min"


def when(iso: str | None, now: datetime) -> str:
    if not iso:
        return ""
    try:
        moment = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    if moment.tzinfo is not None:
        moment = moment.astimezone(now.tzinfo).replace(tzinfo=None)
    days = (now.date() - moment.date()).days
    if days <= 0:
        return "hoje"
    if days == 1:
        return "ontem"
    if days <= 6:
        return f"há {days} dias"
    text = f"em {moment.day} de {_MONTHS[moment.month - 1]}"
    return text if moment.year == now.year else f"{text} de {moment.year}"


def summary(seconds: int, last_played: str | None, now: datetime) -> str:
    """"12 h · ontem", or just the playtime when there is no usable date."""
    parts = [playtime(seconds), when(last_played, now) if seconds > 0 else ""]
    return " · ".join(p for p in parts if p)


def size(n: int) -> str:
    if n < 1000:
        return f"{n} B"
    for unit, div, nxt in (("KB", 1000, 1_000_000), ("MB", 1_000_000, 1_000_000_000)):
        if round(n / div) < 1000:
            return f"{round(n / div)} {unit}"
    return f"{n / 1_000_000_000:.1f} GB".replace(".", ",")

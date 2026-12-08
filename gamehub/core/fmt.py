"""pt-BR formatting for playtime, dates and sizes."""
from __future__ import annotations

from datetime import datetime

from gamehub.i18n import _


def _months() -> tuple[str, ...]:
    return (_("jan."), _("fev."), _("mar."), _("abr."), _("mai."), _("jun."),
            _("jul."), _("ago."), _("set."), _("out."), _("nov."), _("dez."))


def playtime(seconds: int) -> str:
    if seconds <= 0:
        return _("Nunca jogado")
    if seconds < 60:
        return _("menos de 1 min")
    minutes = seconds // 60
    if minutes < 60:
        return _("{minutes} min").format(minutes=minutes)
    hours, rest = divmod(minutes, 60)
    if hours >= 10:
        return _("{hours} h").format(hours=hours)
    return _("{hours} h {rest:02d} min").format(hours=hours, rest=rest)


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
        return _("hoje")
    if days == 1:
        return _("ontem")
    if days <= 6:
        return _("há {days} dias").format(days=days)
    text = _("em {day} de {month}").format(day=moment.day, month=_months()[moment.month - 1])
    return text if moment.year == now.year else _("{date} de {year}").format(date=text, year=moment.year)


def summary(seconds: int, last_played: str | None, now: datetime) -> str:
    """"12 h · ontem", or just the playtime when there is no usable date."""
    date = when(last_played, now)
    if seconds <= 0:
        return date or playtime(seconds)  # v0.1 games: played, but no playtime recorded
    return " · ".join(p for p in (playtime(seconds), date) if p)


def size(n: int) -> str:
    if n < 1000:
        return _("{n} B").format(n=n)
    for unit, div, nxt in (("KB", 1000, 1_000_000), ("MB", 1_000_000, 1_000_000_000)):
        if round(n / div) < 1000:
            return _("{n} {unit}").format(n=round(n / div), unit=unit)
    return _("{n} GB").format(n=f"{n / 1_000_000_000:.1f}".replace(".", _(",")))  # TRANSLATORS: decimal separator

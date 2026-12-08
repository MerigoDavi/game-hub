from __future__ import annotations

import unicodedata

from gamehub.core.library import CATEGORIES, Game

VIEWS = ("todos", "favoritos") + CATEGORIES


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def apply(games: list[Game], query: str, view: str) -> list[Game]:
    """Filter the shelf: accent/case-insensitive name search, then the chosen view.

    Queued and installing cards are always kept in "todos" so progress never hides."""
    needle = _fold(query.strip())
    out = []
    for game in games:
        if view == "todos" and game.status in ("queued", "installing"):
            out.append(game)
            continue
        if needle and needle not in _fold(game.name):
            continue
        if view == "favoritos" and not game.favorite:
            continue
        if view in CATEGORIES and game.category != view:
            continue
        out.append(game)
    return out


# ---- roulette ---------------------------------------------------------
ROULETTE_TAGS = ("favorito", "jogando", "quero-jogar", "terminados", "sem-categoria",
                 "nunca-jogado")


def tags(game: Game) -> set[str]:
    out = {game.category} if game.category in CATEGORIES else {"sem-categoria"}
    if game.favorite:
        out.add("favorito")
    if not game.playtime_s and not game.last_played:
        out.add("nunca-jogado")
    return out


def roulette_pool(games: list[Game], include: set[str], exclude: set[str]) -> list[Game]:
    """Installed games for the roulette. A game enters when it has any of the `include`
    tags (or `include` is empty) and none of the `exclude` tags."""
    out = []
    for game in games:
        if game.status != "ok":
            continue
        t = tags(game)
        if include and not (t & include):
            continue
        if t & exclude:
            continue
        out.append(game)
    return out

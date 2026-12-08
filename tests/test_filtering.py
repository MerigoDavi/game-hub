from gamehub.core import filtering
from gamehub.core.library import Game


def g(name, **kw):
    base = dict(id=name.lower(), name=name, bottle="Jogos", program_name=name,
                exe_path="C:/g.exe", install_dir="C:/G", kind="installer")
    base.update(kw)
    return Game(**base)


def names(games):
    return [x.name for x in games]


def test_search_ignores_accents_and_case():
    games = [g("Pokémon Red"), g("Celeste")]
    assert names(filtering.apply(games, "pokemon", "todos")) == ["Pokémon Red"]
    assert names(filtering.apply(games, "CELES", "todos")) == ["Celeste"]
    assert names(filtering.apply(games, "  ", "todos")) == ["Pokémon Red", "Celeste"]


def test_view_favorites():
    games = [g("A", favorite=True), g("B")]
    assert names(filtering.apply(games, "", "favoritos")) == ["A"]


def test_view_category():
    games = [g("A", category="jogando"), g("B", category="terminados"), g("C")]
    assert names(filtering.apply(games, "", "jogando")) == ["A"]
    assert names(filtering.apply(games, "", "terminados")) == ["B"]
    assert names(filtering.apply(games, "", "quero-jogar")) == []


def test_installing_always_in_todos():
    games = [g("Celeste"), g("Fila", status="queued"), g("Baixando", status="installing")]
    assert names(filtering.apply(games, "zzz", "todos")) == ["Fila", "Baixando"]
    assert names(filtering.apply(games, "", "favoritos")) == []


def test_query_combined_with_view():
    games = [g("Pokémon Red", favorite=True), g("Pokémon Gold"), g("Celeste", favorite=True)]
    assert names(filtering.apply(games, "pokemon", "favoritos")) == ["Pokémon Red"]
    games[1].category = "jogando"
    assert names(filtering.apply(games, "gold", "jogando")) == ["Pokémon Gold"]
    assert names(filtering.apply(games, "celeste", "jogando")) == []


def test_roulette_pool_include_exclude():
    games = [g("Fin", category="terminados", playtime_s=10),
             g("Play", category="jogando", favorite=True, playtime_s=5),
             g("New"),
             g("Want", category="quero-jogar"),
             g("Broken", status="failed")]
    assert names(filtering.roulette_pool(games, set(), set())) == ["Fin", "Play", "New", "Want"]
    assert names(filtering.roulette_pool(games, set(), {"terminados"})) == ["Play", "New", "Want"]
    assert names(filtering.roulette_pool(games, {"favorito", "quero-jogar"}, set())) == ["Play", "Want"]
    assert names(filtering.roulette_pool(games, {"nunca-jogado"}, {"quero-jogar"})) == ["New"]
    assert filtering.tags(games[2]) == {"sem-categoria", "nunca-jogado"}

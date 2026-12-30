import sqlite3
from pathlib import Path

import pytest
from pydantic import ValidationError

from ludograph import db
from ludograph.graph import Graph, load, problems
from ludograph.schema import Concept, Game, Influence, Uses

DATA = Path(__file__).parent.parent / "data"


def concept(id, variant_of=None):
    return Concept(id=id, name=id, definition=id, variant_of=variant_of)


def game(id, *concepts, date="2000", **fields):
    uses = [Uses(concept=c, evidence="inferred") for c in concepts]
    return Game(id=id, name=id, releases=[{"id": "original", "date": date}], uses=uses, **fields)


def graph(games, concepts):
    return Graph({g.id: g for g in games}, {c.id: c for c in concepts}, {"s": None})


def influence(target, **fields):
    return Influence(game=target, evidence="secondary", source="s", **fields)


def test_influence_needs_a_source():
    with pytest.raises(ValidationError):
        Influence(game="a", evidence="inferred")
    with pytest.raises(ValidationError):
        Influence(game="a", evidence="secondary")


def test_rare_concepts_outweigh_common_ones():
    g = graph(
        [game("a", "jump", "rare"), game("b", "jump", "rare"), game("c", "jump"), game("d", "other")],
        [concept("jump"), concept("rare"), concept("other")],
    )
    # b and c are both two hops from a, but only b shares the rare concept.
    assert [n[0] for n in g.neighbors("a")] == ["b", "c", "d"]


def test_variants_share_their_parent():
    g = graph(
        [game("a", "x"), game("b", "y"), game("c", "z")],
        [concept("parent"), concept("x", "parent"), concept("y", "parent"), concept("z")],
    )
    assert g.neighbors("a")[0][2] == {"parent"}


def test_influence_cannot_come_from_the_future():
    old = game("old", "x", date="1990", influenced_by=[influence("new")])
    new = game("new", "x", date="1991-05")
    assert "came out later" in problems(graph([old, new], [concept("x")]))[0]


def test_a_later_release_can_have_later_influences():
    old = Game(
        id="old", name="old",
        releases=[{"id": "original", "date": "1990"}, {"id": "remake", "date": "2000"}],
        uses=[Uses(concept="x", evidence="inferred", since="remake")],
        influenced_by=[influence("new", since="remake")],
    )
    assert problems(graph([old, game("new", "x", date="1995")], [concept("x")])) == []


def test_partial_dates_are_not_guessed():
    # 1990 against 1990-05 could be either order, so it is allowed.
    a = game("a", "x", date="1990", influenced_by=[influence("b")])
    assert problems(graph([a, game("b", "x", date="1990-05")], [concept("x")])) == []


def test_variant_cycles_are_reported():
    loop = [concept("a", "b"), concept("b", "a")]
    assert any("loops" in p for p in problems(graph([], loop)))


def test_seed_data_builds(tmp_path):
    seed = load(DATA)
    out = tmp_path / "ludograph.db"
    db.build(seed, out)
    connection = sqlite3.connect(out)
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert connection.execute("SELECT count(*) FROM game").fetchone()[0] == len(seed.games)
    connection.close()


def test_lineage_is_transitive():
    parents = {row[1] for row in db.lineage(load(DATA), "dead-cells")}
    assert {"The Binding of Isaac", "Spelunky", "NetHack", "Hack"} <= parents

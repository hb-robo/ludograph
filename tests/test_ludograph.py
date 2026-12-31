import json
import sqlite3
from pathlib import Path

import pytest
from pydantic import ValidationError

from ludograph import db, view
from ludograph.cli import years
from ludograph.graph import Graph, load, problems
from ludograph.schema import Concept, Evidence, Influence, Maker, Medium, Source, Uses, Work

DATA = Path(__file__).parent.parent / "data"


def source(id, **fields):
    return Source(id=id, title=id, url=id, kind="review", **fields)


def concept(id, variant_of=None, media="any"):
    return Concept(id=id, name=id, definition=id, variant_of=variant_of, media=media)


def work(id, *concepts, date="2000", medium="game", **fields):
    uses = [Uses(concept=c, evidence="inferred") for c in concepts]
    return Work(id=id, name=id, medium=medium, versions=[{"id": "original", "date": date}],
                uses=uses, **fields)


def graph(works, concepts, makers=()):
    return Graph({g.id: g for g in works}, {c.id: c for c in concepts}, {"s": source("s")},
                 {m: Maker(id=m, name=m) for m in makers})


def influence(target, **fields):
    return Influence(work=target, evidence="reported", source="s", **fields)


def test_influence_needs_a_source():
    with pytest.raises(ValidationError):
        Influence(work="a", evidence="inferred")
    with pytest.raises(ValidationError):
        Influence(work="a", evidence="reported")


def test_rare_concepts_outweigh_common_ones():
    g = graph(
        [work("a", "jump", "rare"), work("b", "jump", "rare"), work("c", "jump"), work("d", "other")],
        [concept("jump"), concept("rare"), concept("other")],
    )
    # b and c are both two hops from a, but only b shares the rare concept.
    assert [n[0] for n in g.neighbors("a")] == ["b", "c", "d"]


def test_variants_share_their_parent():
    g = graph(
        [work("a", "x"), work("b", "y"), work("c", "z")],
        [concept("parent"), concept("x", "parent"), concept("y", "parent"), concept("z")],
    )
    assert g.neighbors("a")[0][2] == {"parent"}


def test_influence_cannot_come_from_the_future():
    old = work("old", "x", date="1990", influenced_by=[influence("new")])
    new = work("new", "x", date="1991-05")
    assert "is later" in problems(graph([old, new], [concept("x")]))[0]


def test_a_later_version_can_have_later_influences():
    old = Work(
        id="old", name="old", medium="game",
        versions=[{"id": "original", "date": "1990"}, {"id": "remake", "date": "2000"}],
        uses=[Uses(concept="x", evidence="inferred", since="remake")],
        influenced_by=[influence("new", since="remake")],
    )
    assert problems(graph([old, work("new", "x", date="1995")], [concept("x")])) == []


def test_partial_dates_are_not_guessed():
    # 1990 against 1990-05 could be either order, so it is allowed.
    a = work("a", "x", date="1990", influenced_by=[influence("b")])
    assert problems(graph([a, work("b", "x", date="1990-05")], [concept("x")])) == []


def test_variant_cycles_are_reported():
    loop = [concept("a", "b"), concept("b", "a")]
    assert any("loops" in p for p in problems(graph([], loop)))


def test_seed_data_builds(tmp_path):
    seed = load(DATA)
    out = tmp_path / "ludograph.db"
    db.build(seed, out)
    connection = sqlite3.connect(out)
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert connection.execute("SELECT count(*) FROM work").fetchone()[0] == len(seed.works)
    connection.close()


def test_lineage_is_transitive():
    parents = {row[1] for row in db.lineage(load(DATA), "dead-cells")}
    assert {"The Binding of Isaac", "Spelunky", "NetHack", "Hack"} <= parents


def test_other_media_do_not_change_how_games_compare():
    games = [work("a", "fork", "jump"), work("b", "fork"), work("c", "jump"), work("d", "run")]
    films = [work(f"film-{n}", "choice", medium="film") for n in range(5)]
    mechanics = [concept("jump", media=["game"]), concept("run", media=["game"])]

    def scores(works, concepts):
        return [n[:2] for n in graph(works, concepts).neighbors("a", "game")]

    # The second graph also puts a shared parent above one of the game concepts.
    before = scores(games, [concept("fork", media=["game"]), *mechanics])
    after = scores(games + films,
                   [concept("choice"), concept("fork", "choice", media=["game"]), *mechanics])
    assert after == before


def test_the_most_specific_shared_concept_is_named():
    g = graph([work("a", "fork"), work("b", "fork"), work("c", "z")],
              [concept("choice"), concept("fork", "choice"), concept("z")])
    assert g.neighbors("a")[0][2] == {"fork"}


def test_works_in_different_media_can_be_neighbors():
    g = graph([work("a", "x"), work("b", "x", medium="film"), work("c", "y")],
              [concept("x"), concept("y")])
    assert [n[0] for n in g.neighbors("a")] == ["b", "c"]
    assert [n[0] for n in g.neighbors("a", "film")] == ["b"]


def test_concepts_stay_inside_their_media():
    g = graph([work("a", "jump", medium="painting")], [concept("jump", media=["game"])])
    assert "does not apply to painting" in problems(g)[0]


def test_variants_cannot_reach_past_their_parent():
    g = graph([], [concept("wide", "narrow"), concept("narrow", media=["game"])])
    assert "applies to media" in problems(g)[0]


def test_concepts_seen_in_one_medium_are_listed():
    g = graph([work("a", "x", "y"), work("b", "y", medium="film")], [concept("x"), concept("y")])
    assert g.single_medium_concepts() == [("x", "game")]


@pytest.mark.parametrize("earlier, later", [
    ("-0799/-0700", "-0018"),  # the older BCE date has the larger number
    ("-0018", "1321"),
    ("1508/1512", "1513"),
])
def test_old_and_long_dates_are_ordered(earlier, later):
    def found(first, second):
        a = work("a", "x", date=second, influenced_by=[influence("b")])
        return problems(graph([a, work("b", "x", date=first)], [concept("x")]))

    assert found(earlier, later) == []
    assert "is later" in found(later, earlier)[0]


def test_overlapping_date_ranges_are_not_guessed():
    a = work("a", "x", date="1508/1512", influenced_by=[influence("b")])
    assert problems(graph([a, work("b", "x", date="1510/1520")], [concept("x")])) == []


@pytest.mark.parametrize("date", ["1512/1508", "1990-13", "800 BCE"])
def test_bad_dates_are_rejected(date):
    with pytest.raises(ValidationError):
        work("a", "x", date=date)


def test_dates_are_shown_as_years():
    assert [years(d) for d in ("1986-04-11/1986-04-18", "1953/1954", "-0799")] == [
        "1986", "1953-1954", "800 BCE"]


def test_seed_covers_every_medium():
    assert {w.medium for w in load(DATA).works.values() if not w.stub} == set(Medium)


def credit(maker, concepts):
    return {"maker": maker, "concepts": concepts, "source": "s"}


GUESS = [{"concept": "x", "evidence": "inferred"}]


def test_a_sourced_link_stands_without_elements():
    a = work("a", "x", date="2001", influenced_by=[influence("b")])
    assert problems(graph([a, work("b", "y")], [concept("x"), concept("y")])) == []


def test_an_inferred_element_must_be_in_both_works():
    def found(a_uses, b_uses):
        a = work("a", a_uses, date="2001", influenced_by=[influence("b", elements=GUESS)])
        return problems(graph([a, work("b", b_uses)], [concept("x"), concept("y")]))

    assert found("x", "x") == []
    assert "own 'uses'" in found("y", "x")[0]
    assert "credit it there too" in found("x", "y")[0]


def test_a_sourced_element_does_not_wait_for_the_origin_to_be_tagged():
    cited = [{"concept": "x", "evidence": "reported", "source": "s"}]
    a = work("a", "x", date="2001", influenced_by=[influence("b", elements=cited)])
    assert problems(graph([a, work("b", stub=True)], [concept("x")])) == []


def test_one_link_per_origin():
    a = work("a", "x", date="2001", influenced_by=[influence("b"), influence("b")])
    assert "twice" in problems(graph([a, work("b", "x")], [concept("x")]))[0]


def test_influence_has_exactly_one_target():
    link = {"evidence": "reported", "source": "s"}
    for target in ({}, {"work": "a", "maker": "m"}, {"maker": "m", "kind": "adaptation"}):
        with pytest.raises(ValidationError):
            Influence(**link, **target)


def test_an_element_from_a_maker_must_be_in_an_earlier_work_of_theirs():
    def found(date):
        link = Influence(maker="m", evidence="reported", source="s", elements=GUESS)
        b = work("b", "x", date=date, makers=[credit("m", ["x"])])
        return problems(graph([work("a", "x", date="2000", influenced_by=[link]), b],
                              [concept("x")], ["m"]))

    assert found("1990") == []
    assert "credit it there too" in found("2010")[0]


def test_a_maker_ends_the_lineage():
    rows = db.lineage(load(DATA), "monument-valley")
    assert [(r[1], r[2]) for r in rows] == [("M. C. Escher", None)]


def test_credit_for_concepts_needs_a_source():
    with pytest.raises(ValidationError):
        work("a", "x", makers=[{"maker": "m", "concepts": ["x"]}])


def test_credit_must_match_what_the_work_uses():
    a = work("a", "x", makers=[credit("m", ["y"])])
    assert "not in 'uses'" in problems(graph([a], [concept("x"), concept("y")], ["m"]))[0]


def test_influence_only_reaches_the_maker_of_what_was_taken():
    took_face = [{"concept": "face", "evidence": "reported", "source": "s"}]
    old = work("old", "face", "battle", date="1997",
               makers=[credit("artist", ["face"]), credit("designer", ["battle"]), {"maker": "crew"}])
    new = work("new", "face", influenced_by=[influence("old", elements=took_face)])
    vague = work("vague", "face", influenced_by=[influence("old")])
    g = graph([old, new, vague], [concept("face"), concept("battle")],
              ["artist", "designer", "crew"])
    assert problems(g) == []
    assert [(w.id, c) for w, _, c in g.reach("artist")] == [("new", {"face"})]
    assert g.reach("designer") == g.reach("crew") == []


def test_a_sole_author_gets_links_that_do_not_say_what_was_taken():
    old = work("old", "x", date="1922", makers=[credit("author", "all")])
    g = graph([old, work("new", "x", influenced_by=[influence("old")])], [concept("x")], ["author"])
    assert [w.id for w, _, _ in g.reach("author")] == ["new"]


def test_credit_covers_variants():
    old = work("old", "sword", makers=[credit("artist", ["weapon"])])
    g = graph([old], [concept("weapon"), concept("sword", "weapon")], ["artist"])
    assert g.made("artist", "old") == {"weapon", "sword"}


def test_first_hand_evidence_names_the_speaker():
    with pytest.raises(ValidationError):
        Uses(concept="x", evidence="maker", source="s")
    with pytest.raises(ValidationError):
        Uses(concept="x", evidence="reported", source="s", said_by="m")


def said(who, evidence, *credits):
    claim = Uses(concept="x", evidence=evidence, source="s", said_by=who)
    a = Work(id="a", name="a", medium="game", versions=[{"id": "original", "date": "2000"}],
             makers=credits, uses=[claim])
    return problems(graph([a], [concept("x")], ["artist", "director"]))


def test_a_teammate_cannot_speak_as_the_maker_of_someone_elses_part():
    credits = [credit("artist", ["x"]), {"maker": "director"}]
    assert said("artist", "maker", *credits) == []
    assert "'team'" in said("director", "maker", *credits)[0]
    assert said("director", "team", *credits) == []


def test_someone_outside_the_work_is_only_reporting():
    assert "'reported'" in said("director", "team", credit("artist", ["x"]))[0]


def test_lineage_can_stop_at_a_grade():
    first_hand = Influence(work="b", evidence="maker", said_by="m", source="s")
    works = [work("a", "x", date="2002", makers=[{"maker": "m"}], influenced_by=[first_hand]),
             work("b", "x", date="2001", influenced_by=[influence("c")]),
             work("c", "x", date="2000")]
    g = graph(works, [concept("x")], ["m"])
    g.sources = {"s": source("s")}
    assert problems(g) == []
    assert [r[1] for r in db.lineage(g, "a")] == ["b", "c"]
    assert [r[1] for r in db.lineage(g, "a", "maker")] == ["b"]


def test_a_critic_can_support_a_concept_but_not_an_influence():
    assert Uses(concept="x", evidence="inferred", source="review").source == "review"
    with pytest.raises(ValidationError):
        Influence(work="a", evidence="inferred", source="review")


def test_an_empty_comparison_is_kept_but_changes_nothing():
    g = graph([work("a", "x"), work("b", "y"), work("c", "x")], [concept("x"), concept("y")])
    before = g.neighbors("a")
    g.sources["review"] = source("review", compares=[["a", "b"]])
    assert problems(g) == []
    assert g.neighbors("a") == before
    assert db.lineage(g, "a") == []
    assert [s.id for s in g.sources_for("b")] == ["review"]


def test_sources_point_to_known_works():
    g = graph([work("a", "x")], [concept("x")])
    g.sources["review"] = source("review", about=["nope"], compares=[["a", "a"]])
    assert ["unknown work" in p or "with itself" in p for p in problems(g)] == [True, True]


def test_a_source_about_an_influence_covers_both_works():
    g = load(DATA)
    assert [s.id for s in g.sources_for("metastaseis")] == ["wp-metastaseis", "wp-philips-pavilion"]


def test_a_paywalled_source_needs_a_quote_or_a_saved_copy():
    def found(quote=None, **fields):
        claim = Uses(concept="x", evidence="inferred", source="s", quote=quote)
        a = Work(id="a", name="a", medium="game", uses=[claim],
                 versions=[{"id": "original", "date": "2000"}])
        g = graph([a], [concept("x")])
        g.sources["s"] = source("s", **fields)
        return g.unquoted_paywalls()

    assert found(paywalled=True) == [("a", "s")]
    assert found(paywalled=True, quote="It loops.") == []
    assert found(paywalled=True, archived="https://web.archive.org/web/2020/x") == []
    assert found() == []


def test_quotes_are_short_and_sourced():
    with pytest.raises(ValidationError):
        Uses(concept="x", evidence="inferred", quote="It loops.")
    with pytest.raises(ValidationError):
        Uses(concept="x", evidence="reported", source="s", quote="x" * 301)


def test_plain_graph_draws_each_claim_as_one_line():
    g = load(DATA)
    plain = view.plain_graph(g)
    ids = [n["id"] for n in plain["nodes"]]
    assert len(ids) == len(set(ids)) == len(g.works) + len(g.concepts) + len(g.makers)
    assert all(line["from"] in ids and line["to"] in ids for line in plain["lines"])
    drawn = [(x["from"], x["to"]) for x in plain["lines"] if x["type"] == "influence"]
    assert len(drawn) == sum(len(w.influenced_by) for w in g.works.values())
    assert ("work-philips-pavilion", "work-metastaseis") in drawn
    assert ("work-monument-valley", "maker-m-c-escher") in drawn


def test_view_page_survives_awkward_names(tmp_path):
    g = graph([work("a", "c")], [concept("c")])
    g.works["a"].name = "</script><b>"
    view.build(g, tmp_path / "out" / "page.html")
    page = (tmp_path / "out" / "page.html").read_text(encoding="utf-8")
    assert "</script><b>" not in page
    data = page.split('id="data">')[1].split("</script>")[0]
    assert json.loads(data)["nodes"][0]["name"] == "</script><b>"


def test_code_can_only_show_a_fork():
    fork = Influence(work="a", kind="fork", evidence="code", source="s")
    with pytest.raises(ValidationError, match="for a fork"):
        Influence(work="a", evidence="code", source="s")
    with pytest.raises(ValidationError, match="for a fork"):
        Uses(concept="x", evidence="code", source="s")
    with pytest.raises(ValidationError, match="needs a source"):
        Influence(work="a", kind="fork", evidence="code")
    with pytest.raises(ValidationError, match="needs a work"):
        Influence(maker="m", kind="fork", evidence="reported", source="s")

    g = graph([work("a", "x", date="1990"), work("b", "x", influenced_by=[fork])], [concept("x")])
    assert "needs a source of kind 'code'" in problems(g)[0]  # "s" is a review
    g.sources["s"] = Source(id="s", title="s", url="s", kind="code")
    assert problems(g) == []


def test_nethack_is_a_fork_of_hack():
    rows = db.lineage(load(DATA), "nethack", Evidence.CODE)
    assert [(r[1], r[4], r[6]) for r in rows] == [("Hack", "fork", "code")]


def test_every_line_says_what_it_rests_on():
    plain = view.plain_graph(load(DATA))
    claims = {(x["from"], x["to"]): x.get("claims") for x in plain["lines"]}
    fork, = claims["work-nethack", "work-hack"]
    assert fork["evidence"] == "code" and "merged these" in fork["quote"]
    assert plain["sources"][fork["source"]]["kind"] == "code"
    dance, = claims["work-suite-by-chance", "concept-chance-determined-form"]
    assert dance["said_by"] == "Merce Cunningham"
    credit, = claims["work-nier", "maker-yoko-taro"]
    assert credit["evidence"] is None and credit["source"] == "wp-protagonist-of-nier"
    g = graph([work("a", "c", makers=[{"maker": "m"}])], [concept("c")], ["m"])
    made = next(x for x in view.plain_graph(g)["lines"] if x["type"] == "made")
    assert made["claims"] == []  # a credit with no source

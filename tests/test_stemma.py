import gzip
import json
import shutil
import sqlite3
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError

import pytest
from pydantic import ValidationError

from stemma import archive, cli, db, quotes, view
from stemma.cli import years
from stemma.graph import DataError, Graph, load, problems
from stemma.schema import Concept, Credit, Entity, Evidence, Influence, Maker, Medium, Origin, Review, Series, Source, Uses, Work

DATA = Path(__file__).parent.parent / "data"


def source(id, **fields):
    return Source(id=id, title=id, url=id, kind="review", **fields)


def concept(id, variant_of=None, added="2026-01-01"):
    return Concept(id=id, name=id, definition=id, added=added, variant_of=variant_of)


def says(evidence, said_by=None, source="s", **fields):
    """One source behind a claim, with a quote where the grade needs one."""
    if said_by:
        fields.setdefault("quote", "I did.")
        fields.setdefault("checked", "2026-01-01")
    return {"evidence": evidence, "said_by": said_by,
            "source": None if evidence == "inferred" else source, **fields}


GUESS = [says("inferred")]
REPORTED = [says("reported")]


def work(id, *concepts, date="2000", medium="game", **fields):
    uses = [c if isinstance(c, Uses) else Uses(concept=c, support=GUESS) for c in concepts]
    return Work(id=id, name=id, media=[medium], uses=uses,
                versions=[{"id": f"v{n}", "date": d} for n, d in enumerate(date.split())], **fields)


def graph(works, concepts, makers=()):
    return Graph({g.id: g for g in works}, {c.id: c for c in concepts}, {"s": source("s")},
                 {m: Maker(id=m, name=m) for m in makers})


def influence(target, **fields):
    return Influence(work=target, **{"support": REPORTED, **fields})


def test_influence_needs_a_source():
    with pytest.raises(ValidationError):
        influence("a", support=GUESS)
    with pytest.raises(ValidationError):
        influence("a", support=[says("reported", source=None)])
    with pytest.raises(ValidationError):
        influence("a", support=[])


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
    old = work("old", Uses(concept="x", support=GUESS, since="v1"), date="1990 2000",
               influenced_by=[influence("new", since="v1")])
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
    out = tmp_path / "stemma.db"
    db.build(seed, out)
    connection = sqlite3.connect(out)
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert connection.execute("SELECT count(*) FROM work").fetchone()[0] == len(seed.works)
    connection.close()


def test_lineage_is_transitive():
    parents = {row[1] for row in lineage(load(DATA), "dead-cells")}
    assert {"binding-of-isaac", "spelunky", "nethack", "hack"} <= parents


def test_other_media_leave_the_order_of_games_alone():
    games = [work("a", "fork", "jump", "run"), work("b", "fork", "jump"), work("c", "fork"),
             work("d", "swim")]
    films = [work(f"film-{n}", "cut", medium="film") for n in range(50)]
    concepts = [concept(c) for c in ("fork", "jump", "run", "swim", "cut")]

    def order(works):
        return [n[0] for n in graph(works, concepts).neighbors("a", "game")]

    assert order(games) == order(games + films) == ["b", "c", "d"]


def test_a_work_can_have_several_media():
    opera = work("opera", "x")
    opera.media = [Medium.THEATRE, Medium.MUSIC]
    g = graph([work("a", "x"), opera, work("c", "y")], [concept("x"), concept("y")])
    assert [n[0] for n in g.neighbors("a", "music")] == ["opera"]
    opera.media = [Medium.MUSIC, Medium.MUSIC]
    assert "medium twice" in problems(g)[0]


def test_the_most_specific_shared_concept_is_named():
    g = graph([work("a", "fork"), work("b", "fork"), work("c", "z")],
              [concept("choice"), concept("fork", "choice"), concept("z")])
    assert g.neighbors("a")[0][2] == {"fork"}


def test_works_in_different_media_can_be_neighbors():
    g = graph([work("a", "x"), work("b", "x", medium="film"), work("c", "y")],
              [concept("x"), concept("y")])
    assert [n[0] for n in g.neighbors("a")] == ["b", "c"]
    assert [n[0] for n in g.neighbors("a", "film")] == ["b"]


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


@pytest.mark.parametrize("date", ["1512/1508", "1990-13", "800 BCE", "1990-02-30", "2023-02-29", "-0000"])
def test_bad_dates_are_rejected(date):
    with pytest.raises(ValidationError):
        work("a", "x", date=date)


def test_dates_are_shown_as_years():
    assert [years(d) for d in ("1986-04-11/1986-04-18", "1953/1954", "-0799")] == [
        "1986", "1953-1954", "800 BCE"]


def test_leap_days_are_real_in_any_era():
    for date in ("2024-02-29", "0000-02-29", "-0004-02-29"):
        work("a", "x", date=date)


def test_seed_covers_every_medium():
    assert {m for w in load(DATA).works.values() if not w.stub for m in w.media} == set(Medium)


def credit(maker, concepts=None, support=REPORTED, **fields):
    return {"maker": maker, "concepts": concepts, "support": support, **fields}


def took(concept="x", support=REPORTED, **fields):
    return {"concept": concept, "support": support, **fields}


def lineage(g, work_id, weakest=Evidence.REPORTED):
    return [(w.id, i.target) for w, i in g.lineage(work_id, weakest)]


def test_a_sourced_link_stands_without_elements():
    a = work("a", "x", date="2001", influenced_by=[influence("b")])
    assert problems(graph([a, work("b", "y")], [concept("x"), concept("y")])) == []


def test_an_inferred_element_must_be_in_both_works():
    def found(a_uses, b_uses):
        a = work("a", a_uses, date="2001", influenced_by=[influence("b", elements=[took(support=GUESS)])])
        return problems(graph([a, work("b", b_uses)], [concept("x"), concept("y")]))

    assert found("x", "x") == []
    assert "own 'uses'" in found("y", "x")[0]
    assert "there too" in found("x", "y")[0]


def test_a_sourced_element_does_not_wait_for_the_origin_to_be_tagged():
    a = work("a", "x", date="2001", influenced_by=[influence("b", elements=[took()])])
    assert problems(graph([a, work("b", stub=True)], [concept("x")])) == []


def test_one_link_per_origin():
    a = work("a", "x", date="2001", influenced_by=[influence("b"), influence("b")])
    assert "twice" in problems(graph([a, work("b", "x")], [concept("x")]))[0]


def test_influence_has_exactly_one_target():
    link = {"support": REPORTED}
    for target in ({}, {"work": "a", "maker": "m"}, {"maker": "m", "kind": "adaptation"}):
        with pytest.raises(ValidationError):
            Influence(**link, **target)


def test_an_element_from_a_maker_must_be_in_an_earlier_work_of_theirs():
    def found(date):
        link = Influence(maker="m", support=REPORTED, elements=[took(support=GUESS)])
        b = work("b", "x", date=date, makers=[credit("m", ["x"])])
        return problems(graph([work("a", "x", date="2000", influenced_by=[link]), b],
                              [concept("x")], ["m"]))

    assert found("1990") == []
    assert "there too" in found("2010")[0]


def test_a_maker_ends_the_lineage():
    assert lineage(load(DATA), "monument-valley") == [("monument-valley", "m-c-escher")]


def test_credits_need_support_that_fits():
    def refused(support, **fields):
        with pytest.raises(ValidationError):
            Credit(**credit("m", support=support, **fields))

    refused([])
    refused(GUESS)
    refused([says("code")])
    refused([says("credits")], concepts=["x"])  # a list of names does not show who thought of it
    refused([says("maker", "other")])  # speaking about somebody else
    refused([says("team", "m")])  # speaking about themselves
    assert Credit(**credit("m", support=[says("credits")])).evidence == "credits"
    both = credit("m", ["x"], [says("credits"), says("reported")])
    assert Credit(**both).evidence == "reported"


def test_credit_must_match_what_the_work_uses():
    a = work("a", "x", makers=[credit("m", ["y"])])
    assert "not in 'uses'" in problems(graph([a], [concept("x"), concept("y")], ["m"]))[0]


def test_influence_only_reaches_the_maker_of_what_was_taken():
    old = work("old", "face", "battle", date="1997",
               makers=[credit("artist", ["face"]), credit("designer", ["battle"]), credit("crew")])
    new = work("new", "face", influenced_by=[influence("old", elements=[took("face")])])
    vague = work("vague", "face", influenced_by=[influence("old")])
    g = graph([old, new, vague], [concept("face"), concept("battle")],
              ["artist", "designer", "crew"])
    assert problems(g) == []
    assert [(r.work.id, r.took) for r in g.reach("artist")] == [("new", {"face": "reported"})]
    assert g.reach("designer") == g.reach("crew") == []


def test_a_sole_author_gets_links_that_do_not_say_what_was_taken():
    old = work("old", "x", date="1922", makers=[credit("author", "all")])
    g = graph([old, work("new", "x", influenced_by=[influence("old")])], [concept("x")], ["author"])
    assert [r.work.id for r in g.reach("author")] == ["new"]


def test_credit_covers_variants():
    old = work("old", "sword", makers=[credit("artist", ["weapon"])])
    g = graph([old], [concept("weapon"), concept("sword", "weapon")], ["artist"])
    assert g.made("artist", "old") == {"weapon", "sword"}


def test_first_hand_evidence_is_named_and_quoted():
    for fields in ({}, {"said_by": "m"}, {"quote": "I did."}):
        with pytest.raises(ValidationError):
            Uses(concept="x", support=[{"evidence": "maker", "source": "s", **fields}])
    with pytest.raises(ValidationError):
        Uses(concept="x", support=[says("reported", "m")])


def said(who, evidence, *credits):
    a = work("a", Uses(concept="x", support=[says(evidence, who)]), makers=credits)
    return problems(graph([a], [concept("x")], ["artist", "director", "studio"]))


def test_a_teammate_cannot_speak_as_the_maker_of_someone_elses_part():
    credits = [credit("artist", ["x"]), credit("director", led=True)]
    assert said("artist", "maker", *credits) == []
    assert "'team'" in said("director", "maker", *credits)[0]
    assert said("director", "team", *credits) == []


def test_a_lead_speaks_for_parts_nobody_is_credited_with():
    assert said("director", "maker", credit("director", led=True)) == []
    assert "'team'" in said("director", "maker", credit("director"))[0]


def test_a_studio_credit_does_not_say_who_it_was():
    assert "'team'" in said("artist", "maker", credit("studio", ["x"]), credit("artist"))[0]
    assert said("studio", "maker", credit("studio", ["x"]), credit("artist")) == []


def test_a_studio_speaks_for_itself_except_on_a_part_credited_to_someone():
    def found(*credits):
        a = work("a", Uses(concept="x", support=[says("maker", "studio")]), makers=credits)
        g = graph([a], [concept("x")], ["artist"])
        g.makers["studio"] = Maker(id="studio", name="Studio", studio=True)
        return problems(g)

    assert found(credit("studio"), credit("artist")) == []
    assert "'team'" in found(credit("studio"), credit("artist", ["x"]))[0]
    assert "'reported'" in found(credit("artist"))[0]  # a studio that isn't on the work


def test_only_a_lead_or_sole_author_speaks_for_the_whole_work():
    def found(maker, **fields):
        link = influence("b", support=[says("maker", "m")], **fields)
        a = work("a", "x", date="2001", makers=[maker], influenced_by=[link])
        return problems(graph([a, work("b", "x")], [concept("x")], ["m"]))

    assert "a lead" in found(credit("m"))[0]
    assert "a lead" in found(credit("m", ["x"]))[0]
    assert found(credit("m", led=True)) == found(credit("m", "all")) == []
    assert found(credit("m", ["x"]), elements=[took()]) == []  # it is about their part


def test_a_flat_team_can_share_the_lead():
    link = influence("b", support=[says("maker", "n")])
    team = work("a", "x", date="2001", makers=[credit("m", led=True), credit("n", led=True)],
                influenced_by=[link])
    g = graph([team, work("b", "x")], [concept("x")], ["m", "n"])
    assert problems(g) == []
    led = [x["led"] for x in view.plain_graph(g)["lines"] if x["type"] == "made"]
    assert led == ["shared the lead"] * 2


def test_someone_outside_the_work_is_only_reporting():
    assert "'reported'" in said("director", "team", credit("artist", ["x"]))[0]


def test_lineage_can_stop_at_a_grade():
    works = [work("a", "x", date="2002", makers=[credit("m", led=True)],
                  influenced_by=[influence("b", support=[says("maker", "m")])]),
             work("b", "x", date="2001", influenced_by=[influence("c")]),
             work("c", "x", date="2000")]
    g = graph(works, [concept("x")], ["m"])
    assert problems(g) == []
    assert lineage(g, "a") == [("a", "b"), ("b", "c")]
    assert lineage(g, "a", Evidence.MAKER) == [("a", "b")]


def test_the_best_source_sets_the_grade():
    claim = Uses(concept="x", support=[says("inferred"), *REPORTED * 5, says("team", "m")])
    assert claim.evidence == "team"
    # Saying what was taken also says that something was.
    assert influence("a", elements=[took(support=[says("maker", "m")])]).evidence == "maker"


def test_a_dispute_is_kept_and_does_not_decide():
    against = says("team", "m", disputes=True)
    claim = Uses(concept="x", support=[*REPORTED, against])
    assert claim.disputed and claim.evidence == "reported"
    with pytest.raises(ValidationError):
        Uses(concept="x", support=[against])

    old = work("old", "x", makers=[credit("n", ["x"], [*REPORTED, against]), credit("m")])
    new = work("new", "x", date="2001", influenced_by=[influence("old", elements=[took()])])
    g = graph([old, new], [concept("x")], ["m", "n"])
    assert problems(g) == []
    assert [r.disputed for r in g.reach("n")] == [True]


def test_a_traced_influence_is_as_weak_as_its_weakest_step():
    old = work("old", "x", makers=[credit("artist", ["x"])])
    taken = took(support=[says("maker", "m")])
    new = work("new", "x", date="2001", makers=[credit("m", led=True)],
               influenced_by=[influence("old", elements=[taken])])
    g = graph([old, new], [concept("x")], ["artist", "m"])
    assert problems(g) == []
    reach, = g.reach("artist")
    assert (reach.evidence, reach.took) == ("reported", {"x": "reported"})


def test_a_broad_idea_is_theirs_only_if_every_kind_is():
    def reached(*kinds):
        old = work("old", *kinds, makers=[credit("artist", ["sword"])])
        new = work("new", "weapon", date="2001",
                   influenced_by=[influence("old", elements=[took("weapon")])])
        g = graph([old, new], [concept("weapon"), concept("sword", "weapon"),
                               concept("hammer", "weapon")], ["artist"])
        assert problems(g) == []
        return [r.work.id for r in g.reach("artist")]

    assert reached("sword") == ["new"]
    assert reached("sword", "hammer") == []  # nobody can say which was meant


def test_an_idea_can_change_on_the_way():
    def found(origin, here):
        a = work("a", here, date="2001", influenced_by=[
            influence("b", elements=[took("sword", GUESS, became="hammer")])])
        return problems(graph([a, work("b", origin)], [concept("sword"), concept("hammer")]))

    assert found("sword", "hammer") == []
    assert "own 'uses'" in found("sword", "sword")[0]
    assert "'sword' there too" in found("hammer", "hammer")[0]
    with pytest.raises(ValidationError):
        influence("b", elements=[took("sword", became="sword")])


def test_a_stub_can_have_influences_and_sourced_concepts():
    linked = work("a", date="2001", stub=True, influenced_by=[influence("b")])
    g = graph([linked, work("b", "x")], [concept("x")])
    assert problems(g) == []
    assert lineage(g, "a") == [("a", "b")]
    assert "needs a source" in problems(graph([work("a", "x", stub=True)], [concept("x")]))[0]
    critic = Uses(concept="x", support=[says("inferred") | {"source": "s"}])
    g = graph([work("a", critic, stub=True), work("b", "x"), work("c", "y")],
              [concept("x"), concept("y")])
    assert problems(g) == [] and [r[0] for r in g.neighbors("b")] == ["c"]


def test_a_series_ends_the_trail():
    link = Influence(series="saga", support=REPORTED, elements=[took()])
    later = work("a", "x", date="2001", influenced_by=[link])
    g = graph([later], [concept("x")])
    assert "unknown series 'saga'" in problems(g)[0]
    g.series["saga"] = Series(id="saga", name="Saga")
    assert problems(g) == [] and lineage(g, "a") == [("a", "saga")]
    assert ("work-a", "series-saga") in {(x["from"], x["to"]) for x in view.plain_graph(g)["lines"]}
    connection = sqlite3.connect(":memory:")
    db.fill(connection, g)
    assert connection.execute("SELECT influence_series FROM influenced_by").fetchall() == [("saga",)]
    link.elements[0].support = Uses(concept="x", support=GUESS).support
    assert "cite a source" in problems(g)[0]  # no single work there can show it
    for wrong in ({"kind": "adaptation"}, {"work": "b"}, {"origin": {"since": "v0"}}):
        with pytest.raises(ValidationError):
            Influence(series="saga", support=REPORTED, **wrong)


def test_a_real_person_can_inspire_a_character():
    def drew(**fields):
        return Influence(**{"person": "jo", "support": REPORTED, **fields})
    shown = [{"entity": "rook", "support": GUESS}]
    g = graph([work("a", "x", depicts=shown, influenced_by=[drew(entity="rook")]),
               work("b", "x", date="2001", influenced_by=[influence("a")])], [concept("x")], ["jo-1"])
    g.entities["rook"] = Entity(id="rook", name="Rook", kind="character")
    assert "unknown person 'jo'" in problems(g)[0]
    g.entities["jo"] = Entity(id="jo", name="Jo", kind="character")
    assert "not a real person" in problems(g)[0]
    g.entities["jo"] = Entity(id="jo", name="Jo", kind="person", maker="jo-2")
    assert "unknown maker 'jo-2'" in problems(g)[0]

    g.entities["jo"] = Entity(id="jo", name="JO-1", kind="person")
    assert problems(g) == [] and lineage(g, "b") == [("b", "a"), ("a", "jo")]
    assert g.namesakes() == [["jo-1", "jo (person)"]]
    g.entities["jo"].maker = "jo-1"
    assert problems(g) == [] and g.namesakes() == []
    assert g.reach("jo-1") == []  # it drew on them, not on anything they made

    page = view.plain_graph(g)
    assert ("work-a", "entity-jo", "entity-rook") in {(x["from"], x["to"], x.get("about")) for x in page["lines"]}
    assert next(n for n in page["nodes"] if n["id"] == "entity-jo")["maker"] == "maker-jo-1"
    connection = sqlite3.connect(":memory:")
    db.fill(connection, g)
    assert connection.execute("SELECT entity, influence_person, entity.maker FROM influenced_by JOIN entity "
                              "ON entity.id = influence_person").fetchall() == [("rook", "jo", "jo-1")]

    for wrong in ({"kind": "adaptation"}, {"work": "b"}, {"entity": "jo"}, {"origin": {"since": "v0"}}):
        with pytest.raises(ValidationError):
            drew(**wrong)
    with pytest.raises(ValidationError):
        Entity(id="rook", name="Rook", kind="character", maker="jo-1")
    guess = drew(elements=[took()])
    guess.elements[0].support = Uses(concept="x", support=GUESS).support
    g.works["b"].influenced_by = [guess]
    assert "cite a source" in problems(g)[0]


def test_a_cancelled_work_is_dated_by_when_it_was_made():
    def cancelled(**fields):
        return Work(id="lost", name="lost", media=["game"], stub=True, **fields)
    never = {"support": REPORTED}
    lost = cancelled(unreleased=never, created="2007/2013")
    g = graph([lost, work("a", "x", date="2016", influenced_by=[influence("lost")])], [concept("x")])
    assert problems(g) == [] and lineage(g, "a") == [("a", "lost")]
    node = next(n for n in view.plain_graph(g)["nodes"] if n["name"] == "lost")
    assert node["when"] == [2007, 2013] and node["unreleased"]["support"]
    connection = sqlite3.connect(":memory:")
    db.fill(connection, g)
    assert connection.execute("SELECT date FROM work WHERE unreleased").fetchall() == [("2007/2013",)]
    early = work("b", "x", date="2001", influenced_by=[influence("lost")])
    assert "later" in problems(graph([lost, early], [concept("x")]))[0]
    for wrong in ({}, {"unreleased": never}, {"unreleased": {"support": GUESS}, "created": "2007"},
                  {"unreleased": never, "created": "2007", "versions": [{"id": "v", "date": "2013"}]}):
        with pytest.raises(ValidationError):
            cancelled(**wrong)


def test_concepts_added_later_are_listed_until_somebody_looks():
    concepts = [concept("x"), concept("old"), concept("new", added="2026-03-01")]
    g = graph([work("never", "x"), work("before", "x", considered="2026-02-01"),
               work("has-it", "x", "new", considered="2026-02-01"),
               work("since", "x", considered="2026-03-01"), work("stub", stub=True)], concepts)
    assert {w: g.unconsidered(w) for w in g.works} == {
        "never": ["old", "new"], "before": ["new"], "has-it": [], "since": [], "stub": []}


def test_an_empty_search_is_stored_and_shown_as_one():
    g = graph([work("a", "x", date="2000 2001", nothing_found=[
        {"name": "Rook", "searched": "2027-01-05"}, {"name": "Vex", "searched": "2027-01-05"},
        {"name": "Rook", "searched": "2027-01-06", "version": "v1"}]), work("b", "x")],
        [concept("x")])
    assert problems(g) == []
    shown = {n["name"]: n["nothingFound"] for n in view.plain_graph(g)["nodes"] if n["kind"] == "work"}
    assert shown == {"b": [], "a": [
        {"searched": "2027-01-05", "version": None, "names": ["Rook", "Vex"]},
        {"searched": "2027-01-06", "version": "2001", "names": ["Rook"]}]}
    con = sqlite3.connect(":memory:")
    db.fill(con, g)
    assert con.execute("SELECT * FROM nothing_found").fetchall() == [
        ("a", "Rook", "2027-01-05", None), ("a", "Vex", "2027-01-05", None),
        ("a", "Rook", "2027-01-06", "v1")]


@pytest.mark.parametrize("searches, problem", [
    ([("Rook", "v9")], "unknown version 'v9'"),
    ([("Vex", None), ("vex ", None)], "twice"),
    ([("rook", None)], "has an influence"),
    ([("Rook", "v1")], "has an influence"),
    ([("Rook", "v0")], None),  # a search about another version can still have been empty
])
def test_an_empty_search_has_to_fit_the_work(searches, problem):
    a = work("a", "x", date="2000 2001",
             depicts=[{"entity": "rook", "support": REPORTED}],
             influenced_by=[influence("b", entity="rook", since="v1")],
             nothing_found=[{"name": n, "searched": "2027-01-05", "version": v} for n, v in searches])
    g = graph([a, work("b", "x", date="1990")], [concept("x")])
    g.entities["rook"] = Entity(id="rook", name="Rook", kind="character")
    found = problems(g)
    assert len(found) == bool(problem) and (not problem or problem in found[0])


def test_lineage_does_not_run_forward_in_time():
    b = work("b", "x", date="1990 2010", influenced_by=[influence("c", since="v1")])
    c = work("c", "x", date="2005")
    works = [work("early", "x", date="2000", influenced_by=[influence("b")]),
             work("late", "x", date="2015", influenced_by=[influence("b"), influence("early")]), b, c]
    g = graph(works, [concept("x")])
    assert problems(g) == []
    assert lineage(g, "early") == [("early", "b")]
    assert lineage(g, "b") == [("b", "c")]
    # Reached by two paths, b shows what the later one could have seen.
    assert ("b", "c") in lineage(g, "late")
    b.influenced_by[0].since = None  # nobody says which version, but c is still too late
    assert problems(g) == [] and lineage(g, "early") == [("early", "b")]


def test_a_version_only_passes_on_what_it_had():
    guess = [took(support=GUESS)]
    added = Uses(concept="x", support=GUESS, since="v1")

    def found(a, b):
        return problems(graph([a, b], [concept("x"), concept("y")], ["m"]))

    a = work("a", "x", date="2000", influenced_by=[influence("b", elements=guess)])
    assert "by the time" in found(a, work("b", "y", added, date="1990 2010"))[0]
    assert found(a, work("b", "y", added, date="1990 1995")) == []
    # The concept arrived here after the version that is said to have taken it.
    a = work("a", "y", added, date="2000 2010",
             influenced_by=[influence("b", since="v0", elements=guess)])
    assert "only came in after" in found(a, work("b", "x", date="1990"))[0]
    # The same holds when the origin is a person.
    link = Influence(maker="m", support=REPORTED, since="v0", elements=guess)
    a = work("a", "x", date="2000 2010", influenced_by=[link])
    assert "by the time" in found(a, work("b", "x", date="2005", makers=[credit("m", ["x"])]))[0]


def test_one_thing_is_said_once():
    twice = work("a", "x", date="2001", influenced_by=[influence("b", elements=[took(), took()])])
    assert "takes 'x' from 'b' twice" in problems(graph([twice, work("b", "x")], [concept("x")]))[0]
    shared = work("a", "x", makers=[credit("m", "all"), credit("n")])
    assert "sole author" in problems(graph([shared], [concept("x")], ["m", "n"]))[0]


@pytest.mark.parametrize("name, text, message", [
    ("a.yaml", "id: a\nid: b\n", "appears twice"),
    ("wrong.yaml", (DATA / "works/hades.yaml").read_text(encoding="utf-8"), "with the id 'wrong'"),
    ("a.yml", "id: a\n", ".yaml files only"),
])
def test_file_mistakes_are_caught(tmp_path, name, text, message):
    shutil.copytree(DATA, tmp_path / "data")
    (tmp_path / "data/works" / name).write_text(text, encoding="utf-8")
    with pytest.raises(DataError, match=message):
        load(tmp_path / "data")


def test_encyclopedias_are_listed_until_the_original_is_cited():
    def found(*support):
        g = graph([work("a", Uses(concept="x", support=support))], [concept("x")])
        g.sources["wp"] = Source(id="wp", title="wp", url="wp", kind="encyclopedia")
        return g.untraced()

    wiki = says("reported", source="wp")
    assert found(wiki) == {"wp": 1}
    assert found(wiki, says("reported")) == {}
    assert found(says("reported", secondhand=True)) == {"s": 1}


def test_a_critic_can_support_a_concept_but_not_an_influence():
    review = [{"evidence": "inferred", "source": "review"}]
    assert Uses(concept="x", support=review).evidence == "inferred"
    with pytest.raises(ValidationError):
        influence("a", support=review)


def test_an_empty_comparison_is_kept_but_changes_nothing():
    g = graph([work("a", "x"), work("b", "y"), work("c", "x")], [concept("x"), concept("y")])
    before = g.neighbors("a")
    g.sources["review"] = source("review", compares=[["a", "b"]])
    assert problems(g) == []
    assert g.neighbors("a") == before
    assert lineage(g, "a") == []
    assert [s.id for s in g.sources_for("b")] == ["review"]


def test_sources_point_to_known_works():
    g = graph([work("a", "x")], [concept("x")])
    g.sources["review"] = source("review", about=["nope"], compares=[["a", "a"]])
    assert ["unknown work" in p or "with itself" in p for p in problems(g)] == [True, True]


def test_a_source_about_an_influence_covers_both_works():
    g = load(DATA)
    for work_id in ("rogue-legacy", "dark-souls"):
        assert "psls-rogue-legacy" in [s.id for s in g.sources_for(work_id)]


def test_a_paywalled_source_needs_a_quote_or_a_saved_copy():
    def found(quote=None, **fields):
        claim = Uses(concept="x", support=[{"evidence": "inferred", "source": "s", "quote": quote}])
        g = graph([work("a", claim)], [concept("x")])
        g.sources["s"] = source("s", **fields)
        return g.unquoted_paywalls()

    assert found(paywalled=True) == [("a", "s")]
    assert found(paywalled=True, quote="It loops.") == []
    assert found(paywalled=True, archived="https://web.archive.org/web/2020/x") == []
    assert found() == []


def test_quotes_are_short_and_sourced():
    for bad in ({"evidence": "inferred", "quote": "It loops."}, says("reported", quote="x" * 501),
                says("reported", translation="It loops.")):
        with pytest.raises(ValidationError):
            Uses(concept="x", support=[bad])


def test_plain_graph_draws_each_claim_as_one_line():
    g = load(DATA)
    plain = view.plain_graph(g)
    ids = [n["id"] for n in plain["nodes"]]
    assert len(ids) == len(set(ids)) == (
        len(g.works) + len(g.concepts) + len(g.makers) + len(g.entities) + len(g.series)
        + sum(bool(w.crew) for w in g.works.values()))
    assert all(line["from"] in ids and line["to"] in ids for line in plain["lines"])
    drawn = [(x["from"], x["to"]) for x in plain["lines"] if x["type"] == "influence"]
    assert len(drawn) == sum(len(w.influenced_by) for w in g.works.values())
    assert ("work-philips-pavilion", "work-metastaseis") in drawn
    assert ("work-monument-valley", "maker-m-c-escher") in drawn


def test_works_carry_the_years_the_timeline_places_them_by():
    g = graph([work("a", "c", date="1953-11/1954-02"), work("b", "c", date="-0799"),
               work("c", "c", date="2014", created="1998")], [concept("c")])
    when = {n["name"]: n["when"] for n in view.plain_graph(g)["nodes"] if n["kind"] == "work"}
    assert list(when.values()) == [[1953, 1954], [-799, -799], [1998, 1998]]


def test_view_page_survives_awkward_names(tmp_path):
    g = graph([work("a", "c")], [concept("c")])
    g.works["a"].name = "</script><b>"
    view.build(g, tmp_path / "out" / "page.html")
    page = (tmp_path / "out" / "page.html").read_text(encoding="utf-8")
    assert "</script><b>" not in page
    data = page.split('id="data">')[1].split("</script>")[0]
    assert json.loads(data)["nodes"][0]["name"] == "</script><b>"


def test_code_can_only_show_a_fork():
    code = [says("code")]
    fork = influence("a", kind="fork", support=code)
    with pytest.raises(ValidationError, match="for a fork"):
        influence("a", support=code)
    with pytest.raises(ValidationError, match="for a fork"):
        Uses(concept="x", support=code)
    with pytest.raises(ValidationError, match="needs a source"):
        influence("a", kind="fork", support=[says("code", source=None)])
    with pytest.raises(ValidationError, match="needs a work"):
        Influence(maker="m", kind="fork", support=REPORTED)

    g = graph([work("a", "x", date="1990"), work("b", "x", influenced_by=[fork])], [concept("x")])
    assert "needs a source of kind 'code'" in problems(g)[0]  # "s" is a review
    g.sources["s"] = Source(id="s", title="s", url="s", kind="code")
    assert problems(g) == []


def test_nethack_is_a_fork_of_hack():
    assert lineage(load(DATA), "nethack", Evidence.CODE) == [("nethack", "hack")]


def test_every_line_says_what_it_rests_on():
    plain = view.plain_graph(load(DATA))
    claims = {(x["from"], x["to"]): x.get("claims") for x in plain["lines"]}
    fork, = claims["work-nethack", "work-hack"]
    assert fork["evidence"] == "code"
    assert [s["evidence"] for s in fork["support"]] == ["code", "code", "maker"]
    assert "merged these" in fork["support"][2]["quote"]
    assert plain["sources"][fork["support"][0]["source"]]["kind"] == "code"
    dance, = claims["work-suite-by-chance", "concept-chance-determined-form"]
    assert dance["support"][0]["said_by"] == "Merce Cunningham"
    led, = [x for x in plain["lines"] if (x["from"], x["to"]) == ("work-nier", "maker-yoko-taro")]
    assert led["led"] == "led the work" and led["claims"][0]["evidence"] == "reported"


def test_makers_who_share_a_name_stay_apart():
    said = [work(w, "c", makers=[{"maker": m, "support": [says("maker", m)]}])
            for w, m in (("a", "smith-1"), ("b", "smith-2"))]
    g = graph(said, [concept("c")], ["smith-1", "smith-2", "jones"])
    assert g.namesakes() == []
    g.makers["smith-1"].name, g.makers["smith-2"].name = "Jo Smith", "jo  smith"
    assert g.namesakes() == [["smith-1", "smith-2"]]
    made = [x for x in view.plain_graph(g)["lines"] if x["type"] == "made"]
    assert [x["claims"][0]["support"][0]["speaker"] for x in made] == [x["to"] for x in made]


def test_a_crew_is_one_node_and_its_names_are_not_people():
    listed = {"names": ["Jo Smith", "Al Jones"], "support": [says("credits")]}
    games = [work(w, "c", crew=[listed, {**listed, "names": ["Jo Smith"], "role": "art"}])
             for w in "ab"]
    g = graph(games, [concept("c")])
    assert problems(g) == [] and g.namesakes() == []
    plain = view.plain_graph(g)
    crews = [n for n in plain["nodes"] if n.get("crew")]
    assert [(n["id"], n["name"]) for n in crews] == [("crew-a", "Crew of 2"), ("crew-b", "Crew of 2")]
    assert not any({x["from"], x["to"]} == {"work-a", "work-b"} for x in plain["lines"])

    connection = sqlite3.connect(":memory:")
    db.fill(connection, g)
    named = "SELECT DISTINCT work FROM crew JOIN crew_name ON crew = claim WHERE name = 'Jo Smith'"
    assert connection.execute(named).fetchall() == [("a",), ("b",)]
    assert connection.execute("SELECT count(*) FROM maker").fetchone() == (0,)


def test_a_crew_needs_a_source_and_rules_out_a_sole_author():
    for grade in (GUESS, [says("maker", "m")]):
        with pytest.raises(ValidationError):
            work("a", crew=[{"names": ["Jo"], "support": grade}])
    g = graph([work("a", "c", crew=[{"names": ["Jo"], "support": [says("credits")]}],
                    makers=[{"maker": "m", "concepts": "all", "support": REPORTED}])],
              [concept("c")], ["m"])
    assert "sole author" in problems(g)[0]


def test_a_release_is_a_link_but_not_an_influence():
    album = {"kind": "release", "support": REPORTED}
    g = graph([work("film", "c", date="1990", makers=[
                   {"maker": "m", "concepts": "all", "support": REPORTED}]),
               work("ost", date="1989", stub=True, influenced_by=[influence("film", **album)])],
              [concept("c")], ["m"])
    assert problems(g) == []  # a soundtrack can come out first
    assert g.lineage("ost") == [] and g.reach("m") == []
    with pytest.raises(ValidationError, match="no ideas"):
        influence("film", **album, elements=[{"concept": "c", "support": GUESS}])


def test_parts_link_to_parts():
    def ost(*pairs):
        links = [{"part": p, "became": b, "support": REPORTED} for p, b in pairs]
        return graph([work("one", stub=True, parts=[{"id": "x", "name": "Theme"}]),
                      work("two", date="2001", stub=True, parts=[{"id": "y", "name": "New theme"}],
                           influenced_by=[influence("one", kind="quotation", parts=links)])], [])
    g = ost(("x", "y"))
    assert problems(g) == []
    line, = [x for x in view.plain_graph(g)["lines"] if x["type"] == "influence"]
    assert (line["parts"][0]["part"], line["parts"][0]["became"]) == ("x", "y")
    connection = sqlite3.connect(":memory:")
    db.fill(connection, g)
    assert connection.execute("SELECT origin, part, work, became FROM influence_part").fetchall() \
        == [("one", "x", "two", "y")]
    assert "'one' has no part 'y'" in problems(ost(("y", None)))[0]
    assert "'two' has no part 'x'" in problems(ost(("x", "x")))[0]
    assert "twice" in problems(ost(("x", "y"), ("x", "y")))[0]
    with pytest.raises(ValidationError, match="no parts"):
        Influence(maker="m", support=REPORTED, parts=[{"part": "x", "support": REPORTED}])


def test_each_work_has_its_own_version_of_an_entity():
    def shows(text):
        return {"entity": "hero", "description": text, "support": GUESS}
    g = graph([work("a", stub=True, depicts=[shows("jumps")]),
               work("b", stub=True, depicts=[shows("sprints")])], [])
    assert "unknown entity 'hero'" in problems(g)[0]
    g.entities["hero"] = Entity(id="hero", name="Hero", kind="character")
    assert problems(g) == [] and g.lineage("b") == []
    lines = view.plain_graph(g)["lines"]
    assert [(x["from"], x["to"], x["detail"]) for x in lines] == [
        ("work-a", "entity-hero", "jumps"), ("work-b", "entity-hero", "sprints")]
    connection = sqlite3.connect(":memory:")
    db.fill(connection, g)
    assert connection.execute("SELECT work, description FROM depicts").fetchall() \
        == [("a", "jumps"), ("b", "sprints")]
    g.works["a"].depicts *= 2
    assert "twice" in problems(g)[0]


def test_an_archival_release_counts_from_when_it_was_made():
    def albums(created=None, track=None):
        link = influence("old", kind="quotation", parts=[{"part": "x", "support": REPORTED}])
        return graph([work("old", date="2014", created=created, stub=True,
                           parts=[{"id": "x", "name": "Theme", "created": track}]),
                      work("new", date="2004", stub=True, influenced_by=[link])], [])
    assert "is later" in problems(albums())[0]
    assert "is later" in problems(albums("1998", track="2013"))[0]  # a new bonus track
    for g in (albums("1998"), albums(track="1998")):
        assert problems(g) == []
        assert [w.id for w, _ in g.lineage("new")] == ["new"]
    assert "created after" in problems(albums("2020"))[0]


def test_versions_of_an_entity_keep_their_own_concepts():
    silent = {"concept": "c", "support": GUESS}

    def jak(**fields):
        return [{"entity": "jak", "support": GUESS, **fields}]
    one = work("one", depicts=jak(uses=[silent]))
    two = work("two", stub=True, depicts=jak(lacks=[silent]))
    g = graph([one, two], [concept("c"), concept("d")])
    g.entities["jak"] = Entity(id="jak", name="Jak", kind="character")
    assert problems(g) == []
    assert (g.concepts_of("one"), g.concepts_of("two")) == ({"c"}, set())
    line, = [x for x in view.plain_graph(g)["lines"] if x["type"] == "uses"]
    assert (line["from"], line["through"]) == ("work-one", ["entity-jak"])
    connection = sqlite3.connect(":memory:")
    db.fill(connection, g)
    has, lacks = (connection.execute(
        f"SELECT d.work, x.concept FROM {t} x JOIN depicts d ON d.claim = x.depicts").fetchall()
        for t in ("uses", "lacks"))
    assert (has, lacks) == ([("one", "c")], [("two", "c")])

    two.depicts[0].lacks[0].concept = "d"
    assert "no other work's version has it" in problems(g)[0]
    one.uses.append(Uses(**silent))
    assert "already has 'c'" in problems(g)[0]


def test_a_first_hand_quote_counts_once_it_is_checked():
    use = Uses(concept="c", support=[says("maker", "m", checked=None)])
    assert use.evidence == "reported"
    g = graph([work("a", use, makers=[{"maker": "m", "led": True, "support": REPORTED}])],
              [concept("c")], ["m"])
    assert problems(g) == [] and g.unchecked() == {"s": 1}
    use.support[0].checked = "2026-01-01"
    assert use.evidence == "maker" and g.unchecked() == {}
    with pytest.raises(ValidationError, match="there is none"):
        Uses(concept="c", support=[says("reported", checked="2026-01-01")])


def test_quotes_are_matched_to_the_page_word_for_word(tmp_path):
    def found(quote, page):
        g = graph([work("a", Uses(concept="c", support=[says("reported", quote=quote)]))],
                  [concept("c")])
        (tmp_path / "page").write_text(page, encoding="utf-8")
        return quotes.match(g, "s", tmp_path / "page")[0][1:]
    page = "<p>It’s <a href='x'>a big\n game</a>, he said.</p><script>It was small</script>"
    assert found("It's a big game", page)[0]
    assert found("It's a great game", page) == (False, "It's a big game, ")
    assert not found("It was small", page)[0]
    assert found("an adventurer", "an adven-\nturer")[0]  # split at the end of a line


def test_only_an_outside_claim_needs_a_second_independent_source():
    def lone(*support, **sources):
        g = graph([], [concept("c")])
        g.sources |= {id: source(id, **fields) for id, fields in sources.items()}
        return g.lone_source(Uses(concept="c", support=support))
    critic, report = says("inferred") | {"source": "s"}, says("reported", source="t")
    assert lone(critic) == "s"
    assert lone(critic, report, t={}) is None
    assert lone(says("maker", "m")) is None and lone(says("maker", "m", checked=None)) is None
    assert lone(*GUESS) is None  # there is no source at all, which is listed by itself
    # None of these is somebody else agreeing.
    s = says("reported")
    assert lone(s, report | {"secondhand": True}, t={}) == "s"
    assert lone(s, report | {"disputes": True}, t={}) == "s"
    assert lone(s | {"source": "u"}, report, t={"author": "A"}, u={"author": "A"}) == "u"


def test_a_link_can_rest_on_what_its_elements_cite():
    g = graph([], [concept("x")])
    g.sources["t"] = source("t")
    assert g.lone_source(influence("a")) == "s"
    assert g.lone_source(influence("a", elements=[took(support=[says("inferred") | {"source": "t"}])])) == "s"
    assert g.lone_source(influence("a", elements=[took(support=[says("reported", source="t")])])) is None
    assert g.lone_source(influence("a", elements=[took(support=[says("maker", "m")])])) is None


COPY = "https://web.archive.org/web/{}/s".format


@pytest.fixture
def wayback(monkeypatch, capsys):
    """A made-up Wayback Machine: one source with one quote, and copies 1 to 3 of it."""
    g = graph([work("a", Uses(concept="c", support=[says("reported", quote="big game")]))],
              [concept("c")])
    pages = {"1": b"please log in", "2": b"a big game", "3": b"a big game"}
    requests = []

    def fetch(url, data=None, headers=None, retry=True):
        requests.append(url)
        if "/save" in url:
            if "good" not in headers["Authorization"]:
                raise HTTPError(url, 401, "UNAUTHORIZED", None, None)
            done = {"status": "success", "timestamp": "3", "original_url": "s"}
            return json.dumps(done if "/status/" in url else {"job_id": "j"}).encode()
        page = pages[url.split("/web/")[1].split("id_")[0]]
        if isinstance(page, Exception):
            raise page
        return page
    monkeypatch.setattr(archive, "fetch", fetch)

    def run(*copies, key="", memory=None):
        requests.clear()
        monkeypatch.setattr(archive, "existing", lambda _: list(copies))
        monkeypatch.setenv("WAYBACK_KEY", key)
        archive.run(g, memory)
        return capsys.readouterr().out
    run.graph, run.pages, run.requests = g, pages, requests
    return run


def test_a_copy_is_only_confirmed_if_it_shows_the_quotes(wayback):
    g = wayback.graph
    assert f"confirmed {COPY(2)}" in wayback(COPY(1), COPY(2))
    assert "confirmed" not in wayback(COPY(1))
    assert f"confirmed {COPY(3)}" in wayback(COPY(1), key="a:good")
    # A recorded copy is tried first, and once its quotes are checked it is left alone.
    g.sources["s"].archived = COPY(2)
    assert f"confirmed {COPY(2)}" in wayback(COPY(3))
    g.works["a"].uses[0].support[0].checked = "2026-01-01"
    assert wayback(COPY(3)) == ""


def test_a_settled_source_is_repeated_without_asking_again(wayback, tmp_path):
    memory = tmp_path / "build" / "memory.json"
    first = wayback(COPY(2), memory=memory)
    assert wayback(COPY(2), memory=memory) == first and not wayback.requests
    # A change to the quotes makes it a new question.
    wayback.graph.works["a"].uses[0].support[0].quote = "a big"
    wayback(COPY(2), memory=memory)
    assert wayback.requests


def test_a_source_without_a_copy_waits_for_a_key_or_a_week(wayback, tmp_path):
    memory = tmp_path / "memory.json"
    assert "no copy that will do" in wayback(COPY(1), memory=memory)
    wayback(COPY(1), memory=memory)
    assert not wayback.requests
    # A key that works goes straight to a new copy, and its result is then kept too.
    assert f"confirmed {COPY(3)}" in wayback(COPY(1), key="a:good", memory=memory)
    assert not any("/web/1" in url for url in wayback.requests)
    wayback(COPY(1), key="a:good", memory=memory)
    assert not wayback.requests
    past = json.loads(memory.read_text())
    past["s"] |= {"state": "missing", "day": "2026-01-01"}
    memory.write_text(json.dumps(past))
    assert f"confirmed {COPY(2)}" in wayback(COPY(2), memory=memory)


def test_no_answer_is_not_taken_for_no_copy(wayback, tmp_path):
    wayback.pages["1"] = archive.Unanswered("no answer")
    memory = tmp_path / "memory.json"
    out = wayback(COPY(1), key="a:good", memory=memory)
    assert "1 left for the next run" in out and "no copy that will do" not in out
    assert not memory.exists() and not any("/save" in url for url in wayback.requests)


@pytest.mark.parametrize("trouble", [archive.Unanswered("no answer"), HTTPError("s", 404, "NOT FOUND", None, None)])
def test_a_new_copy_that_was_not_seen_finished_is_looked_for_first(wayback, tmp_path, trouble):
    memory = tmp_path / "memory.json"
    wayback.pages["3"] = trouble
    assert "1 left for the next run" in wayback(COPY(1), key="a:good", memory=memory)
    wayback.pages["3"] = b"a big game"
    assert f"confirmed {COPY(3)}" in wayback(COPY(3), key="a:good", memory=memory)
    assert not any("/save" in url for url in wayback.requests)


def test_a_refused_key_is_tried_once(wayback):
    wayback.graph.sources["t"] = source("t")
    out = wayback(key="a:bad")
    assert out.count("WAYBACK_KEY was refused") == 1 and len(wayback.requests) == 1
    for key, wrong in {"half": "no colon", "a: b": "a space", "a:b:c": "more than one", "a:": "empty"}.items():
        out = wayback(key=key)
        assert wrong in out and key not in out.split() and not wayback.requests


def test_a_host_that_does_not_answer_is_given_up_on(monkeypatch):
    clock, asked = [1000.0], []
    monkeypatch.setattr(archive.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(archive.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(archive, "asked", {})
    monkeypatch.setattr(archive, "lost", Counter())

    def refuse(request, timeout):
        asked.append(request.full_url)
        raise ConnectionRefusedError
    monkeypatch.setattr(archive, "urlopen", refuse)
    for _ in range(20):
        with pytest.raises(archive.Unanswered):
            archive.fetch(COPY(1))
    assert clock[0] - 1000 < 2 * archive.PATIENCE and len(asked) < 12

    def missing(request, timeout):
        asked.append(request.full_url)
        raise HTTPError(request.full_url, 404, "NOT FOUND", None, None)
    monkeypatch.setattr(archive, "urlopen", missing)
    asked.clear()
    with pytest.raises(HTTPError):  # an answer, so there is no point in asking again
        archive.fetch("https://archive.org/x")
    assert len(asked) == 1


def test_a_copy_saved_compressed_can_be_read():
    assert archive.unpack(gzip.compress(b"a big game")) == b"a big game"
    with pytest.raises(ValueError):
        archive.unpack(gzip.compress(b"a big game")[:-9])
    zstd = pytest.importorskip("compression.zstd")  # Python 3.14
    assert archive.unpack(zstd.compress(b"a big game")) == b"a big game"


def arena(**fields):
    """A made-up live service game: renamed once, and led by one person after another."""
    return Work(**{
        "id": "arena", "name": "Arena", "media": ["game"],
        "versions": [{"id": "launch", "date": "2016"},
                     {"id": "season-9", "name": "Season 9", "date": "2021"},
                     {"id": "two-season-1", "name": "Season 1", "known_as": "Arena 2", "date": "2022",
                      "support": REPORTED},
                     {"id": "three-season-1", "name": "Season 1", "date": "2026"}],
        "makers": [credit("ann", role="director", led=True, until="season-9"),
                   credit("bob", role="designer", until="season-9"),
                   credit("bob", role="director", led=True, since="season-9")],
        "uses": [Uses(concept="six", support=GUESS, until="season-9"),
                 Uses(concept="five", support=GUESS, since="two-season-1")],
        "depicts": [{"entity": "rook", "since": "three-season-1", "support": GUESS,
                     "uses": [Uses(concept="rifle", support=GUESS)]}],
        "influenced_by": [influence("old", entity="rook")]} | fields)


def live(game, *others):
    return Graph({w.id: w for w in [game, work("old", "rifle", date="2001"), *others]},
                 {c: concept(c) for c in ("six", "five", "rifle")}, {"s": source("s")},
                 {m: Maker(id=m, name=m) for m in ("ann", "bob")},
                 {"rook": Entity(id="rook", name="Rook", kind="character")})


def test_what_belongs_to_a_character_starts_with_it():
    game = arena()
    assert problems(live(game)) == []
    assert game.depicts[0].uses[0].since == game.influenced_by[0].since == "three-season-1"
    # A work from 2023 drew from the game before the character was in it.
    later = work("later", "five", date="2023", influenced_by=[influence("arena")])
    assert lineage(live(game, later), "later") == [("later", "arena")]
    later = work("later", "five", date="2027", influenced_by=[influence("arena")])
    assert ("arena", "old") in lineage(live(game, later), "later")
    early = arena(influenced_by=[influence("old", entity="rook", since="launch")])
    assert "outside the versions that 'rook' is in" in problems(live(early))[0]
    assert "not in 'depicts'" in problems(live(arena(depicts=[])))[0]


def test_a_dropped_idea_can_still_be_drawn_from_and_come_back():
    later = work("later", "six", date="2024", influenced_by=[
        influence("arena", elements=[took("six", GUESS)])])
    assert problems(live(arena(), later)) == []
    six = [Uses(concept="six", support=GUESS, until="season-9"),
           Uses(concept="six", support=GUESS, since="three-season-1")]
    assert problems(live(arena(uses=six))) == []
    six[1].since = "season-9"
    assert problems(live(arena(uses=six))) == ["work arena: uses 'six' twice"]


def test_versions_a_claim_names_have_to_exist_in_order():
    bad = Uses(concept="six", support=GUESS, since="two-season-1", until="launch")
    assert problems(live(arena(uses=[bad]))) == [
        "work arena: 'launch' comes before 'two-season-1'"]
    who = [credit("ann", until="season-99")]
    assert problems(live(arena(makers=who))) == ["work arena: unknown version 'season-99'"]


@pytest.mark.parametrize("who, evidence, since, problem", [
    ("ann", "maker", "launch", None),
    ("ann", "maker", None, None),  # nobody says when, so anyone who ever led can speak
    ("ann", "maker", "season-9", None),  # the handover belongs to both
    ("bob", "maker", "season-9", None),
    ("bob", "maker", "launch", "so the evidence is 'team'"),
    ("bob", "team", "launch", None),
    ("ann", "team", "two-season-1", "so the evidence is 'reported'"),
])
def test_a_lead_speaks_for_what_came_in_while_they_led(who, evidence, since, problem):
    found = problems(live(arena(uses=[
        Uses(concept="six", support=[says(evidence, who)], since=since)])))
    assert found == [] if problem is None else problem in found[0]


def test_nobody_is_credited_with_what_came_after_them():
    found = problems(live(arena(makers=[credit("ann", ["five"], until="season-9")])))
    assert found == ["work arena: credits 'ann' with 'five', which came in after they left"]


def test_a_version_can_have_names_and_a_source():
    g = live(arena(versions=[{"id": v, "date": d} for v, d in (
        ("launch", "2016"), ("season-9", "2021"), ("two-season-1", "2022"))] + [
        {"id": "three-season-1", "date": "2026", "support": [says("reported", source="lost")]}]))
    assert problems(g) == ["work arena: unknown source 'lost'"]
    page = view.plain_graph(live(arena()))
    node = next(n for n in page["nodes"] if n["id"] == "work-arena")
    assert node["aka"] == ["Arena 2"]
    assert [v["name"] for v in node["versions"]] == [
        "2016", "Season 9, 2021", "Arena 2 Season 1, 2022", "Season 1, 2026"]
    bob = next(l for l in page["lines"] if l["to"] == "maker-bob")
    assert bob["detail"] == "designer (until Season 9, 2021), director (since Season 9, 2021)"
    assert bob["led"] == "led the work"  # one after the other, not shared
    con = sqlite3.connect(":memory:")
    db.fill(con, live(arena()))
    assert con.execute("SELECT known_as, claim IS NOT NULL FROM version WHERE position = 3"
                       ).fetchall() == [("Arena 2", 1)]
    assert con.execute("SELECT entity, since FROM influenced_by").fetchall() == [
        ("rook", "three-season-1")]


def drew_on_arena(elements=(), **origin):
    return work("later", "six", "rifle", date="2027", influenced_by=[
        influence("arena", origin=origin, elements=[took(c, GUESS) for c in elements])])


def test_an_influence_can_say_which_seasons_it_drew_from():
    def found(**origin):
        g = live(arena(), drew_on_arena(**origin))
        assert problems(g) == []
        return lineage(g, "later")

    # Only the last season has Rook, and what shaped him.
    assert found(until="season-9") == [("later", "arena")]
    assert found(since="two-season-1", until="two-season-1") == [("later", "arena")]
    assert ("arena", "old") in found(since="three-season-1")
    # An idea that had been dropped by then cannot have come from there.
    assert problems(live(arena(), drew_on_arena(["six"], until="season-9"))) == []
    assert "is inferred" in problems(live(arena(), drew_on_arena(["six"], since="two-season-1")))[0]


def test_an_influence_can_come_from_one_character():
    def g(**fields):
        game = arena(depicts=[{"entity": "rook", "since": "two-season-1", "support": GUESS},
                              {"entity": "vex", "support": GUESS, "uses": [
                                  Uses(concept="rifle", support=GUESS)]}], **fields)
        made = live(game, drew_on_arena(entity="rook"))
        made.entities["vex"] = Entity(id="vex", name="Vex", kind="character")
        return made

    follow = lambda *links: lineage(g(influenced_by=list(links)), "later")
    assert ("arena", "old") in follow(influence("old", entity="rook"))
    assert ("arena", "old") in follow(influence("old"))  # may have shaped Rook too
    assert ("arena", "old") not in follow(influence("old", entity="vex"))
    theirs = g()
    theirs.works["later"] = drew_on_arena(["rifle"], entity="rook")
    assert "is inferred" in problems(theirs)[0]  # the rifle is Vex's
    theirs.works["later"] = drew_on_arena(["rifle"], entity="vex")
    assert problems(theirs) == []


@pytest.mark.parametrize("origin, problem", [
    ({"since": "season-99"}, "'arena' has no version 'season-99'"),
    ({"since": "season-9", "until": "launch"}, "'launch' comes before 'season-9' in 'arena'"),
    ({"entity": "vex"}, "'arena' does not depict 'vex'"),
    ({"entity": "rook", "until": "launch"}, "'rook' is not in those versions of 'arena'"),
])
def test_what_it_drew_from_has_to_be_there(origin, problem):
    assert problems(live(arena(), drew_on_arena(**origin))) == [f"work later: {problem}"]


def test_nothing_can_draw_from_a_season_that_is_still_to_come():
    for origin in ({"since": "three-season-1"}, {"entity": "rook"}):
        early = work("later", "five", date="2023", influenced_by=[influence("arena", origin=origin)])
        assert "is later" in problems(live(arena(), early))[0]


def test_origin_is_about_a_work_and_says_something():
    with pytest.raises(ValidationError):
        influence("arena", origin={})
    with pytest.raises(ValidationError):
        Influence(maker="ann", support=REPORTED, origin={"since": "launch"})


def test_a_narrower_origin_can_settle_whose_idea_it_was():
    makers = [credit("ann", ["six"], until="season-9"), credit("bob", ["five"], since="season-9")]
    later = work("later", "team", date="2027", influenced_by=[
        influence("arena", elements=[took("team")])])
    g = live(arena(makers=makers), later)
    g.concepts |= {"team": concept("team"), "six": concept("six", "team"), "five": concept("five", "team")}
    assert g.reach("ann") == g.reach("bob") == []  # the team size could be either's
    later.influenced_by[0].origin = Origin(until="season-9")
    assert [r.work.id for r in g.reach("ann")] == ["later"] and g.reach("bob") == []


def test_what_it_drew_from_is_stored_and_shown():
    g = live(arena(), drew_on_arena(entity="rook", since="three-season-1", until="three-season-1"))
    line = next(l for l in view.plain_graph(g)["lines"] if l["to"] == "work-arena")
    assert line["drew"] == "Rook, only in Season 1, 2026"
    con = sqlite3.connect(":memory:")
    db.fill(con, g)
    assert con.execute("SELECT origin_entity, origin_since FROM influenced_by WHERE work = 'later'"
                       ).fetchall() == [("rook", "three-season-1")]


def test_a_review_holds_only_for_what_was_read():
    def made(**fields):
        link = influence("b", **fields)
        return graph([work("a", "x", influenced_by=[link]), work("b", "x")], [concept("x")])

    read = Review(reviewed="2026-01-01", work="a",
                  claims={mark: what for mark, what, _ in made().works["a"].marks})

    def waiting(after):
        return Graph(after.works, after.concepts, after.sources, after.makers,
                     reviews=[read]).unreviewed()

    assert made().unreviewed() == {"a": 2, "b": 1}
    assert waiting(made()) == {"b": 1}
    # Matching the quote to its page does not change the claim. Another source does.
    quoted = made(support=[says("reported", quote="It did.")])
    checked = made(support=[says("reported", quote="It did.", checked="2026-01-02")])
    marks = [[mark for mark, *_ in g.works["a"].marks] for g in (quoted, checked)]
    assert marks[0] == marks[1]
    assert waiting(quoted) == {"a": 1, "b": 1}
    # An element added later is a claim of its own, and the link around it stays reviewed.
    assert waiting(made(elements=[{"concept": "x", "support": GUESS}])) == {"a": 1, "b": 1}


def test_every_claim_in_the_data_has_a_mark_of_its_own():
    for w in load(DATA).works.values():
        assert len({mark for mark, *_ in w.marks}) == len(w.claims)


def test_marking_a_review_shows_on_the_page(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    (data / "reviews.yaml").write_text("# Nothing yet.\n")
    monkeypatch.setattr("sys.argv", ["stemma", "--data", str(data), "review", "hades",
                                     "--concepts", "run-reset"])
    cli.main()
    cli.main()  # a second time finds nothing left to mark
    assert "hades: marked 0 as reviewed" in capsys.readouterr().out
    g = load(data)
    assert len(g.reviews) == 2 and "hades" not in g.unreviewed()
    nodes = {n["id"]: n for n in view.plain_graph(g)["nodes"]}
    assert nodes["work-hades"]["unreviewed"] == 0 < nodes["work-nier"]["unreviewed"]
    assert not nodes["concept-run-reset"]["unreviewed"] and nodes["concept-deck-building"]["unreviewed"]

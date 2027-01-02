"""Compile the graph into SQLite. The file is a build product: edit data/, not this."""

import sqlite3
from pathlib import Path

from .graph import Graph
from .schema import Claim, Evidence, date_bounds

DDL = """
-- Rank 0 is the strongest evidence.
CREATE TABLE grade   (evidence TEXT PRIMARY KEY, rank INTEGER NOT NULL);
CREATE TABLE source  (id TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL,
                      archived TEXT, paywalled INTEGER NOT NULL,
                      kind TEXT NOT NULL, author TEXT, published TEXT);
CREATE TABLE concept (id TEXT PRIMARY KEY, name TEXT NOT NULL, definition TEXT NOT NULL,
                      added TEXT NOT NULL,
                      reviewed TEXT,  -- when the owner agreed with the definition, if they have
                      variant_of TEXT REFERENCES concept DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE work    (id TEXT PRIMARY KEY, name TEXT NOT NULL,
                      description TEXT, stub INTEGER NOT NULL,
                      date TEXT NOT NULL, earliest INTEGER NOT NULL,
                      created TEXT,  -- if it was made well before it came out
                      considered TEXT,  -- when its concepts were last gone through
                      -- The claim that it never came out. `date` is then when it was made.
                      unreleased INTEGER REFERENCES claim);
CREATE TABLE work_medium (
                      work TEXT NOT NULL REFERENCES work, medium TEXT NOT NULL,
                      PRIMARY KEY (work, medium));
CREATE TABLE part    (work TEXT NOT NULL REFERENCES work, id TEXT NOT NULL,
                      position INTEGER NOT NULL, name TEXT NOT NULL, medium TEXT,
                      created TEXT,
                      PRIMARY KEY (work, id));
-- Dates can be ranges or BCE, which do not sort as text. earliest and latest do.
-- A version is a claim only if it says what its date rests on, or else `claim` is empty.
-- `position` puts a work's versions in order. `known_as` is the work's name at the time.
CREATE TABLE version (work TEXT NOT NULL REFERENCES work, id TEXT NOT NULL,
                      position INTEGER NOT NULL, name TEXT, known_as TEXT,
                      date TEXT NOT NULL, earliest INTEGER NOT NULL,
                      latest INTEGER NOT NULL, claim INTEGER REFERENCES claim,
                      PRIMARY KEY (work, id));
-- Characters and features searched for by name, with no word on where they came from. A
-- name that is missing here has no search on record. `version` is empty for the whole work.
CREATE TABLE nothing_found (
                      work TEXT NOT NULL REFERENCES work, name TEXT NOT NULL,
                      searched TEXT NOT NULL, version TEXT,
                      FOREIGN KEY (work, version) REFERENCES version (work, id));
CREATE TABLE source_about (
                      source TEXT NOT NULL REFERENCES source, work TEXT NOT NULL REFERENCES work,
                      PRIMARY KEY (source, work));
-- Works a source likens without saying how: one row per work in each comparison.
CREATE TABLE source_compares (
                      source TEXT NOT NULL REFERENCES source, comparison INTEGER NOT NULL,
                      work TEXT NOT NULL REFERENCES work, PRIMARY KEY (source, comparison, work));
CREATE TABLE maker   (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE series  (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT);
CREATE TABLE entity  (id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                      description TEXT,
                      maker TEXT REFERENCES maker);  -- if a real person is also a maker
-- Every claim is a row in one of the next tables, and shares its id with `claim`.
-- `reviewed` is the day the project's owner agreed with it as it is now, and is empty if
-- they have not read it yet. `evidence` is its best grade. The sources for and against it are in `support`.
CREATE TABLE claim   (id INTEGER PRIMARY KEY, evidence TEXT NOT NULL REFERENCES grade,
                      disputed INTEGER NOT NULL, reviewed TEXT);
CREATE TABLE support (claim INTEGER NOT NULL REFERENCES claim,
                      evidence TEXT NOT NULL REFERENCES grade, disputes INTEGER NOT NULL,
                      said_by TEXT REFERENCES maker, source TEXT REFERENCES source,
                      secondhand INTEGER NOT NULL, quote TEXT, checked TEXT, translation TEXT, note TEXT);
CREATE TABLE made_by (claim INTEGER PRIMARY KEY REFERENCES claim,
                      work TEXT NOT NULL REFERENCES work,
                      maker TEXT NOT NULL REFERENCES maker, role TEXT,
                      led INTEGER NOT NULL, since TEXT, until TEXT,
                      FOREIGN KEY (work, since) REFERENCES version (work, id),
                      FOREIGN KEY (work, until) REFERENCES version (work, id));
-- A list of names as a source gives them. They are text, not makers: the same name on two
-- works may be two people.
CREATE TABLE crew    (claim INTEGER PRIMARY KEY REFERENCES claim,
                      work TEXT NOT NULL REFERENCES work, role TEXT);
CREATE TABLE crew_name (
                      crew INTEGER NOT NULL REFERENCES crew, name TEXT NOT NULL);
-- Which concepts of a work each maker is credited with, "all" and variants spelled out.
CREATE TABLE made_concept (
                      work TEXT NOT NULL REFERENCES work,
                      maker TEXT NOT NULL REFERENCES maker,
                      concept TEXT NOT NULL REFERENCES concept,
                      PRIMARY KEY (work, maker, concept));
-- `since` is empty when nobody says which version a claim starts from. `until` is the last
-- version it holds for, and is empty when it still does or nobody says.
CREATE TABLE uses    (claim INTEGER PRIMARY KEY REFERENCES claim,
                      work TEXT NOT NULL REFERENCES work,
                      concept TEXT NOT NULL REFERENCES concept, since TEXT, until TEXT,
                      depicts INTEGER REFERENCES depicts,  -- the entity that has it, if one does
                      FOREIGN KEY (work, until) REFERENCES version (work, id),
                      FOREIGN KEY (work, since) REFERENCES version (work, id));
-- One work's own version of an entity. `description` is only true in that work.
CREATE TABLE depicts (claim INTEGER PRIMARY KEY REFERENCES claim,
                      work TEXT NOT NULL REFERENCES work,
                      entity TEXT NOT NULL REFERENCES entity, description TEXT, since TEXT, until TEXT,
                      UNIQUE (work, entity),
                      FOREIGN KEY (work, until) REFERENCES version (work, id),
                      FOREIGN KEY (work, since) REFERENCES version (work, id));
-- What one work's version of an entity does not have, though another's does.
CREATE TABLE lacks   (claim INTEGER PRIMARY KEY REFERENCES claim,
                      depicts INTEGER NOT NULL REFERENCES depicts,
                      concept TEXT NOT NULL REFERENCES concept, since TEXT, until TEXT);
-- Kind 'release' only publishes another work's material, so leave it out of influence.
CREATE TABLE influenced_by (
                      claim INTEGER PRIMARY KEY REFERENCES claim,
                      work TEXT NOT NULL REFERENCES work,
                      influence TEXT REFERENCES work,
                      influence_maker TEXT REFERENCES maker,
                      influence_series TEXT REFERENCES series,
                      influence_person TEXT REFERENCES entity,  -- a real one
                      kind TEXT NOT NULL, since TEXT,
                      entity TEXT,  -- the one thing in `work` that it shaped, if it says so
                      -- The character and versions of `influence` that it drew from, if it says.
                      origin_entity TEXT, origin_since TEXT, origin_until TEXT,
                      FOREIGN KEY (work, entity) REFERENCES depicts (work, entity),
                      FOREIGN KEY (influence, origin_entity) REFERENCES depicts (work, entity),
                      FOREIGN KEY (influence, origin_since) REFERENCES version (work, id),
                      FOREIGN KEY (influence, origin_until) REFERENCES version (work, id),
                      FOREIGN KEY (work, since) REFERENCES version (work, id),
                      CHECK ((influence IS NOT NULL) + (influence_maker IS NOT NULL)
                             + (influence_series IS NOT NULL) + (influence_person IS NOT NULL) = 1));
-- `concept` is what the origin had, and `became` what this work turned it into, if it did.
CREATE TABLE influence_element (
                      claim INTEGER PRIMARY KEY REFERENCES claim,
                      link INTEGER NOT NULL REFERENCES influenced_by,
                      concept TEXT NOT NULL REFERENCES concept,
                      became TEXT REFERENCES concept);
-- `part` belongs to `origin`, and `became` is what it is in `work`, if that is listed.
CREATE TABLE influence_part (
                      claim INTEGER PRIMARY KEY REFERENCES claim,
                      link INTEGER NOT NULL REFERENCES influenced_by,
                      origin TEXT NOT NULL, part TEXT NOT NULL,
                      work TEXT NOT NULL, became TEXT, change TEXT,
                      FOREIGN KEY (origin, part) REFERENCES part (work, id),
                      FOREIGN KEY (work, became) REFERENCES part (work, id));
CREATE INDEX support_claim ON support (claim);
CREATE INDEX influence_element_link ON influence_element (link);
CREATE INDEX uses_concept ON uses (concept);
CREATE INDEX influenced_by_work ON influenced_by (work);
CREATE INDEX influenced_by_influence ON influenced_by (influence);
"""

def _claim(db: sqlite3.Connection, graph: Graph, claim: Claim) -> int:
    """Write what every claim has in common, and return the id it goes by."""
    row = db.execute("INSERT INTO claim (evidence, disputed, reviewed) VALUES (?,?,?)",
                     (claim.evidence, claim.disputed, graph.reviewed(claim))).lastrowid
    db.executemany("INSERT INTO support VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [(row, s.evidence, s.disputes, s.said_by, s.source, s.secondhand,
                     s.quote, s.checked, s.translation, s.note) for s in claim.support])
    return row


def fill(db: sqlite3.Connection, graph: Graph) -> None:
    db.executescript(DDL)
    db.execute("PRAGMA foreign_keys = ON")
    with db:
        db.executemany("INSERT INTO grade VALUES (?,?)",
                       [(e, rank) for rank, e in enumerate(Evidence)])
        db.executemany("INSERT INTO source VALUES (?,?,?,?,?,?,?,?)",
                       [(s.id, s.title, s.url, s.archived, s.paywalled, s.kind,
                         s.author, s.published)
                        for s in graph.sources.values()])
        db.executemany("INSERT INTO concept VALUES (?,?,?,?,?,?)",
                       [(c.id, c.name, c.definition, c.added, graph.reviewed(c), c.variant_of)
                        for c in graph.concepts.values()])
        works = graph.works.values()
        db.executemany("INSERT INTO work VALUES (?,?,?,?,?,?,?,?,?)",
                       [(w.id, w.name, w.description, w.stub, w.date,
                         date_bounds(w.date)[0], w.created, w.considered,
                         _claim(db, graph, w.unreleased) if w.unreleased else None) for w in works])
        db.executemany("INSERT INTO work_medium VALUES (?,?)",
                       [(w.id, m) for w in works for m in w.media])
        db.executemany("INSERT INTO part VALUES (?,?,?,?,?,?)",
                       [(w.id, p.id, n, p.name, p.medium, p.created)
                        for w in works for n, p in enumerate(w.parts, 1)])
        db.executemany("INSERT INTO source_about VALUES (?,?)",
                       [(s.id, w) for s in graph.sources.values() for w in dict.fromkeys(s.about)])
        db.executemany("INSERT INTO source_compares VALUES (?,?,?)",
                       [(s.id, n, w) for s in graph.sources.values()
                        for n, group in enumerate(s.compares) for w in group])
        db.executemany("INSERT INTO maker VALUES (?,?)",
                       [(m.id, m.name) for m in graph.makers.values()])
        db.executemany("INSERT INTO series VALUES (?,?,?)",
                       [(s.id, s.name, s.description) for s in graph.series.values()])
        db.executemany("INSERT INTO entity VALUES (?,?,?,?,?)",
                       [(e.id, e.name, e.kind, e.description, e.maker) for e in graph.entities.values()])
        db.executemany("INSERT INTO made_concept VALUES (?,?,?)",
                       [(w.id, m, c) for w in works for m in {c.maker for c in w.makers}
                        for c in graph.made(m, w.id)])
        for w in works:
            for n, v in enumerate(w.versions, 1):
                db.execute("INSERT INTO version VALUES (?,?,?,?,?,?,?,?,?)",
                           (w.id, v.id, n, v.name, v.known_as, v.date, *date_bounds(v.date),
                            _claim(db, graph, v) if v.support else None))
            db.executemany("INSERT INTO nothing_found VALUES (?,?,?,?)",
                           [(w.id, s.name, s.searched, s.version) for s in w.nothing_found])
            for c in w.makers:
                db.execute("INSERT INTO made_by VALUES (?,?,?,?,?,?,?)",
                           (_claim(db, graph, c), w.id, c.maker, c.role, c.led, c.since, c.until))
            for c in w.crew:
                row = _claim(db, graph, c)
                db.execute("INSERT INTO crew VALUES (?,?,?)", (row, w.id, c.role))
                db.executemany("INSERT INTO crew_name VALUES (?,?)", [(row, n) for n in c.names])
            for u in w.uses:
                db.execute("INSERT INTO uses VALUES (?,?,?,?,?,NULL)",
                           (_claim(db, graph, u), w.id, u.concept, u.since, u.until))
            for d in w.depicts:
                row = _claim(db, graph, d)
                db.execute("INSERT INTO depicts VALUES (?,?,?,?,?,?)",
                           (row, w.id, d.entity, d.description, d.since, d.until))
                for u in d.uses:
                    db.execute("INSERT INTO uses VALUES (?,?,?,?,?,?)",
                               (_claim(db, graph, u), w.id, u.concept, u.since, u.until, row))
                for u in d.lacks:
                    db.execute("INSERT INTO lacks VALUES (?,?,?,?,?)",
                               (_claim(db, graph, u), row, u.concept, u.since, u.until))
        for w in works:  # once every work's versions and characters are in
            for i in w.influenced_by:
                link = _claim(db, graph, i)
                db.execute("INSERT INTO influenced_by VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (link, w.id, i.work, i.maker, i.series, i.person, i.kind, i.since, i.entity,
                            *((i.origin.entity, i.origin.since, i.origin.until)
                              if i.origin else (None,) * 3)))
                for e in i.elements:
                    db.execute("INSERT INTO influence_element VALUES (?,?,?,?)",
                               (_claim(db, graph, e), link, e.concept, e.became))
                for p in i.parts:
                    db.execute("INSERT INTO influence_part VALUES (?,?,?,?,?,?,?)",
                               (_claim(db, graph, p), link, i.work, p.part, w.id, p.became, p.change))


def build(graph: Graph, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    try:
        fill(db, graph)
    finally:
        db.close()

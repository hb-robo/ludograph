"""Compile the graph into SQLite. The file is a build product: edit data/, not this."""

import sqlite3
from pathlib import Path

from .graph import Graph
from .schema import Evidence, Medium, date_bounds

DDL = """
-- Rank 0 is the strongest evidence.
CREATE TABLE grade   (evidence TEXT PRIMARY KEY, rank INTEGER NOT NULL);
CREATE TABLE source  (id TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL,
                      archived TEXT, paywalled INTEGER NOT NULL,
                      kind TEXT NOT NULL, author TEXT, published TEXT);
CREATE TABLE concept (id TEXT PRIMARY KEY, name TEXT NOT NULL, definition TEXT NOT NULL,
                      variant_of TEXT REFERENCES concept DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE concept_medium (
                      concept TEXT NOT NULL REFERENCES concept, medium TEXT NOT NULL,
                      PRIMARY KEY (concept, medium));
CREATE TABLE work    (id TEXT PRIMARY KEY, name TEXT NOT NULL, medium TEXT NOT NULL,
                      description TEXT, stub INTEGER NOT NULL,
                      date TEXT NOT NULL, earliest INTEGER NOT NULL);
-- Dates can be ranges or BCE, which do not sort as text. earliest and latest do.
CREATE TABLE version (work TEXT NOT NULL REFERENCES work, id TEXT NOT NULL,
                      date TEXT NOT NULL, earliest INTEGER NOT NULL,
                      latest INTEGER NOT NULL, PRIMARY KEY (work, id));
CREATE TABLE source_about (
                      source TEXT NOT NULL REFERENCES source, work TEXT NOT NULL REFERENCES work,
                      PRIMARY KEY (source, work));
-- Works a source likens without saying how: one row per work in each comparison.
CREATE TABLE source_compares (
                      source TEXT NOT NULL REFERENCES source, comparison INTEGER NOT NULL,
                      work TEXT NOT NULL REFERENCES work, PRIMARY KEY (source, comparison, work));
CREATE TABLE maker   (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE made_by (work TEXT NOT NULL REFERENCES work,
                      maker TEXT NOT NULL REFERENCES maker, role TEXT,
                      source TEXT REFERENCES source);
-- Which concepts of a work each maker is credited with, "all" and variants spelled out.
CREATE TABLE made_concept (
                      work TEXT NOT NULL REFERENCES work,
                      maker TEXT NOT NULL REFERENCES maker,
                      concept TEXT NOT NULL REFERENCES concept,
                      PRIMARY KEY (work, maker, concept));
CREATE TABLE uses    (work TEXT NOT NULL REFERENCES work,
                      concept TEXT NOT NULL REFERENCES concept,
                      since TEXT NOT NULL, evidence TEXT NOT NULL REFERENCES grade,
                      said_by TEXT REFERENCES maker,
                      source TEXT REFERENCES source,
                      quote TEXT, note TEXT,
                      PRIMARY KEY (work, concept),
                      FOREIGN KEY (work, since) REFERENCES version (work, id));
CREATE TABLE influenced_by (
                      id INTEGER PRIMARY KEY,
                      work TEXT NOT NULL REFERENCES work,
                      influence TEXT REFERENCES work,
                      influence_maker TEXT REFERENCES maker,
                      kind TEXT NOT NULL,
                      since TEXT NOT NULL, evidence TEXT NOT NULL REFERENCES grade,
                      said_by TEXT REFERENCES maker,
                      source TEXT NOT NULL REFERENCES source,
                      quote TEXT, note TEXT,
                      FOREIGN KEY (work, since) REFERENCES version (work, id),
                      CHECK ((influence IS NULL) <> (influence_maker IS NULL)));
CREATE TABLE influence_element (
                      link INTEGER NOT NULL REFERENCES influenced_by,
                      concept TEXT NOT NULL REFERENCES concept,
                      evidence TEXT NOT NULL REFERENCES grade,
                      said_by TEXT REFERENCES maker, source TEXT REFERENCES source,
                      quote TEXT, note TEXT);
CREATE INDEX influence_element_link ON influence_element (link);
CREATE INDEX uses_concept ON uses (concept);
CREATE INDEX influenced_by_work ON influenced_by (work);
CREATE INDEX influenced_by_influence ON influenced_by (influence);
"""

# A maker ends the trail: being influenced by a person does not say by which works.
# UNION (not UNION ALL) drops repeats, so this stops even if the data has a cycle.
LINEAGE = """
WITH RECURSIVE trusted AS (
    SELECT i.* FROM influenced_by i JOIN grade g USING (evidence)
    WHERE g.rank <= (SELECT rank FROM grade WHERE evidence = :weakest)
), ancestor(id) AS (
    SELECT influence FROM trusted WHERE work = :work AND influence IS NOT NULL
    UNION
    SELECT i.influence FROM trusted i JOIN ancestor a ON i.work = a.id
    WHERE i.influence IS NOT NULL
)
SELECT child.name, coalesce(parent.name, m.name), parent.medium, parent.date, i.kind,
       (SELECT group_concat(lower(c.name)
               || iif(e.evidence <> i.evidence, ' (' || e.evidence || ')', '')
               || coalesce(' by ' || (
                   SELECT group_concat(m2.name, ' and ') FROM made_concept mc
                   JOIN maker m2 ON m2.id = mc.maker
                   WHERE mc.work = i.influence AND mc.concept = e.concept), ''), ', ')
        FROM influence_element e JOIN concept c ON c.id = e.concept WHERE e.link = i.id),
       i.evidence, s.url
FROM trusted i
JOIN work child  ON child.id = i.work
LEFT JOIN work parent ON parent.id = i.influence
LEFT JOIN maker m ON m.id = i.influence_maker
JOIN source s    ON s.id = i.source
WHERE i.work = :work OR i.work IN (SELECT id FROM ancestor)
ORDER BY child.earliest DESC, child.id, parent.earliest DESC, parent.id
"""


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
        db.executemany("INSERT INTO concept VALUES (?,?,?,?)",
                       [(c.id, c.name, c.definition, c.variant_of)
                        for c in graph.concepts.values()])
        db.executemany("INSERT INTO concept_medium VALUES (?,?)",
                       [(c.id, m) for c in graph.concepts.values()
                        for m in Medium if c.applies_to(m)])
        works = graph.works.values()
        db.executemany("INSERT INTO work VALUES (?,?,?,?,?,?,?)",
                       [(w.id, w.name, w.medium, w.description, w.stub, w.versions[0].date,
                         date_bounds(w.versions[0].date)[0]) for w in works])
        db.executemany("INSERT INTO version VALUES (?,?,?,?,?)",
                       [(w.id, v.id, v.date, *date_bounds(v.date))
                        for w in works for v in w.versions])
        db.executemany("INSERT INTO source_about VALUES (?,?)",
                       [(s.id, w) for s in graph.sources.values() for w in dict.fromkeys(s.about)])
        db.executemany("INSERT INTO source_compares VALUES (?,?,?)",
                       [(s.id, n, w) for s in graph.sources.values()
                        for n, group in enumerate(s.compares) for w in group])
        db.executemany("INSERT INTO maker VALUES (?,?)",
                       [(m.id, m.name) for m in graph.makers.values()])
        db.executemany("INSERT INTO made_by VALUES (?,?,?,?)",
                       [(w.id, c.maker, c.role, c.source) for w in works for c in w.makers])
        db.executemany("INSERT INTO made_concept VALUES (?,?,?)",
                       [(w.id, m, c) for w in works for m in {c.maker for c in w.makers}
                        for c in graph.made(m, w.id)])
        db.executemany("INSERT INTO uses VALUES (?,?,?,?,?,?,?,?)",
                       [(w.id, u.concept, u.since or w.versions[0].id, u.evidence, u.said_by,
                         u.source, u.quote, u.note)
                        for w in works for u in w.uses])
        links = list(enumerate((w, i) for w in works for i in w.influenced_by))
        db.executemany("INSERT INTO influenced_by VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       [(n, w.id, i.work, i.maker, i.kind, i.since or w.versions[0].id,
                         i.evidence, i.said_by, i.source, i.quote, i.note) for n, (w, i) in links])
        db.executemany("INSERT INTO influence_element VALUES (?,?,?,?,?,?,?)",
                       [(n, e.concept, e.evidence, e.said_by, e.source, e.quote, e.note)
                        for n, (_, i) in links for e in i.elements])


def build(graph: Graph, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    try:
        fill(db, graph)
    finally:
        db.close()


def lineage(
    graph: Graph, work_id: str, weakest: Evidence = Evidence.REPORTED
) -> list[tuple]:
    db = sqlite3.connect(":memory:")
    try:
        fill(db, graph)
        return db.execute(LINEAGE, {"work": work_id, "weakest": weakest}).fetchall()
    finally:
        db.close()

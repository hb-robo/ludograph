"""Compile the graph into SQLite. The file is a build product: edit data/, not this."""

import sqlite3
from pathlib import Path

from .graph import Graph

DDL = """
CREATE TABLE source  (id TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL);
CREATE TABLE concept (id TEXT PRIMARY KEY, name TEXT NOT NULL, definition TEXT NOT NULL,
                      variant_of TEXT REFERENCES concept DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE game    (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT,
                      first_release TEXT NOT NULL, stub INTEGER NOT NULL);
CREATE TABLE release (game TEXT NOT NULL REFERENCES game, id TEXT NOT NULL,
                      date TEXT NOT NULL, PRIMARY KEY (game, id));
CREATE TABLE uses    (game TEXT NOT NULL REFERENCES game,
                      concept TEXT NOT NULL REFERENCES concept,
                      since TEXT NOT NULL, evidence TEXT NOT NULL,
                      source TEXT REFERENCES source, note TEXT,
                      PRIMARY KEY (game, concept),
                      FOREIGN KEY (game, since) REFERENCES release (game, id));
CREATE TABLE influenced_by (
                      game TEXT NOT NULL REFERENCES game,
                      influence TEXT NOT NULL REFERENCES game,
                      concept TEXT REFERENCES concept,
                      since TEXT NOT NULL, evidence TEXT NOT NULL,
                      source TEXT NOT NULL REFERENCES source, note TEXT,
                      FOREIGN KEY (game, since) REFERENCES release (game, id));
CREATE INDEX uses_concept ON uses (concept);
CREATE INDEX influenced_by_game ON influenced_by (game);
CREATE INDEX influenced_by_influence ON influenced_by (influence);
"""

# UNION (not UNION ALL) drops repeats, so this stops even if the data has a cycle.
LINEAGE = """
WITH RECURSIVE ancestor(id) AS (
    SELECT influence FROM influenced_by WHERE game = :game
    UNION
    SELECT i.influence FROM influenced_by i JOIN ancestor a ON i.game = a.id
)
SELECT child.name, parent.name, parent.first_release, c.name, i.evidence, s.url
FROM influenced_by i
JOIN game child  ON child.id = i.game
JOIN game parent ON parent.id = i.influence
JOIN source s    ON s.id = i.source
LEFT JOIN concept c ON c.id = i.concept
WHERE i.game = :game OR i.game IN (SELECT id FROM ancestor)
ORDER BY child.first_release DESC, child.id, parent.first_release DESC, parent.id
"""


def fill(db: sqlite3.Connection, graph: Graph) -> None:
    db.executescript(DDL)
    db.execute("PRAGMA foreign_keys = ON")
    with db:
        db.executemany("INSERT INTO source VALUES (?,?,?)",
                       [(s.id, s.title, s.url) for s in graph.sources.values()])
        db.executemany("INSERT INTO concept VALUES (?,?,?,?)",
                       [(c.id, c.name, c.definition, c.variant_of)
                        for c in graph.concepts.values()])
        games = graph.games.values()
        db.executemany("INSERT INTO game VALUES (?,?,?,?,?)",
                       [(g.id, g.name, g.description, g.releases[0].date, g.stub)
                        for g in games])
        db.executemany("INSERT INTO release VALUES (?,?,?)",
                       [(g.id, r.id, r.date) for g in games for r in g.releases])
        db.executemany("INSERT INTO uses VALUES (?,?,?,?,?,?)",
                       [(g.id, u.concept, u.since or g.releases[0].id, u.evidence, u.source, u.note)
                        for g in games for u in g.uses])
        db.executemany("INSERT INTO influenced_by VALUES (?,?,?,?,?,?,?)",
                       [(g.id, i.game, i.concept, i.since or g.releases[0].id,
                         i.evidence, i.source, i.note)
                        for g in games for i in g.influenced_by])


def build(graph: Graph, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    try:
        fill(db, graph)
    finally:
        db.close()


def lineage(graph: Graph, game_id: str) -> list[tuple]:
    db = sqlite3.connect(":memory:")
    try:
        fill(db, graph)
        return db.execute(LINEAGE, {"game": game_id}).fetchall()
    finally:
        db.close()

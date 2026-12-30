"""Load data/ into memory, check rules that span records, and query it."""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

from .schema import Concept, Game, Source


class DataError(Exception):
    pass


@dataclass
class Graph:
    games: dict[str, Game]
    concepts: dict[str, Concept]
    sources: dict[str, Source]

    def ancestors(self, concept_id: str) -> list[str]:
        """The concept followed by everything it is a variant of."""
        chain = []
        current = concept_id
        while current is not None and current not in chain:
            chain.append(current)
            current = self.concepts[current].variant_of
        return chain

    def concepts_of(self, game_id: str) -> set[str]:
        return {c for u in self.games[game_id].uses for c in self.ancestors(u.concept)}

    def weights(self) -> dict[str, float]:
        """Inverse document frequency: a concept every game has is worth 0."""
        tagged = [g for g in self.games.values() if not g.stub]
        counts = Counter(c for g in tagged for c in self.concepts_of(g.id))
        return {c: math.log(len(tagged) / n) for c, n in counts.items()}

    def neighbors(self, game_id: str) -> list[tuple[str, float, set[str]]]:
        """Other games by weighted Jaccard: shared weight over combined weight."""
        if self.games[game_id].stub:
            raise DataError(f"{game_id} is a stub with no concepts to compare")
        weights = self.weights()
        mine = self.concepts_of(game_id)
        result = []
        for other in self.games.values():
            if other.stub or other.id == game_id:
                continue
            theirs = self.concepts_of(other.id)
            total = sum(weights[c] for c in mine | theirs)
            shared = {c for c in mine & theirs if weights[c] > 0}
            score = sum(weights[c] for c in shared) / total if total else 0.0
            result.append((other.id, score, shared))
        return sorted(result, key=lambda r: (-r[1], r[0]))

    def merge_candidates(self) -> list[list[str]]:
        """Concepts used by exactly the same games (two or more).

        The atomicity test is that two concepts are separate only if some game
        has one without the other. These have not passed it yet.
        """
        users = defaultdict(set)
        for game in self.games.values():
            for concept in self.concepts_of(game.id):
                users[concept].add(game.id)
        groups = defaultdict(list)
        for concept, games in users.items():
            if len(games) > 1:
                groups[frozenset(games)].append(concept)
        return sorted(sorted(g) for g in groups.values() if len(g) > 1)


def _is_after(a: str, b: str) -> bool:
    """True only if a is certainly later than b at their shared precision."""
    n = min(len(a), len(b))
    return a[:n] > b[:n]


def problems(graph: Graph) -> list[str]:
    found = []
    for concept in graph.concepts.values():
        parent = concept.variant_of
        seen = {concept.id}
        while parent is not None:
            if parent not in graph.concepts:
                found.append(f"concept {concept.id}: unknown variant_of '{parent}'")
                break
            if parent in seen:
                found.append(f"concept {concept.id}: variant_of loops back on itself")
                break
            seen.add(parent)
            parent = graph.concepts[parent].variant_of

    for game in graph.games.values():
        where = f"game {game.id}"
        releases = {r.id: r.date for r in game.releases}
        if len(releases) != len(game.releases):
            found.append(f"{where}: duplicate release id")
        for earlier, later in zip(game.releases, game.releases[1:]):
            if _is_after(earlier.date, later.date):
                found.append(f"{where}: releases must be oldest first")
        if game.stub and (game.uses or game.influenced_by):
            found.append(f"{where}: a stub cannot make claims, remove 'stub'")
        if not game.stub and not game.uses:
            found.append(f"{where}: needs at least one concept, or 'stub: true'")
        used = Counter(u.concept for u in game.uses)
        found += [f"{where}: uses '{c}' twice" for c, n in used.items() if n > 1]

        for claim in [*game.uses, *game.influenced_by]:
            if claim.concept is not None and claim.concept not in graph.concepts:
                found.append(f"{where}: unknown concept '{claim.concept}'")
            if claim.source is not None and claim.source not in graph.sources:
                found.append(f"{where}: unknown source '{claim.source}'")
            if claim.since is not None and claim.since not in releases:
                found.append(f"{where}: unknown release '{claim.since}'")

        for claim in game.influenced_by:
            target = graph.games.get(claim.game)
            if target is None:
                found.append(f"{where}: influenced by unknown game '{claim.game}'")
                continue
            if target.id == game.id:
                found.append(f"{where}: cannot influence itself")
            when = releases.get(claim.since, game.releases[0].date)
            if _is_after(target.releases[0].date, when):
                found.append(f"{where}: '{target.id}' came out later, so it cannot be an influence")
    return found


def _index(records, kind):
    result = {}
    for record in records:
        if record.id in result:
            raise DataError(f"duplicate {kind} id '{record.id}'")
        result[record.id] = record
    return result


def load(root: Path) -> Graph:
    """Read and validate data/, raising DataError with every cross-record problem."""

    def records(path, model):
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            return [model.model_validate(r) for r in (raw if isinstance(raw, list) else [raw])]
        except (OSError, ValueError, yaml.YAMLError) as error:
            raise DataError(f"{path}: {error}") from error

    games = records(root / "stubs.yaml", Game)
    for path in sorted((root / "games").glob("*.yaml")):
        games += records(path, Game)
    graph = Graph(
        games=_index(games, "game"),
        concepts=_index(records(root / "concepts.yaml", Concept), "concept"),
        sources=_index(records(root / "sources.yaml", Source), "source"),
    )
    if found := problems(graph):
        raise DataError("\n".join(found))
    return graph

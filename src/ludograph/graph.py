"""Load data/ into memory, check rules that span records, and query it."""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

from .schema import Concept, Evidence, Influence, Maker, Medium, Source, SourceKind, Work, date_bounds


class DataError(Exception):
    pass


@dataclass
class Graph:
    works: dict[str, Work]
    concepts: dict[str, Concept]
    sources: dict[str, Source]
    makers: dict[str, Maker]

    def ancestors(self, concept_id: str) -> list[str]:
        """The concept followed by everything it is a variant of."""
        chain = []
        current = concept_id
        while current is not None and current not in chain:
            chain.append(current)
            current = self.concepts[current].variant_of
        return chain

    def concepts_of(self, work_id: str) -> set[str]:
        return {c for u in self.works[work_id].uses for c in self.ancestors(u.concept)}

    def made(self, maker_id: str, work_id: str) -> set[str]:
        """The work's concepts credited to this maker, variants included."""
        concepts = self.concepts_of(work_id)
        found = set()
        for credit in self.works[work_id].makers:
            if credit.maker == maker_id and credit.concepts == "all":
                return concepts
            if credit.maker == maker_id and credit.concepts:
                found |= {c for c in concepts if set(credit.concepts) & {*self.ancestors(c)}}
        return found

    def reach(self, maker_id: str) -> list[tuple[Work, Influence, set[str]]]:
        """Influences on other works that lead back to this maker, and through what.

        Either the source names them, or the work it names passed on something
        they are credited with. A link that does not say what was taken only
        counts if the whole work is theirs.
        """
        found = []
        for work in self.works.values():
            for link in work.influenced_by:
                passed_on = {e.concept for e in link.elements}
                if link.maker == maker_id:
                    found.append((work, link, passed_on))
                elif link.work:
                    credits = [c for c in self.works[link.work].makers if c.maker == maker_id]
                    theirs = passed_on & self.made(maker_id, link.work)
                    if theirs or any(c.concepts == "all" for c in credits):
                        found.append((work, link, theirs))
        return sorted(found, key=lambda r: (date_bounds(r[0].versions[0].date), r[0].id))

    def unquoted_paywalls(self) -> list[tuple[str, str]]:
        """Claims resting on a paywalled source with no saved copy and no quote."""
        found = set()
        for work in self.works.values():
            elements = [e for i in work.influenced_by for e in i.elements]
            for claim in [*work.uses, *work.influenced_by, *elements]:
                source = self.sources.get(claim.source)
                if source and source.paywalled and not source.archived and not claim.quote:
                    found.add((work.id, source.id))
        return sorted(found)

    def sources_for(self, work_id: str) -> list[Source]:
        """Everything that discusses, compares or is cited by a work, oldest first."""
        work = self.works[work_id]
        elements = [e for i in work.influenced_by for e in i.elements]
        cited = {c.source for c in [*work.uses, *work.influenced_by, *elements, *work.makers]}
        # A source about someone's influences is about both works.
        cited |= {i.source for w in self.works.values() for i in w.influenced_by
                  if i.work == work_id}
        found = [s for s in self.sources.values()
                 if s.id in cited or work_id in s.about or any(work_id in c for c in s.compares)]
        return sorted(found, key=lambda s: (s.published is None,
                                            date_bounds(s.published) if s.published else (), s.id))

    def weights(self, medium: Medium | None = None) -> dict[str, float]:
        """How much sharing each concept says, from how rare it is.

        Rarity is log(works that could have it / works that do), among one medium
        or all of them. A variant only adds what its parents have not already
        counted, so putting a parent above a concept does not make it worth more.
        """
        pool = [w for w in self.works.values() if not w.stub and medium in (None, w.medium)]
        media = Counter(w.medium for w in pool)
        counts = Counter(c for w in pool for c in self.concepts_of(w.id))
        rarity = {
            c: math.log(sum(m for medium, m in media.items()
                            if self.concepts[c].applies_to(medium)) / n)
            for c, n in counts.items()
        }
        return {
            c: max(0.0, rarity[c] - max((rarity[p] for p in self.ancestors(c)[1:]), default=0.0))
            for c in rarity
        }

    def neighbors(
        self, work_id: str, medium: Medium | None = None
    ) -> list[tuple[str, float, set[str]]]:
        """Other works by weighted Jaccard: shared weight over combined weight.

        Two works in one medium are weighed against that medium alone, so tagging
        films cannot change how games compare. Other pairs use every work.
        """
        if self.works[work_id].stub:
            raise DataError(f"{work_id} is a stub with no concepts to compare")
        home = self.works[work_id].medium
        within, across = self.weights(home), self.weights()
        mine = self.concepts_of(work_id)
        result = []
        for other in self.works.values():
            if other.stub or other.id == work_id or medium not in (None, other.medium):
                continue
            weights = within if other.medium == home else across
            theirs = self.concepts_of(other.id)
            total = sum(weights[c] for c in mine | theirs)
            shared = mine & theirs
            score = sum(weights[c] for c in shared) / total if total else 0.0
            # Name the most specific shared concepts, leaving out those worth nothing.
            implied = {p for c in shared for p in self.ancestors(c)[1:]}
            reasons = {c for c in shared - implied
                       if any(weights[a] > 0 for a in self.ancestors(c))}
            result.append((other.id, score, reasons))
        return sorted(result, key=lambda r: (-r[1], r[0]))

    def merge_candidates(self) -> list[list[str]]:
        """Concepts used by exactly the same works (two or more).

        The atomicity test is that two concepts are separate only if some work
        has one without the other. These have not passed it yet.
        """
        users = defaultdict(set)
        for work in self.works.values():
            for concept in self.concepts_of(work.id):
                users[concept].add(work.id)
        groups = defaultdict(list)
        for concept, works in users.items():
            if len(works) > 1:
                groups[frozenset(works)].append(concept)
        return sorted(sorted(g) for g in groups.values() if len(g) > 1)

    def single_medium_concepts(self) -> list[tuple[str, Medium]]:
        """Concepts said to reach several media but so far used in only one."""
        seen = defaultdict(set)
        for work in self.works.values():
            for concept in self.concepts_of(work.id):
                seen[concept].add(work.medium)
        return sorted((c, *media) for c, media in seen.items()
                      if len(media) == 1 and self.concepts[c].media != [*media])


def _is_after(a: str, b: str) -> bool:
    """True only if a is certainly later than b, whatever their precision."""
    return date_bounds(a)[0] > date_bounds(b)[1]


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
            if any(concept.applies_to(m) and not graph.concepts[parent].applies_to(m)
                   for m in Medium):
                found.append(f"concept {concept.id}: applies to media that '{parent}' does not")
            seen.add(parent)
            parent = graph.concepts[parent].variant_of

    for source in graph.sources.values():
        for work_id in {*source.about, *(w for group in source.compares for w in group)}:
            if work_id not in graph.works:
                found.append(f"source {source.id}: unknown work '{work_id}'")
        if any(len(set(group)) < len(group) for group in source.compares):
            found.append(f"source {source.id}: compares a work with itself")

    for work in graph.works.values():
        where = f"work {work.id}"
        versions = {r.id: r.date for r in work.versions}
        if len(versions) != len(work.versions):
            found.append(f"{where}: duplicate version id")
        for earlier, later in zip(work.versions, work.versions[1:]):
            if _is_after(earlier.date, later.date):
                found.append(f"{where}: versions must be oldest first")
        if work.stub and (work.uses or work.influenced_by):
            found.append(f"{where}: a stub cannot make claims, remove 'stub'")
        if not work.stub and not work.uses:
            found.append(f"{where}: needs at least one concept, or 'stub: true'")
        used = Counter(u.concept for u in work.uses)
        found += [f"{where}: uses '{c}' twice" for c, n in used.items() if n > 1]

        found += [f"{where}: unknown maker '{c.maker}'"
                  for c in work.makers if c.maker not in graph.makers]
        found += [f"{where}: unknown source '{c.source}'"
                  for c in work.makers if c.source is not None and c.source not in graph.sources]
        for claim in work.uses:
            if claim.concept not in graph.concepts:
                found.append(f"{where}: unknown concept '{claim.concept}'")
            elif not graph.concepts[claim.concept].applies_to(work.medium):
                found.append(f"{where}: '{claim.concept}' does not apply to {work.medium}")
        elements = [e for i in work.influenced_by for e in i.elements]
        for claim in [*work.uses, *work.influenced_by, *elements]:
            if claim.source is not None and claim.source not in graph.sources:
                found.append(f"{where}: unknown source '{claim.source}'")
        for claim in work.influenced_by:
            source = graph.sources.get(claim.source)
            if claim.evidence is Evidence.CODE and source and source.kind is not SourceKind.CODE:
                found.append(f"{where}: evidence 'code' needs a source of kind 'code', "
                             f"not '{source.id}'")
        for claim in [*work.uses, *work.influenced_by]:
            if claim.since is not None and claim.since not in versions:
                found.append(f"{where}: unknown version '{claim.since}'")

        links = Counter((i.target, i.kind) for i in work.influenced_by)
        found += [f"{where}: lists '{t}' twice, put the elements under one link"
                  for (t, _), n in links.items() if n > 1]
        for claim in work.influenced_by:
            if claim.maker is not None:
                if claim.maker not in graph.makers:
                    found.append(f"{where}: influenced by unknown maker '{claim.maker}'")
                continue
            target = graph.works.get(claim.work)
            if target is None:
                found.append(f"{where}: influenced by unknown work '{claim.work}'")
                continue
            if target.id == work.id:
                found.append(f"{where}: cannot influence itself")
            when = versions.get(claim.since, work.versions[0].date)
            if _is_after(target.versions[0].date, when):
                found.append(f"{where}: '{target.id}' is later, so it cannot be an influence")

    # Following variant_of is only safe once every concept is known to exist.
    return found or _element_problems(graph)


def _speaker_problems(graph: Graph, work: Work) -> list[str]:
    """First-hand claims have to come from someone credited on the work.

    If the credits give a concept to somebody else, the speaker was only in the room.
    """
    found = []
    elements = [e for i in work.influenced_by for e in i.elements]
    for claim in [*work.uses, *work.influenced_by, *elements]:
        if claim.said_by is None:
            continue
        where = f"work {work.id}: '{claim.said_by}'"
        if claim.said_by not in {c.maker for c in work.makers}:
            found.append(f"{where} is not credited on it, so the evidence is 'reported'")
        elif claim.evidence is Evidence.MAKER and not isinstance(claim, Influence):
            owners = {c.maker for c in work.makers if claim.concept in graph.made(c.maker, work.id)}
            if owners and claim.said_by not in owners:
                found.append(f"{where} is not who '{claim.concept}' is credited to, "
                             "so the evidence is 'team'")
    return found


def _element_problems(graph: Graph) -> list[str]:
    """Credits and elements have to match what the works are tagged with.

    An inferred element must also be in the origin. When the origin is a maker,
    that means an earlier work which credits them with it.
    """
    found = []
    for work in graph.works.values():
        found += _speaker_problems(graph, work)
        for credit in work.makers:
            if credit.concepts not in (None, "all"):
                found += [f"work {work.id}: credits '{credit.maker}' with '{c}', "
                          "which is not in 'uses'"
                          for c in credit.concepts if c not in graph.concepts_of(work.id)]
        for link in work.influenced_by:
            if link.work:
                passed_on = graph.concepts_of(link.work)
            else:
                passed_on = {
                    c for w in graph.works.values()
                    if w.id != work.id
                    and not _is_after(w.versions[0].date, work.versions[-1].date)
                    for c in graph.made(link.maker, w.id)
                }
            for element in link.elements:
                where = f"work {work.id}: element '{element.concept}' from '{link.target}'"
                if element.concept not in graph.concepts_of(work.id):
                    found.append(f"{where} is not in this work's own 'uses'")
                elif element.evidence is Evidence.INFERRED and element.concept not in passed_on:
                    found.append(f"{where} is inferred, so tag or credit it there too, "
                                 "or cite a source")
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

    works = records(root / "stubs.yaml", Work)
    for path in sorted((root / "works").glob("*.yaml")):
        works += records(path, Work)
    graph = Graph(
        works=_index(works, "work"),
        concepts=_index(records(root / "concepts.yaml", Concept), "concept"),
        sources=_index(records(root / "sources.yaml", Source), "source"),
        makers=_index(records(root / "makers.yaml", Maker), "maker"),
    )
    if found := problems(graph):
        raise DataError("\n".join(found))
    return graph

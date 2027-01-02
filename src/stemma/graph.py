"""Load data/ into memory, check rules that span records, and query it."""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import yaml

from .schema import (Claim, Concept, Credit, Depiction, Element, Entity, EntityKind, Evidence, Influence,
                     InfluenceKind, Maker, Medium, Origin, PartLink, Review, Series, Source, SourceKind,
                     Support, Uses, Unreleased, Version, Work, date_bounds)


class DataError(Exception):
    pass


@dataclass
class Reach:
    """An influence that leads back to a maker."""

    work: Work
    link: Influence
    took: dict[str, Evidence]  # what of theirs was taken, and how well both steps are known
    evidence: Evidence
    disputed: bool


def weakest(*grades: Evidence) -> Evidence:
    return max(grades, key=lambda e: e.rank)


def strongest(grades) -> Evidence:
    return min(grades, key=lambda e: e.rank)


@dataclass
class Graph:
    works: dict[str, Work]
    concepts: dict[str, Concept]
    sources: dict[str, Source]
    makers: dict[str, Maker]
    entities: dict[str, Entity] = field(default_factory=dict)
    series: dict[str, Series] = field(default_factory=dict)
    reviews: list[Review] = field(default_factory=list)

    @cached_property
    def _reviewed(self) -> dict[int, str]:
        """When each claim and concept was last reviewed, by the `id()` of the record."""
        claims = {(r.work, mark): r.reviewed for r in self.reviews for mark in r.claims}
        concepts = {mark: r.reviewed for r in self.reviews for mark in r.concepts}
        found = {id(claim): claims.get((w.id, mark))
                 for w in self.works.values() for mark, _, claim in w.marks}
        return found | {id(c): concepts.get(c.mark) for c in self.concepts.values()}

    def reviewed(self, record: Claim | Concept) -> str | None:
        """The day the owner reviewed a claim or concept as it is now, if they have."""
        return self._reviewed[id(record)]

    def unreviewed(self) -> dict[str, int]:
        """Works with claims nobody has reviewed yet, and how many."""
        found = Counter(w.id for w in self.works.values() for c in w.claims if not self.reviewed(c))
        return dict(found.most_common())

    def ancestors(self, concept_id: str) -> list[str]:
        """The concept followed by everything it is a variant of."""
        chain = []
        current = concept_id
        while current is not None and current not in chain:
            chain.append(current)
            current = self.concepts[current].variant_of
        return chain

    def concepts_of(self, work_id: str, by: float = math.inf,
                    origin: Origin | None = None) -> set[str]:
        """What the work has, variants included, leaving out what it certainly got after `by`.

        `origin` narrows that to the versions and the character it names.
        """
        work = self.works[work_id]
        return {c for u in _within(work, origin) if earliest(work, u.since) <= by
                for c in self.ancestors(u.concept)}

    def drew_on(self, link: Influence) -> str | None:
        """What a link says it drew from, in words: 'Gordon Freeman, until Season 2, 2019'."""
        if not link.origin:
            return None
        name = self.entities[link.origin.entity].name if link.origin.entity else None
        return ", ".join(filter(None, [name, self.works[link.work].spelled(link.origin)]))

    def shown_by(self, entity_id: str, concept_id: str, besides: str) -> list[str]:
        """Other works whose version of an entity has a concept."""
        return [w.id for w in self.works.values() if w.id != besides
                for d in w.depicts if d.entity == entity_id
                for u in d.uses if concept_id in self.ancestors(u.concept)]

    def credits_for(self, work_id: str, maker_id: str, concept_id: str,
                    origin: Origin | None = None) -> list[Credit]:
        """The credits that make a concept of a work this maker's.

        A work can have several kinds of a broad concept. That one is theirs only if
        every kind is, because otherwise nobody can say whose was meant. `origin` can
        leave fewer kinds to choose from.
        """
        work = self.works[work_id]
        kinds = {u.concept for u in _within(work, origin) if concept_id in self.ancestors(u.concept)}
        held = [c for c in work.makers if c.maker == maker_id and c.concepts]
        found = []
        for kind in kinds:
            covering = [c for c in held
                        if c.concepts == "all" or set(c.concepts) & {*self.ancestors(kind)}]
            if not covering:
                return []
            found.append(min(covering, key=lambda c: c.evidence.rank))
        return found

    def made(self, maker_id: str, work_id: str, by: float = math.inf) -> set[str]:
        """The work's concepts credited to this maker, variants included."""
        return {c for c in self.concepts_of(work_id, by) if self.credits_for(work_id, maker_id, c)}

    def reach(self, maker_id: str) -> list[Reach]:
        """Influences on other works that lead back to this maker, and through what.

        Either the source names them, or the work it names passed on something
        they are credited with. A link that does not say what was taken only
        counts if the whole work is theirs. Both steps have to hold, so the result
        is graded by the weaker one.
        """
        found = []
        for work in self.works.values():
            for link in work.influenced_by:
                if link.kind is InfluenceKind.RELEASE:
                    continue
                took, disputed = {}, link.disputed
                for element in link.elements:
                    credits = []
                    if link.work:
                        credits = self.credits_for(link.work, maker_id, element.concept,
                                                   link.origin)
                        if not credits:
                            continue
                    elif link.maker != maker_id:
                        continue
                    took[element.concept] = weakest(element.evidence, *(c.evidence for c in credits))
                    disputed |= element.disputed or any(c.disputed for c in credits)
                if link.maker == maker_id:
                    found.append(Reach(work, link, took, link.evidence, disputed))
                elif link.work:
                    whole = [c for c in self.works[link.work].makers
                             if c.maker == maker_id and c.concepts == "all"]
                    grades = [weakest(link.evidence, c.evidence) for c in whole]
                    if grades or took:
                        disputed |= any(c.disputed for c in whole)
                        found.append(Reach(work, link, took,
                                           strongest([*grades, *took.values()]), disputed))
        return sorted(found, key=lambda r: (date_bounds(r.work.date), r.work.id))

    def lineage(self, work_id: str, weakest: Evidence = Evidence.REPORTED
                ) -> list[tuple[Work, Influence]]:
        """Every influence behind a work, all the way back, latest work first.

        A work only passes on what it had when the later one drew from it, so each
        step back carries the latest day that could have been, and the versions and
        character it drew from if the link says. A maker or a series ends the trail,
        because neither says which works mattered. So does a real person.
        """
        def visible(work: Work, by: float, last: float, entity: str | None) -> list[Influence]:
            return [i for i in work.influenced_by
                    if i.kind is not InfluenceKind.RELEASE
                    and i.evidence.rank <= weakest.rank
                    and earliest(work, i.since) <= by and work.span(i)[0] <= last
                    # What shaped another character did not come along with this one.
                    and (None in (entity, i.entity) or entity == i.entity)
                    and (i.work is None or reachable(self.works[i.work], i) <= by)]

        # Two paths can meet at one work and each see a different side of it.
        found, seen, queue = {}, set(), [(work_id, math.inf, math.inf, None)]
        while queue:
            if (view := queue.pop()) in seen:
                continue
            seen.add(view)
            work, by = self.works[view[0]], view[1]
            for link in visible(work, *view[1:]):
                found[id(link)] = work, link
                if link.work:
                    last = self.works[link.work].span(link.origin)[1]
                    queue.append((link.work, min(by, latest(work, link.since)), last,
                                  link.origin and link.origin.entity))

        def order(row):
            work, link = row
            origin = self.works.get(link.work)
            return (-earliest(work), work.id, -earliest(origin) if origin else math.inf, link.target)

        return sorted(found.values(), key=order)

    def unquoted_paywalls(self) -> list[tuple[str, str]]:
        """Claims resting on a paywalled source with no saved copy and no quote."""
        found = set()
        for work in self.works.values():
            for support in (s for claim in work.claims for s in claim.support):
                source = self.sources.get(support.source)
                if source and source.paywalled and not source.archived and not support.quote:
                    found.add((work.id, source.id))
        return sorted(found)

    def unchecked(self) -> dict[str, int]:
        """Sources with quotes nobody has matched to the page yet, and how many."""
        found = {(s.source, s.quote) for w in self.works.values() for c in w.claims
                 for s in c.support if s.quote and not s.checked}
        return dict(Counter(source for source, _ in sorted(found)).most_common())

    def repeats(self, support: Support) -> bool:
        """Whether its source only passes on another one."""
        return support.secondhand or self.sources[support.source].kind is SourceKind.ENCYCLOPEDIA

    def lone_source(self, claim: Claim) -> str | None:
        """The one source a claim rests on, if it needs a second.

        The people on a work, and the work itself, are the best source there is, so their
        word is enough. A report or a critic's reading needs somebody else to agree. A
        source that repeats another, or is by the same author, is not somebody else.
        """
        backing = [s for s in claim.support if not s.disputes]
        if isinstance(claim, Credit) and claim.concepts:
            backing = [s for s in backing if s.evidence is not Evidence.CREDITS]
        if isinstance(claim, Influence):  # whoever says what was taken says that something was
            backing += [s for e in [*claim.elements, *claim.parts] for s in e.support
                        if not s.disputes and s.evidence is not Evidence.INFERRED]
        if any(s.evidence.rank < Evidence.REPORTED.rank for s in backing):
            return None
        own = [s.source for s in backing if s.source and not self.repeats(s)]
        voices = {self.sources[s].author or s for s in own}
        return own[0] if len(voices) == 1 else None

    def lone_sources(self) -> dict[str, int]:
        """Sources that a claim rests on alone when it needs a second, and how many do."""
        return dict(Counter(source for w in self.works.values() for c in w.claims
                            if (source := self.lone_source(c))).most_common())

    def unsourced(self) -> int:
        """How many claims are only a contributor's own reading of the work."""
        return sum(not any(s.source and not s.disputes for s in c.support)
                   for w in self.works.values() for c in w.claims)

    def untraced(self) -> dict[str, int]:
        """Sources that only repeat another one, and how many claims rest on nothing better."""
        found = Counter()
        for work in self.works.values():
            for claim in work.claims:
                cited = [s for s in claim.support if s.source and not s.disputes]
                if cited and all(self.repeats(s) for s in cited):
                    found.update({s.source for s in cited})
        return dict(found.most_common())

    def sources_for(self, work_id: str) -> list[Source]:
        """Everything that discusses, compares or is cited by a work, oldest first."""
        cited = {s.source for c in self.works[work_id].claims for s in c.support}
        # A source about someone's influences is about both works.
        cited |= {s.source for w in self.works.values() for i in w.influenced_by
                  if i.work == work_id for c in [i, *i.elements, *i.parts] for s in c.support}
        found = [s for s in self.sources.values()
                 if s.id in cited or work_id in s.about or any(work_id in c for c in s.compares)]
        return sorted(found, key=lambda s: (s.published is None,
                                            date_bounds(s.published) if s.published else (), s.id))

    def weights(self) -> dict[str, float]:
        """How much sharing each concept says, from how rare it is.

        Rarity is log(all works / works that have it). A variant only adds what its
        parents have not already counted, so putting a parent above a concept does
        not make it worth more.
        """
        pool = [w for w in self.works.values() if not w.stub]
        counts = Counter(c for w in pool for c in self.concepts_of(w.id))
        rarity = {c: math.log(len(pool) / n) for c, n in counts.items()}
        return {
            c: max(0.0, rarity[c] - max((rarity[p] for p in self.ancestors(c)[1:]), default=0.0))
            for c in rarity
        }

    def neighbors(
        self, work_id: str, medium: Medium | None = None
    ) -> list[tuple[str, float, set[str]]]:
        """Other works by weighted Jaccard: shared weight over combined weight.

        The medium only filters the list. Works in one medium come out close by
        themselves when they share concepts that only that medium has.
        """
        if self.works[work_id].stub:
            raise DataError(f"{work_id} is a stub, so its concepts are not complete enough to compare")
        weights = self.weights()
        mine = self.concepts_of(work_id)
        result = []
        for other in self.works.values():
            if other.stub or other.id == work_id or medium not in (None, *other.media):
                continue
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

    def namesakes(self) -> list[list[str]]:
        """Makers and real people who share a name: one person entered twice, or two who
        need telling apart. A person who says which maker they are is settled.
        """
        same = defaultdict(list)
        for maker in self.makers.values():
            same[_plain(maker.name)].append(maker.id)
        for entity in self.entities.values():
            if entity.kind is EntityKind.PERSON and not entity.maker:
                same[_plain(entity.name)].append(f"{entity.id} (person)")
        return [ids for ids in same.values() if len(ids) > 1]

    def unconsidered(self, work_id: str) -> list[str]:
        """Concepts a work may be missing only because nobody has looked.

        Those are the ones added since somebody last went through the list for it. A
        stub is left out, because being one already says so.
        """
        work = self.works[work_id]
        if work.stub:
            return []
        has = self.concepts_of(work_id)
        return [c.id for c in self.concepts.values()
                if c.id not in has and (work.considered is None or c.added > work.considered)]

    def merge_candidates(self) -> list[list[str]]:
        """Concepts used by exactly the same works (two or more).

        The atomicity test is that two concepts are separate only if some work
        has one without the other. These have not passed it yet.
        """
        users = defaultdict(set)
        for work in self.works.values():
            if work.stub:  # what it lacks may only be untagged
                continue
            for concept in self.concepts_of(work.id):
                users[concept].add(work.id)
        groups = defaultdict(list)
        for concept, works in users.items():
            if len(works) > 1:
                groups[frozenset(works)].append(concept)
        return sorted(sorted(g) for g in groups.values() if len(g) > 1)


def _plain(name: str) -> str:
    """A name without the differences in case and spacing that do not matter."""
    return " ".join(name.casefold().split())


def _version_dates(work: Work, since: str | None) -> list[str]:
    """The dates a claim could start from: one version, or any if nobody says which."""
    made = [work.created] if work.created and since is None else []
    return made + [v.date for v in work.versions if since in (None, v.id)] or [work.date]


def earliest(work: Work, since: str | None = None) -> int:
    return min(date_bounds(d)[0] for d in _version_dates(work, since))


def latest(work: Work, since: str | None = None) -> int:
    return max(date_bounds(d)[1] for d in _version_dates(work, since))


def _within(work: Work, origin: Origin | None) -> list[Uses]:
    """The concepts somebody could have met in the versions and the character they drew from.

    What the whole work has may be the character's too. What another character has is not.
    """
    if origin is None:
        return work.tagged
    others = {id(u) for d in work.depicts if origin.entity not in (None, d.entity) for u in d.uses}
    return [u for u in work.tagged if id(u) not in others and work.overlap(u, origin)]


def reachable(origin: Work, link: Influence) -> int:
    """The first day this link could have been made: when what it took existed."""
    made = {p.id: p.created for p in origin.parts}
    start = None
    if link.origin:
        start = link.origin.since or next(
            (d.since for d in origin.depicts if d.entity == link.origin.entity), None)
    there = earliest(origin, start)
    return max((date_bounds(made[p.part])[0] if made.get(p.part) else there
                for p in link.parts), default=there)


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
            seen.add(parent)
            parent = graph.concepts[parent].variant_of

    found += [f"entity {e.id}: unknown maker '{e.maker}'"
              for e in graph.entities.values() if e.maker and e.maker not in graph.makers]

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
        for what, made in [("it", work.created), *((f"part '{p.id}'", p.created) for p in work.parts)]:
            if made and work.versions and _is_after(made, work.versions[-1].date):
                found.append(f"{where}: {what} was created after it came out")
        found += [f"{where}: duplicate part id '{p}'"
                  for p, n in Counter(p.id for p in work.parts).items() if n > 1]
        if len(set(work.media)) < len(work.media):
            found.append(f"{where}: lists a medium twice")
        versions = {v.id for v in work.versions}
        found += [f"{where}: '{s.name}' was searched for in unknown version '{s.version}'"
                  for s in work.nothing_found if s.version and s.version not in versions]
        found += [f"{where}: lists the search for '{name}' twice, so keep the latest"
                  for (name, _), n in Counter((_plain(s.name), s.version)
                                              for s in work.nothing_found).items() if n > 1]
        explained = {(_plain(graph.entities[i.entity].name), version)
                     for i in work.influenced_by if i.entity in graph.entities
                     for version in (None, i.since)}
        found += [f"{where}: '{s.name}' has an influence, so remove it from 'nothing_found'"
                  for s in work.nothing_found if (_plain(s.name), s.version) in explained]
        if work.stub:
            found += [f"{where}: is a stub, so '{u.concept}' needs a source"
                      for u in work.tagged if not any(s.source and not s.disputes for s in u.support)]
            if work.considered:
                found.append(f"{where}: somebody went through its concepts, so remove 'stub'")
        if not work.stub and not work.tagged:
            found.append(f"{where}: needs at least one concept, or 'stub: true'")
        used = Counter(u.concept for u in work.uses)
        # An idea can be dropped and come back, but not be there twice at once.
        found += [f"{where}: uses '{a.concept}' twice" for n, a in enumerate(work.uses)
                  if any(a.concept == b.concept and work.overlap(a, b) for b in work.uses[:n])]

        found += [f"{where}: unknown maker '{c.maker}'"
                  for c in work.makers if c.maker not in graph.makers]
        if any(c.concepts == "all" for c in work.makers) and (
                work.crew or len({c.maker for c in work.makers}) > 1):
            found.append(f"{where}: 'concepts: all' is for a sole author, but others are credited")
        for claim in [*work.tagged, *(u for d in work.depicts for u in d.lacks)]:
            if claim.concept not in graph.concepts:
                found.append(f"{where}: unknown concept '{claim.concept}'")
        for link in work.influenced_by:
            found += [f"{where}: unknown concept '{c}'" for e in link.elements
                      for c in (e.concept, e.here) if c not in graph.concepts]
            taken = Counter((e.concept, e.here) for e in link.elements)
            found += [f"{where}: takes '{c}' from '{link.target}' twice"
                      for (c, _), n in taken.items() if n > 1]
        for support in (s for claim in work.claims for s in claim.support):
            source = graph.sources.get(support.source)
            if support.source is not None and source is None:
                found.append(f"{where}: unknown source '{support.source}'")
            if support.evidence is Evidence.CODE and source and source.kind is not SourceKind.CODE:
                found.append(f"{where}: evidence 'code' needs a source of kind 'code', "
                             f"not '{source.id}'")
        shown = Counter(d.entity for d in work.depicts)
        found += [f"{where}: unknown entity '{e}'" for e in shown if e not in graph.entities]
        found += [f"{where}: depicts '{e}' twice" for e, n in shown.items() if n > 1]
        for d in work.depicts:
            who = f"{where}: '{d.entity}'"
            listed = Counter(u.concept for u in [*d.uses, *d.lacks])
            found += [f"{who} lists '{c}' twice" for c, n in listed.items() if n > 1]
            found += [f"{who} already has '{u.concept}', so remove it from the work's 'uses'"
                      for u in d.uses if u.concept in used]
            if all(c in graph.concepts for c in listed):
                found += [f"{who} lacks '{u.concept}', but no other work's version has it"
                          for u in d.lacks if not graph.shown_by(d.entity, u.concept, work.id)]
        lacks = [u for d in work.depicts for u in d.lacks]
        for claim in [*work.tagged, *work.depicts, *lacks, *work.influenced_by, *work.makers]:
            ends = claim.since, getattr(claim, "until", None)
            found += [f"{where}: unknown version '{v}'" for v in ends if v and v not in versions]
            first, last = work.span(claim)
            if first > last:
                found.append(f"{where}: '{claim.until}' comes before '{claim.since}'")
        entities = {d.entity: d for d in work.depicts}
        inside = [(d, u, u.concept) for d in work.depicts for u in [*d.uses, *d.lacks]]
        for link in work.influenced_by:
            if link.entity in entities:
                inside.append((entities[link.entity], link, link.target))
            elif link.entity:
                found.append(f"{where}: an influence is about '{link.entity}', "
                             "which is not in 'depicts'")
        for depiction, claim, what in inside:
            (first, last), (start, end) = work.span(depiction), work.span(claim)
            if start < first or start > last or end < start or (
                    hasattr(claim, "until") and end > last):
                found.append(f"{where}: '{what}' is outside the versions "
                             f"that '{depiction.entity}' is in")

        links = Counter((i.target, i.kind, i.since, i.entity, str(i.origin)) for i in work.influenced_by)
        found += [f"{where}: lists '{t}' twice, put the elements and sources under one link"
                  for (t, *_), n in links.items() if n > 1]
        for claim in work.influenced_by:
            if claim.maker is not None:
                if claim.maker not in graph.makers:
                    found.append(f"{where}: influenced by unknown maker '{claim.maker}'")
                continue
            if claim.series is not None:
                if claim.series not in graph.series:
                    found.append(f"{where}: influenced by unknown series '{claim.series}'")
                continue
            if claim.person is not None:
                known = graph.entities.get(claim.person)
                if known is None:
                    found.append(f"{where}: influenced by unknown person '{claim.person}'")
                elif known.kind is not EntityKind.PERSON:
                    found.append(f"{where}: '{claim.person}' is not a real person, so name the "
                                 "work they are from, and put them in 'origin'")
                continue
            target = graph.works.get(claim.work)
            if target is None:
                found.append(f"{where}: influenced by unknown work '{claim.work}'")
                continue
            if target.id == work.id:
                found.append(f"{where}: cannot influence itself")
            for owner, ids in ((target, [p.part for p in claim.parts]),
                               (work, [p.became for p in claim.parts if p.became])):
                known = {p.id for p in owner.parts}
                found += [f"{where}: '{owner.id}' has no part '{p}'" for p in ids if p not in known]
            if claim.origin:
                found += _origin_problems(where, target, claim.origin)
            pairs = Counter((p.part, p.became) for p in claim.parts)
            found += [f"{where}: takes part '{p}' from '{target.id}' twice"
                      for (p, _), n in pairs.items() if n > 1]
            # A soundtrack can come out before its film, so a release has no order.
            too_late = reachable(target, claim) > latest(work, claim.since)
            if claim.kind is not InfluenceKind.RELEASE and too_late:
                found.append(f"{where}: '{target.id}' is later, so it cannot be an influence")

    # Following variant_of is only safe once every concept is known to exist.
    return found or _element_problems(graph)


def _origin_problems(where: str, work: Work, origin: Origin) -> list[str]:
    """What an influence says it drew from has to be there in the earlier work."""
    known = {v.id for v in work.versions}
    if unknown := [v for v in (origin.since, origin.until) if v and v not in known]:
        return [f"{where}: '{work.id}' has no version '{v}'" for v in unknown]
    first, last = work.span(origin)
    if first > last:
        return [f"{where}: '{origin.until}' comes before '{origin.since}' in '{work.id}'"]
    if origin.entity:
        depiction = next((d for d in work.depicts if d.entity == origin.entity), None)
        if depiction is None:
            return [f"{where}: '{work.id}' does not depict '{origin.entity}'"]
        if not work.overlap(depiction, origin):
            return [f"{where}: '{origin.entity}' is not in those versions of '{work.id}'"]
    return []


def _speaker_problems(graph: Graph, work: Work) -> list[str]:
    """First-hand claims have to come from someone credited on the work.

    Only whoever made a part speaks as its maker. A sole author, a lead or the studio
    speaks for the work as a whole, and for parts that are not credited to anybody else.

    Roles can change hands. What counts is who held them when the thing came in, or
    anyone who ever did if nobody says when that was.
    """
    crew = {c.maker for c in work.makers}
    # What was taken came in when the work drew from it.
    link_of = {id(e): i for i in work.influenced_by for e in [*i.elements, *i.parts]}

    def then(claim: Claim, credit: Credit) -> bool:
        """Whether the credit held when the claim's subject came in."""
        start = work.span(link_of.get(id(claim), claim))[0]
        first, last = work.span(credit)
        return start == -math.inf or first <= start <= last

    def leads(claim: Claim, who: str) -> bool:
        studio = who in graph.makers and graph.makers[who].studio
        return any(c.maker == who and (studio or c.led or c.concepts == "all") and then(claim, c)
                   for c in work.makers)

    def is_maker(claim: Claim, who: str, concept: str) -> bool:
        kinds = {u.concept for u in work.tagged if concept in graph.ancestors(u.concept)}
        taken = any(graph.made(m, work.id) & kinds for m in crew)
        own = any(then(claim, c) for c in graph.credits_for(work.id, who, concept))
        return own or (not taken and leads(claim, who))

    def allowed(claim: Claim, who: str) -> tuple[bool, str]:
        if isinstance(claim, Credit):
            return True, ""  # checked on the credit itself
        if isinstance(claim, Uses):
            return is_maker(claim, who, claim.concept), f"who '{claim.concept}' is credited to"
        if isinstance(claim, Element):
            return is_maker(claim, who, claim.here), f"who '{claim.here}' is credited to"
        needed = "its sole author, a lead or its studio"
        if work.span(claim)[0] > -math.inf:
            needed += " at the time"
        if isinstance(claim, (PartLink, Depiction, Version, Unreleased)):
            return leads(claim, who), needed
        return (leads(claim, who) or any(is_maker(e, who, e.here) for e in claim.elements),
                needed)

    found = []
    for claim in work.claims:
        for support in claim.support:
            who = support.said_by
            if who is None:
                continue
            where = f"work {work.id}: '{who}'"
            if who not in crew:
                found.append(f"{where} is not credited on it, so the evidence is 'reported'")
            elif not any(c.maker == who and work.overlap(c, link_of.get(id(claim), claim))
                         for c in work.makers):
                found.append(f"{where} was not credited on it at the time, "
                             "so the evidence is 'reported'")
            elif support.evidence is Evidence.MAKER:
                ok, needed = allowed(claim, who)
                if not ok:
                    found.append(f"{where} is not {needed}, so the evidence is 'team'")
    return found


def _element_problems(graph: Graph) -> list[str]:
    """Credits and elements have to match what the works are tagged with.

    An inferred element must also be in the origin, by the time this work drew from
    it. When the origin is a maker, that means a work which credits them with it.
    """
    found = []
    for work in graph.works.values():
        found += _speaker_problems(graph, work)
        for credit in work.makers:
            if credit.concepts not in (None, "all"):
                found += [f"work {work.id}: credits '{credit.maker}' with '{c}', "
                          "which is not in 'uses'"
                          for c in credit.concepts if c not in graph.concepts_of(work.id)]
                last = work.span(credit)[1]
                for c in credit.concepts:
                    starts = [work.span(u)[0] for u in work.tagged
                              if c in graph.ancestors(u.concept)]
                    if starts and min(starts) > last:
                        found.append(f"work {work.id}: credits '{credit.maker}' with '{c}', "
                                     "which came in after they left")
        for link in work.influenced_by:
            by = latest(work, link.since)
            if link.work:
                passed_on = graph.concepts_of(link.work, by, link.origin)
            elif link.series or link.person:
                passed_on = set()  # there is no one work that can show it
            else:
                passed_on = {c for w in graph.works.values()
                             if w.id != work.id and earliest(w) <= by
                             for c in graph.made(link.maker, w.id, by)}
            for element in link.elements:
                where = f"work {work.id}: element '{element.here}' from '{link.target}'"
                if element.here not in graph.concepts_of(work.id):
                    found.append(f"{where} is not in this work's own 'uses'")
                elif element.here not in graph.concepts_of(work.id, by):
                    found.append(f"{where} only came in after the version that drew from it")
                elif element.evidence is Evidence.INFERRED and element.concept not in passed_on:
                    found.append(f"{where} is inferred, so tag or credit '{element.concept}' "
                                 "there too, by the time this work drew from it, or cite a source")
    return found


class _Loader(yaml.SafeLoader):
    """YAML keeps only the last of two sections with one name. This refuses them."""

    def construct_mapping(self, node, deep=False):
        keys = [key.value for key, _ in node.value]
        if repeated := [k for k, n in Counter(keys).items() if n > 1]:
            raise yaml.YAMLError(f"line {node.start_mark.line + 1}: "
                                 f"'{repeated[0]}' appears twice in one record")
        return super().construct_mapping(node, deep)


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
            raw = yaml.load(path.read_text(encoding="utf-8"), _Loader) or []
            return [model.model_validate(r) for r in (raw if isinstance(raw, list) else [raw])]
        except (OSError, ValueError, yaml.YAMLError) as error:
            raise DataError(f"{path}: {error}") from error

    works = records(root / "stubs.yaml", Work)
    for path in sorted((root / "works").iterdir()):
        if path.suffix != ".yaml":
            raise DataError(f"{path}: works are read from .yaml files only")
        found = records(path, Work)
        if [w.id for w in found] != [path.stem]:
            raise DataError(f"{path}: should hold one work, with the id '{path.stem}'")
        works += found
    graph = Graph(
        works=_index(works, "work"),
        concepts=_index(records(root / "concepts.yaml", Concept), "concept"),
        sources=_index(records(root / "sources.yaml", Source), "source"),
        makers=_index(records(root / "makers.yaml", Maker), "maker"),
        entities=_index(records(root / "entities.yaml", Entity), "entity"),
        series=_index(records(root / "series.yaml", Series), "series"),
        reviews=records(root / "reviews.yaml", Review),
    )
    if found := problems(graph):
        raise DataError("\n".join(found))
    return graph

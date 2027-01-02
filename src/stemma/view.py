"""Work out the plain graph from the evidence, and write it as a clickable page.

The drawing has one line per claim. What each claim rests on goes along with it,
for the side panel.
"""

import json
from collections import Counter
from pathlib import Path

from .graph import Graph
from .schema import date_bounds, years

TEMPLATE = Path(__file__).with_name("view.html")


def plain_graph(graph: Graph) -> dict:
    """Works, concepts, entities and makers as nodes, and each claim as one line between two.

    Lines point the way the data does: from a work to what it uses or drew from.
    """
    nodes, lines = [], []

    def names(concepts):
        return sorted(graph.concepts[c].name for c in concepts)

    def took(element):
        name = graph.concepts[element.concept].name
        after = f" (became {graph.concepts[element.became].name})" if element.became else ""
        return name + after

    def role(credit, work):
        when = work.spelled(credit)
        return f"{credit.role} ({when})" if when else credit.role

    def claim(record, work):
        """What a claim rests on: every source for it and against it."""
        lone = graph.lone_source(record) is not None
        return {"evidence": record.evidence, "disputed": record.disputed,
                "reviewed": graph.reviewed(record) is not None, "span": work.spelled(record),
                "support": [s.model_dump(exclude={"said_by"}) | {"grade": s.grade, "lone": lone and not s.disputes}
                            | {"said_by": graph.makers[s.said_by].name if s.said_by else None,
                               # Two people can share a name, so only this says who it was.
                               "speaker": f"maker-{s.said_by}" if s.said_by else None}
                            for s in record.support]}

    def searches(work):
        """Names searched for without result, together if it was the same day and version."""
        labels, groups = {v.id: v.label for v in work.versions}, {}
        for s in work.nothing_found:
            groups.setdefault((s.searched, labels.get(s.version)), []).append(s.name)
        return [{"searched": day, "version": version, "names": found}
                for (day, version), found in groups.items()]

    def when(work):
        """The first and last year it was made in, or came out if nobody says more."""
        first, last = date_bounds(work.created or work.date)
        return [first // 10000, last // 10000]

    for work in graph.works.values():
        here = f"work-{work.id}"
        nodes.append({"id": here, "kind": "work", "name": work.name, "media": work.media,
                      "year": years(work.date),
                      "created": years(work.created) if work.created else None,
                      "when": when(work), "text": work.description,
                      "stub": work.stub, "unconsidered": len(graph.unconsidered(work.id)),
                      "claimed": len(work.claims),
                      "unreviewed": sum(not graph.reviewed(c) for c in work.claims),
                      "nothingFound": searches(work),
                      "unreleased": claim(work.unreleased, work) if work.unreleased else None,
                      "aka": list(dict.fromkeys(v.known_as for v in work.versions
                                                if v.known_as not in (None, work.name))),
                      # A plain date says nothing that the year above it does not.
                      "versions": [{"name": v.label, **(claim(v, work) if v.support else {"support": []})}
                                   for v in work.versions]
                      if any(v.name or v.known_as or v.support for v in work.versions) else [],
                      "parts": [p.model_dump(exclude_none=True) for p in work.parts]})
        leads = {c.maker: (c.since, c.until) for c in work.makers if c.led}
        # One lead can follow another. They shared it only if they held it together.
        held_by = Counter(leads.values())
        # A credit can be repeated for a second role, but it is still one line.
        credits = {}
        for credit in work.makers:
            credits.setdefault(credit.maker, []).append(credit)
        lines += [{"from": here, "to": f"maker-{maker}", "type": "made",
                   "detail": ", ".join(role(c, work) for c in held if c.role),
                   "led": None if maker not in leads else
                   "shared the lead" if held_by[leads[maker]] > 1 else "led the work",
                   "credited": names(graph.made(maker, work.id)),
                   "claims": [claim(c, work) for c in held]}
                  for maker, held in credits.items()]
        if work.crew:
            # One node however many there are, so a cast of thousands stays readable.
            total = len({n for c in work.crew for n in c.names})
            nodes.append({"id": f"crew-{work.id}", "kind": "maker", "name": f"Crew of {total:,}",
                          "crew": [{"role": c.role, "names": c.names, **claim(c, work)}
                                   for c in work.crew]})
            lines.append({"from": here, "to": f"crew-{work.id}", "type": "made"})
        # A concept can be the whole work's or one entity's, but it is one line either way.
        holders = {}
        for use, entity in [*((u, None) for u in work.uses),
                            *((u, d.entity) for d in work.depicts for u in d.uses)]:
            holders.setdefault(use.concept, []).append((use, entity))
        lines += [{"from": here, "to": f"concept-{concept}", "type": "uses",
                   "through": [f"entity-{e}" for _, e in held if e],
                   "claims": [claim(u, work) | ({"name": graph.entities[e].name}
                                                if e and len(held) > 1 else {}) for u, e in held]}
                  for concept, held in holders.items()]
        lines += [{"from": here, "to": f"entity-{d.entity}", "type": "depicts",
                   "detail": d.description, "claims": [claim(d, work)],
                   **{key: [{"concept": f"concept-{u.concept}", **claim(u, work)} for u in held]
                      for key, held in (("has", d.uses), ("lacks", d.lacks))}}
                  for d in work.depicts]
        for link in work.influenced_by:
            target = (f"work-{link.work}" if link.work else f"maker-{link.maker}" if link.maker
                      else f"series-{link.series}" if link.series else f"entity-{link.person}")
            lines.append({"from": here, "to": target, "type": "influence", "how": link.kind,
                          "about": f"entity-{link.entity}" if link.entity else None,
                          "drew": graph.drew_on(link),
                          "source": f"entity-{link.origin.entity}"
                          if link.origin and link.origin.entity else None,
                          "took": [took(e) for e in link.elements],
                          "claims": [claim(link, work)],
                          "elements": [{"name": took(e),
                                        **claim(e, work)} for e in link.elements],
                          "parts": [{"part": p.part, "became": p.became, "change": p.change,
                                     **claim(p, work)} for p in link.parts]})
    for concept in graph.concepts.values():
        here = f"concept-{concept.id}"
        nodes.append({"id": here, "kind": "concept", "name": concept.name,
                      "text": concept.definition, "unreviewed": not graph.reviewed(concept)})
        if concept.variant_of:
            lines.append({"from": here, "to": f"concept-{concept.variant_of}",
                          "type": "variant"})
    nodes += [{"id": f"entity-{e.id}", "kind": "entity", "name": e.name, "sort": e.kind,
               "text": e.description, "maker": f"maker-{e.maker}" if e.maker else None} for e in graph.entities.values()]
    nodes += [{"id": f"series-{s.id}", "kind": "series", "name": s.name, "text": s.description}
              for s in graph.series.values()]
    for maker in graph.makers.values():
        # Worked out from credits, so it is listed but not drawn as a line.
        reach = [{"to": f"work-{r.work.id}", "via": graph.works[r.link.work].name,
                  "took": names(r.took), "evidence": r.evidence, "disputed": r.disputed}
                 for r in graph.reach(maker.id) if r.link.work]
        nodes.append({"id": f"maker-{maker.id}", "kind": "maker", "name": maker.name,
                      "reach": reach})
    sources = {s.id: s.model_dump(include={"title", "url", "archived", "paywalled", "kind",
                                           "author"})
               | {"published": years(s.published) if s.published else None}
               for s in graph.sources.values()}
    return {"nodes": nodes, "lines": lines, "sources": sources}


def build(graph: Graph, out: Path) -> None:
    # "<" is escaped so that no name can close the script tag it is written into.
    data = json.dumps(plain_graph(graph), ensure_ascii=False).replace("<", "\\u003c")
    out.parent.mkdir(parents=True, exist_ok=True)
    page = TEMPLATE.read_text(encoding="utf-8").replace("__GRAPH__", data)
    out.write_text(page, encoding="utf-8")

"""Work out the plain graph from the evidence, and write it as a clickable page.

The drawing has one line per claim. What each claim rests on goes along with it,
for the side panel.
"""

import json
from pathlib import Path

from .graph import Graph
from .schema import years

TEMPLATE = Path(__file__).with_name("view.html")


def plain_graph(graph: Graph) -> dict:
    """Works, concepts and makers as nodes, and each claim as one line between two.

    Lines point the way the data does: from a work to what it uses or drew from.
    """
    nodes, lines = [], []

    def names(concepts):
        return sorted(graph.concepts[c].name for c in concepts)

    def claim(record, work):
        """What a claim rests on. Credits have a source but no grade."""
        said_by = getattr(record, "said_by", None)
        since = getattr(record, "since", None)
        return {"evidence": getattr(record, "evidence", None),
                "said_by": graph.makers[said_by].name if said_by else None,
                "since": next((years(v.date) for v in work.versions if v.id == since), None),
                "source": record.source, "quote": getattr(record, "quote", None),
                "note": getattr(record, "note", None)}

    for work in graph.works.values():
        here = f"work-{work.id}"
        nodes.append({"id": here, "kind": "work", "name": work.name, "medium": work.medium,
                      "year": years(work.versions[0].date), "text": work.description,
                      "stub": work.stub})
        # A credit can be repeated for a second role, but it is still one line.
        credits = {}
        for credit in work.makers:
            credits.setdefault(credit.maker, []).append(credit)
        lines += [{"from": here, "to": f"maker-{maker}", "type": "made",
                   "detail": ", ".join(c.role for c in held if c.role),
                   "credited": names(graph.made(maker, work.id)),
                   "claims": [claim(c, work) for c in held if c.source]}
                  for maker, held in credits.items()]
        lines += [{"from": here, "to": f"concept-{use.concept}", "type": "uses",
                   "claims": [claim(use, work)]}
                  for use in work.uses]
        for link in work.influenced_by:
            target = f"work-{link.work}" if link.work else f"maker-{link.maker}"
            lines.append({"from": here, "to": target, "type": "influence", "how": link.kind,
                          "took": names(e.concept for e in link.elements),
                          "claims": [claim(link, work)],
                          "elements": [{"name": graph.concepts[e.concept].name,
                                        **claim(e, work)} for e in link.elements]})
    for concept in graph.concepts.values():
        here = f"concept-{concept.id}"
        nodes.append({"id": here, "kind": "concept", "name": concept.name,
                      "text": concept.definition})
        if concept.variant_of:
            lines.append({"from": here, "to": f"concept-{concept.variant_of}",
                          "type": "variant"})
    for maker in graph.makers.values():
        # Worked out from credits, so it is listed but not drawn as a line.
        reach = [{"to": f"work-{work.id}", "via": graph.works[link.work].name,
                  "took": names(concepts)}
                 for work, link, concepts in graph.reach(maker.id) if link.work]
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

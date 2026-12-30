"""Work out the plain graph from the evidence, and write it as a clickable page.

The records keep who said what and where. Here an influence is one line again.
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

    for work in graph.works.values():
        here = f"work-{work.id}"
        nodes.append({"id": here, "kind": "work", "name": work.name, "medium": work.medium,
                      "year": years(work.versions[0].date), "text": work.description,
                      "stub": work.stub})
        # A credit can be repeated for a second role, but it is still one line.
        roles = {}
        for credit in work.makers:
            roles.setdefault(credit.maker, []).append(credit.role)
        lines += [{"from": here, "to": f"maker-{maker}", "type": "made",
                   "detail": ", ".join(filter(None, held))} for maker, held in roles.items()]
        lines += [{"from": here, "to": f"concept-{use.concept}", "type": "uses"}
                  for use in work.uses]
        for link in work.influenced_by:
            target = f"work-{link.work}" if link.work else f"maker-{link.maker}"
            lines.append({"from": here, "to": target, "type": "influence", "how": link.kind,
                          "took": names(e.concept for e in link.elements),
                          "quote": link.quote, "note": link.note,
                          "source": graph.sources[link.source].url})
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
    return {"nodes": nodes, "lines": lines}


def build(graph: Graph, out: Path) -> None:
    # "<" is escaped so that no name can close the script tag it is written into.
    data = json.dumps(plain_graph(graph), ensure_ascii=False).replace("<", "\\u003c")
    out.parent.mkdir(parents=True, exist_ok=True)
    page = TEMPLATE.read_text(encoding="utf-8").replace("__GRAPH__", data)
    out.write_text(page, encoding="utf-8")

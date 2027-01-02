import argparse
import sys
from datetime import date
from pathlib import Path

import yaml

from . import archive, db, quotes, view
from .graph import DataError, Graph, load
from .schema import Claim, Element, Evidence, Influence, Medium, Work, years


def media(work: Work) -> str:
    return ", ".join(work.media)


def graded(claim: Claim) -> str:
    return f"{claim.evidence}{', disputed' if claim.disputed else ''}"


def best_url(graph: Graph, claim: Claim) -> str:
    """Where to read the best source for a claim."""
    best = min((s for s in claim.support if not s.disputes), key=lambda s: s.evidence.rank)
    return graph.sources[best.source].url


def taken(graph: Graph, link: Influence, element: Element) -> str:
    """One thing an influence passed on, whose it was, and its grade if that differs."""
    text = graph.concepts[element.concept].name.lower()
    if element.became:
        text += f", which became {graph.concepts[element.became].name.lower()}"
    if element.evidence is not link.evidence or element.disputed:
        text += f" ({graded(element)})"
    if link.work:
        crew = dict.fromkeys(c.maker for c in graph.works[link.work].makers)
        if by := [graph.makers[m].name for m in crew
                  if graph.credits_for(link.work, m, element.concept, link.origin)]:
            text += f" by {' and '.join(by)}"
    return text


def mark_reviewed(graph: Graph, path: Path, works: list[str], concepts: list[str]) -> None:
    """Add a mark for everything on these works, and for these concepts, that has none yet."""
    for kind, ids, known in [("work", works, graph.works), ("concept", concepts, graph.concepts)]:
        if unknown := [i for i in ids if i not in known]:
            raise DataError(f"unknown {kind} '{unknown[0]}'")
    marked = [({"work": w}, "claims", {mark: what for mark, what, claim in graph.works[w].marks
                                       if not graph.reviewed(claim)}) for w in dict.fromkeys(works)]
    marked.append(({}, "concepts", {c.mark: c.id for c in map(graph.concepts.get, concepts)
                                    if not graph.reviewed(c)}))
    for about, kind, marks in marked:
        if marks:
            record = {"reviewed": date.today().isoformat(), **about, kind: marks}
            # Added at the end, so that earlier reviews and the comment on top stay as they are.
            with path.open("a", encoding="utf-8") as file:
                file.write(yaml.safe_dump([record], sort_keys=False, allow_unicode=True, width=1000))
        if about or marks:
            print(f"{about.get('work', 'concepts')}: marked {len(marks)} as reviewed")
        for what in marks.values():
            print(f"  {what}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="stemma")
    parser.add_argument("--data", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="validate data/")
    build = commands.add_parser("build", help="compile data/ into SQLite")
    build.add_argument("--out", type=Path, default=Path("build/stemma.db"))
    page = commands.add_parser("view", help="draw the graph as a clickable page")
    page.add_argument("--out", type=Path, default=Path("build/stemma.html"))
    for name, text in [("neighbors", "most similar works"), ("lineage", "sourced influences"),
                       ("sources", "every source about a work")]:
        command = commands.add_parser(name, help=text)
        command.add_argument("work")
        if name == "neighbors":
            command.add_argument("--medium", type=Medium, choices=list(Medium),
                                 metavar="MEDIUM", help="only compare with this medium")
        elif name == "lineage":
            grades = [Evidence.CODE, Evidence.MAKER, Evidence.TEAM, Evidence.REPORTED]
            command.add_argument("--evidence", type=Evidence, choices=grades,
                                 default=Evidence.REPORTED, metavar="GRADE",
                                 help="weakest grade to follow: code, maker, team or reported")
    commands.add_parser("maker", help="what someone made, and what it influenced"
                        ).add_argument("maker")
    quoted = commands.add_parser("quotes", help="match a source's quotes to its saved page")
    quoted.add_argument("source")
    quoted.add_argument("page", type=Path, help="the page as downloaded, HTML or plain text")
    commands.add_parser("archive", help="find or make a saved copy of each source"
                        ).add_argument("--memory", type=Path, metavar="FILE",
                                       help="keep what was settled here, and don't ask for it again")
    review = commands.add_parser("review", help="list what is not reviewed yet, or mark it reviewed")
    review.add_argument("works", nargs="*", metavar="work", help="mark every claim on this work")
    review.add_argument("--concepts", nargs="+", default=[], metavar="CONCEPT",
                        help="mark the definitions of these concepts")
    args = parser.parse_args()

    try:
        graph = load(args.data)
        if args.command in ("neighbors", "lineage", "sources") and args.work not in graph.works:
            raise DataError(f"unknown work '{args.work}'")
        if args.command == "maker" and args.maker not in graph.makers:
            raise DataError(f"unknown maker '{args.maker}'")
        if args.command == "quotes":
            if args.source not in graph.sources:
                raise DataError(f"unknown source '{args.source}'")
            for quote, found, near in quotes.match(graph, args.source, args.page):
                print(f"{'found   ' if found else 'MISSING '} {quote}\n  {'within' if found else 'nearest'}: {near}")
        elif args.command == "archive":
            archive.run(graph, args.memory)
        elif args.command == "review" and (args.works or args.concepts):
            mark_reviewed(graph, args.data / "reviews.yaml", args.works, args.concepts)
        elif args.command == "review":
            waiting = graph.unreviewed()
            print(f"not reviewed yet: {sum(waiting.values())} of "
                  f"{sum(len(w.claims) for w in graph.works.values())} claims")
            for work_id, count in waiting.items():
                print(f"  {work_id}: {count} of {len(graph.works[work_id].claims)}")
            defined = [c.id for c in graph.concepts.values() if not graph.reviewed(c)]
            print(f"concepts not reviewed yet: {len(defined)} of {len(graph.concepts)}")
            for concept_id in defined:
                print(f"  {concept_id}")
        elif args.command == "check":
            stubs = sum(g.stub for g in graph.works.values())
            print(f"ok: {len(graph.works) - stubs} works, {stubs} stubs, "
                  f"{len(graph.makers)} makers, {len(graph.concepts)} concepts, "
                  f"{len(graph.entities)} entities, {len(graph.series)} series, "
                  f"{len(graph.sources)} sources")
            for group in graph.merge_candidates():
                print(f"not yet told apart by any work: {', '.join(group)}")
            for group in graph.namesakes():
                print(f"same name, so check whether they are one person: {', '.join(group)}")
            for work, source in graph.unquoted_paywalls():
                print(f"paywalled, so add a quote or a saved copy: {source} in {work}")
            if unchecked := graph.unchecked():
                print(f"quotes not checked yet: {sum(unchecked.values())}, so match them to the "
                      "page with `stemma quotes`")
                for source, count in unchecked.items():
                    print(f"  {source}: {count}")
            if untraced := graph.untraced():
                print(f"not traced yet: {sum(untraced.values())} claims rest only on a source that "
                      "repeats others, so open and cite the original")
                for source, count in untraced.items():
                    print(f"  {source}: {count}")
            if lone := graph.lone_sources():
                print(f"single source: {sum(lone.values())} claims rest on one report or critic, "
                      "so find a second, independent one")
                for source, count in lone.items():
                    print(f"  {source}: {count}")
            if unsourced := graph.unsourced():
                print(f"no source: {unsourced} claims are only a contributor's reading")
            if unseen := {w: n for w in graph.works if (n := len(graph.unconsidered(w)))}:
                print(f"concepts not considered yet: {len(unseen)} works may be missing some, so go "
                      "through the ones added since each was last 'considered'")
                for work_id, count in unseen.items():
                    print(f"  {work_id}: {count}")
            waiting = graph.unreviewed()
            defined = sum(not graph.reviewed(c) for c in graph.concepts.values())
            if waiting or defined:
                print(f"not reviewed yet: {sum(waiting.values())} claims on {len(waiting)} works, and "
                      f"{defined} concepts, which `stemma review` lists")
            for work in graph.works.values():
                if disputed := sum(c.disputed for c in work.claims):
                    print(f"disputed: {disputed} in {work.id}")
            unsaved = sum(s.archived is None for s in graph.sources.values())
            if unsaved:
                print(f"no saved copy: {unsaved} of {len(graph.sources)} sources")
        elif args.command == "build":
            db.build(graph, args.out)
            print(f"wrote {args.out}")
        elif args.command == "view":
            view.build(graph, args.out)
            print(f"wrote {args.out}")
        elif args.command == "neighbors":
            for work_id, score, shared in graph.neighbors(args.work, args.medium):
                work = graph.works[work_id]
                doubted = {c for w in (args.work, work_id) for u in graph.works[w].tagged if u.disputed
                           for c in graph.ancestors(u.concept)}
                names = [f"{c} (disputed)" if c in doubted else c for c in sorted(shared)]
                label = f"{work.name} ({media(work)})"
                print(f"{score:.2f}  {label:<44} {', '.join(names)}")
        elif args.command == "lineage":
            for work, link in graph.lineage(args.work, args.evidence):
                origin = graph.works.get(link.work)
                parent = (origin or graph.makers.get(link.maker) or graph.series.get(link.series)
                          or graph.entities[link.person]).name
                what = f"{media(origin)}, {years(origin.date)}" if origin else "maker" if link.maker else "series" if link.series else "real person"
                via = f" for {', '.join(taken(graph, link, e) for e in link.elements)}"
                if drew := graph.drew_on(link):
                    what += f", {drew}"
                if link.parts:
                    what += f", {len(link.parts)} part{'s' if len(link.parts) > 1 else ''} reused"
                print(f"{work.name} <- {parent} ({what}){via if link.elements else ''} "
                      f"[{link.kind}, {graded(link)}] {best_url(graph, link)}")
        elif args.command == "sources":
            for source in graph.sources_for(args.work):
                details = ", ".join(filter(None, [
                    source.kind, "paywalled" if source.paywalled else None, source.author,
                    source.published and years(source.published)]))
                print(f"{source.title} [{details}] {source.archived or source.url}")
        elif args.command == "maker":
            for work in graph.works.values():
                credits = [c for c in work.makers if c.maker == args.maker]
                if credits:
                    roles = ", ".join(dict.fromkeys(c.role for c in credits if c.role))
                    made = ", ".join(sorted(graph.made(args.maker, work.id)))
                    print(f"made {work.name}{f' as {roles}' if roles else ''}: "
                          f"{made or 'concepts not credited yet'}")
            for found in graph.reach(args.maker):
                link = found.link
                origin = f" via {graph.works[link.work].name}" if link.work else ""
                via = ", ".join(f"{c} ({grade})" for c, grade in sorted(found.took.items()))
                print(f"influenced {found.work.name} ({media(found.work)}){origin}"
                      f"{f' for {via}' if via else ''} [{link.kind}, {found.evidence}"
                      f"{', disputed' if found.disputed else ''}] {best_url(graph, link)}")
    except DataError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()

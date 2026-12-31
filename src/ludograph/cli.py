import argparse
import sys
from pathlib import Path

from . import db, view
from .graph import DataError, load
from .schema import Evidence, Medium, years


def main() -> None:
    parser = argparse.ArgumentParser(prog="ludograph")
    parser.add_argument("--data", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="validate data/")
    build = commands.add_parser("build", help="compile data/ into SQLite")
    build.add_argument("--out", type=Path, default=Path("build/ludograph.db"))
    page = commands.add_parser("view", help="draw the graph as a clickable page")
    page.add_argument("--out", type=Path, default=Path("build/ludograph.html"))
    for name, text in [("neighbors", "most similar works"), ("lineage", "sourced influences"),
                       ("sources", "every source about a work")]:
        command = commands.add_parser(name, help=text)
        command.add_argument("work")
        if name == "neighbors":
            command.add_argument("--medium", type=Medium, choices=list(Medium),
                                 metavar="MEDIUM", help="only compare with this medium")
        elif name == "lineage":
            grades = Evidence.REPORTED.at_least()  # an influence is never inferred
            command.add_argument("--evidence", type=Evidence, choices=grades,
                                 default=Evidence.REPORTED, metavar="GRADE",
                                 help="weakest grade to follow: code, maker, team or reported")
    commands.add_parser("maker", help="what someone made, and what it influenced"
                        ).add_argument("maker")
    args = parser.parse_args()

    try:
        graph = load(args.data)
        if args.command in ("neighbors", "lineage", "sources") and args.work not in graph.works:
            raise DataError(f"unknown work '{args.work}'")
        if args.command == "maker" and args.maker not in graph.makers:
            raise DataError(f"unknown maker '{args.maker}'")
        if args.command == "check":
            stubs = sum(g.stub for g in graph.works.values())
            print(f"ok: {len(graph.works) - stubs} works, {stubs} stubs, "
                  f"{len(graph.makers)} makers, {len(graph.concepts)} concepts, "
                  f"{len(graph.sources)} sources")
            for group in graph.merge_candidates():
                print(f"not yet told apart by any work: {', '.join(group)}")
            for concept, medium in graph.single_medium_concepts():
                print(f"meant for several media, only seen in {medium}: {concept}")
            for work, source in graph.unquoted_paywalls():
                print(f"paywalled, so add a quote or a saved copy: {source} in {work}")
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
                label = f"{work.name} ({work.medium})"
                print(f"{score:.2f}  {label:<44} {', '.join(sorted(shared))}")
        elif args.command == "lineage":
            for row in db.lineage(graph, args.work, args.evidence):
                child, parent, medium, date, kind, elements, evidence, url = row
                what = f"{medium}, {years(date)}" if medium else "maker"
                via = f" for {elements}" if elements else ""
                print(f"{child} <- {parent} ({what}){via} [{kind}, {evidence}] {url}")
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
            for work, link, concepts in graph.reach(args.maker):
                origin = f" via {graph.works[link.work].name}" if link.work else ""
                via = f" for {', '.join(sorted(concepts))}" if concepts else ""
                print(f"influenced {work.name} ({work.medium}){origin}{via} "
                      f"[{link.kind}, {link.evidence}] {graph.sources[link.source].url}")
    except DataError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()

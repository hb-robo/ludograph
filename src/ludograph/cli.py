import argparse
import sys
from pathlib import Path

from . import db
from .graph import DataError, load


def main() -> None:
    parser = argparse.ArgumentParser(prog="ludograph")
    parser.add_argument("--data", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="validate data/")
    build = commands.add_parser("build", help="compile data/ into SQLite")
    build.add_argument("--out", type=Path, default=Path("build/ludograph.db"))
    for name, text in [("neighbors", "most similar games"), ("lineage", "sourced influences")]:
        commands.add_parser(name, help=text).add_argument("game")
    args = parser.parse_args()

    try:
        graph = load(args.data)
        if args.command in ("neighbors", "lineage") and args.game not in graph.games:
            raise DataError(f"unknown game '{args.game}'")
        if args.command == "check":
            stubs = sum(g.stub for g in graph.games.values())
            print(f"ok: {len(graph.games) - stubs} games, {stubs} stubs, "
                  f"{len(graph.concepts)} concepts")
            for group in graph.merge_candidates():
                print(f"not yet told apart by any game: {', '.join(group)}")
        elif args.command == "build":
            db.build(graph, args.out)
            print(f"wrote {args.out}")
        elif args.command == "neighbors":
            for game_id, score, shared in graph.neighbors(args.game):
                print(f"{score:.2f}  {graph.games[game_id].name:<24} {', '.join(sorted(shared))}")
        elif args.command == "lineage":
            for child, parent, year, concept, evidence, url in db.lineage(graph, args.game):
                via = f" for {concept.lower()}" if concept else ""
                print(f"{child} <- {parent} ({year[:4]}){via} [{evidence}] {url}")
    except DataError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()

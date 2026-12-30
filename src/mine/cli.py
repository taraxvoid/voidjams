import argparse
from collections import Counter
from pathlib import Path

from mine import config, detect, inventory, play, store


def main() -> None:
    parser = argparse.ArgumentParser(prog="mine")
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("inventory", help="list audio and check alignment")
    finding = commands.add_parser("detect", help="find candidate clips")
    hearing = commands.add_parser("play", help="listen to candidates, Ctrl-C stops")
    for command in (listing, finding, hearing):
        command.add_argument("project", type=Path, help="Live project folder")
    finding.add_argument(
        "--config", type=Path, help="TOML settings (default: mine.toml if present)"
    )
    for command in (finding, hearing):
        command.add_argument("--out", type=Path, default=Path(".mine"), help="output folder")
    hearing.add_argument("numbers", type=int, nargs="*", help="candidate numbers")
    hearing.add_argument("--category", choices=["ensemble", "unique", "random", "sample"])
    hearing.add_argument("--track")
    hearing.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()
    if not args.project.is_dir():
        parser.error(f"not a folder: {args.project}")

    if args.command == "inventory":
        print(inventory.report(inventory.scan(args.project)))
    elif args.command == "detect":
        path = args.config or (Path("mine.toml") if Path("mine.toml").exists() else None)
        found = detect.run(args.project, config.load(path), args.out)
        database = args.out / store.FILENAME
        store.save(database, args.project, found)
        for number, item in enumerate(found, 1):
            print(detect.describe(number, item))
        counts = Counter(c.category for c in found)
        print(", ".join(f"{n} {name}" for name, n in counts.items()))
        print(f"written to {database}")
    else:
        found = store.load(args.out / store.FILENAME, args.project)
        if args.numbers:
            missing = [n for n in args.numbers if n not in found]
            if missing:
                parser.error(f"no such candidate: {missing}")
            items = [(n, found[n]) for n in args.numbers]
        else:
            items = [
                (n, c)
                for n, c in found.items()
                if args.category in (None, c.category) and args.track in (None, c.track)
            ][: args.limit]
        try:
            play.play(args.project, items, detect.describe)
        except KeyboardInterrupt:
            pass

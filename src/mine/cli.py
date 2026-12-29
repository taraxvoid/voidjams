import argparse
from pathlib import Path

from mine import inventory


def main() -> None:
    parser = argparse.ArgumentParser(prog="mine")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("inventory", help="list audio and check alignment")
    listing.add_argument("project", type=Path, help="Live project folder")
    args = parser.parse_args()

    if not args.project.is_dir():
        parser.error(f"not a folder: {args.project}")
    print(inventory.report(inventory.scan(args.project)))

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from .extractor import extract_directory


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract symbols across code files via Tree-sitter.")
    parser.add_argument(
        "target",
        type=Path,
        nargs="?",
        default=Path("."),
        help="File or directory to scan immediately (defaults to current directory)",
    )
    parser.add_argument("--kind", type=str, default=None, help="Filter by symbol kind (e.g. function, class, struct)")
    parser.add_argument("--jsonl", action="store_true", help="Output one JSON record per line instead of a JSON array")
    args = parser.parse_args()

    if not args.target.exists():
        raise SystemExit(f"Target path does not exist: {args.target}")

    symbols = extract_directory(args.target)
    if args.kind:
        symbols = [s for s in symbols if s.kind == args.kind]

    payload = [asdict(s) for s in symbols]
    if args.jsonl:
        for row in payload:
            print(json.dumps(row))
    else:
        print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
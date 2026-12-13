"""Command line entry point for local replay."""
import argparse
import json
from pathlib import Path
import sys
from .core import ProtocolError
from .replay import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_subparsers(dest="command", required=True)
    stream = mode.add_parser("replay", help="reconstruct a local JSONL file", allow_abbrev=False)
    stream.add_argument("input", type=Path)
    stream.add_argument("--profile", action="store_true", help="include local apply latency, not deterministic")
    args = parser.parse_args()
    try:
        with args.input.open("rb") as source:
            result = replay(source, profile=args.profile)
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    except (OSError, ProtocolError) as exc:
        print(f"Replay refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

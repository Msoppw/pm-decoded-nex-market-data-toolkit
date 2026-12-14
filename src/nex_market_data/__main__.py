"""Command line entry point for local replay."""
import argparse
import csv
import json
from pathlib import Path
import sys
from .core import ProtocolError
from .replay import replay


def _metrics(result):
    for key in ("frames", "controls", "verified_pairs", "scoped_fences", "events_sha256"):
        yield key, result[key]
    for key, value in sorted(result["adapter_counters"].items()):
        yield f"adapter.{key}", value
    profile = result.get("local_apply_latency")
    if profile and profile["distribution"]:
        for key in ("samples", "p50", "p95", "p99", "p99.9", "max"):
            label = key if key == "samples" else f"{key}_ns"
            yield f"local_apply.{label}", profile["distribution"][key]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_subparsers(dest="command", required=True)
    stream = mode.add_parser("replay", help="reconstruct a local JSONL file", allow_abbrev=False)
    stream.add_argument("input", type=Path)
    stream.add_argument("--profile", action="store_true", help="include local apply latency, not deterministic")
    stream.add_argument("--format", choices=("json", "csv"), default="json", help="summary output format")
    args = parser.parse_args()
    try:
        with args.input.open("rb") as source:
            result = replay(source, profile=args.profile)
        if args.format == "csv":
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow(("metric", "value"))
            writer.writerows(_metrics(result))
        else:
            print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    except (OSError, ProtocolError) as exc:
        print(f"Replay refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

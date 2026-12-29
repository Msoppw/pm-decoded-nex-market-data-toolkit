"""Write a synthetic, deterministic binary-market sequence to stdout."""
import argparse
import json
import sys

WALL_NS = 1_800_000_000_000_000_000
MS = 1_000_000
EPOCH = "126cc145-d878-4859-be7a-9c02e0ad5d4b"


def events(*, transport_reset=False):
    def snapshot(token, seq, step):
        return {"event_type": "book", "market": "demo-1", "asset_id": token,
                "epoch": EPOCH, "seq": seq, "timestamp": WALL_NS//MS + step,
                "bids": [{"price": "0.40", "size": "12"}],
                "asks": [{"price": "0.60", "size": "12"}]}

    def delta(seq, step):
        return {"event_type": "price_change", "market": "demo-1", "timestamp": WALL_NS//MS + step,
                "price_changes": [{"asset_id": token, "epoch": EPOCH, "seq": seq,
                                   "side": "BUY", "price": "0.40", "size": "13"}
                                  for token in ("101", "102")]}

    def frame(step, data):
        return {"type": "frame", "wall_ns": WALL_NS+step*MS, "mono_ns": step*MS,
                "wire": json.dumps(data, sort_keys=True, separators=(",", ":"))}

    yield {"format": "nex-market-data-replay-v1",
           "markets": [{"condition": "demo-1", "yes": "101", "no": "102",
                        "tick_size": "0.01", "observed_ns": WALL_NS}]}
    yield frame(0, [snapshot("101", 1, 0), snapshot("102", 1, 0)])
    if transport_reset:
        # Keep the cursor and depth unchanged so only the reset prevents
        # pairing the first fresh snapshot with the cached opposite book.
        yield {"type": "reset", "conditions": ["demo-1"]}
        yield frame(1, snapshot("101", 1, 1))
        yield frame(2, snapshot("102", 1, 2))
        return

    yield frame(1, delta(2, 1))
    yield frame(2, delta(4, 2))  # deliberately missing sequence 3
    yield {"type": "resync", "condition": "demo-1"}
    yield frame(3, snapshot("101", 4, 3))
    yield frame(4, snapshot("102", 4, 4))
    yield frame(5, delta(5, 5))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport-reset", action="store_true",
                        help="show transport recovery instead of a sequence gap")
    args = parser.parse_args()
    for event in events(transport_reset=args.transport_reset):
        sys.stdout.write(json.dumps(event, sort_keys=True, separators=(",", ":"))+"\n")

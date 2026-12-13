"""Generate and time a larger offline replay. No sample is sourced externally."""
import argparse
import json
from tempfile import TemporaryFile

from nex_market_data.replay import replay
from generate_demo import EPOCH, MS, WALL_NS, events


def frame(seq, *, snapshots=False):
    base = {"market": "demo-1", "timestamp": WALL_NS//MS + seq}
    ids = ("101", "102")
    if snapshots:
        def levels(start):
            return [{"price": f"0.{p:02}", "size": "12"} for p in range(start, start+20)]
        event = [dict(base, event_type="book", asset_id=x, epoch=EPOCH, seq=seq,
                      bids=levels(20), asks=levels(60)) for x in ids]
    else:
        event = dict(base, event_type="price_change", price_changes=[
            {"asset_id": x, "seq": seq, "epoch": EPOCH, "price": "0.39",
             "size": str(12+seq%8), "side": "BUY"} for x in ids])
    return {"type":"frame","wall_ns": WALL_NS+seq*MS,"mono_ns": seq*MS,
            "wire":json.dumps(event,separators=(",",":"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=20_000)
    n = parser.parse_args().frames
    if not 1 <= n <= 200_000:
        parser.error("--frames must be between 1 and 200000")
    with TemporaryFile() as out:
        def print_row(row):
            out.write(json.dumps(row,separators=(",",":")).encode()+b"\n")
        print_row(next(events()))
        for i in range(n):
            print_row(frame(i,snapshots=i%42==0))
        out.seek(0)
        result=replay(out,profile=True)
    if result["verified_pairs"] != n or result["scoped_fences"]:
        raise RuntimeError("synthetic replay mismatch")
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":
    main()

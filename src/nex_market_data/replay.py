"""Bounded deterministic JSONL replay; no network, clock inferred from file only."""
from dataclasses import asdict
from hashlib import sha256
import json
from time import perf_counter_ns

from .core import BookReconstructor, Market, MAX_FRAME, ProtocolError, need, tick

MAX_LINE = 6 * MAX_FRAME + 1024
MAX_PROFILE_FRAMES = 200_000

def _loads(line):
    # Reuse the strict parser at the file boundary too. Escaped replay envelopes
    # can be larger than their frames; keep an independent bound.
    from decimal import Decimal
    from .core import pairs

    def reject(_):
        raise ProtocolError("nonfinite replay number")

    try:
        return json.loads(line.decode("utf-8"), object_pairs_hook=pairs, parse_float=Decimal, parse_constant=reject)
    except ProtocolError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ProtocolError("invalid replay JSONL") from exc

def _line(source):
    raw = source.readline(MAX_LINE + 1)
    if not raw:
        return None
    need(len(raw) <= MAX_LINE and raw.endswith(b"\n"), "oversized or incomplete replay line")
    value = _loads(raw)
    need(type(value) is dict, "replay line must contain an object")
    return value

def _market(row):
    need(type(row) is dict and set(row) == {"condition", "yes", "no", "tick_size", "observed_ns"},
         "invalid replay market schema")
    return Market(row["condition"], row["yes"], row["no"], tick(row["tick_size"]), row["observed_ns"])

def _json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      default=str, allow_nan=False).encode("utf-8")

def _percentiles(samples):
    if not samples:
        return None
    samples.sort()
    report = {name: samples[(len(samples) * p + 999)//1000 - 1]
              for name, p in (("p50", 500), ("p95", 950), ("p99", 990), ("p99.9", 999), ("max", 1000))}
    return {"samples": len(samples), "unit": "ns", **report}

def replay(source, *, profile=False):
    """Consume binary JSONL and return stable event digest/statistics."""
    line_number = 0

    def next_row():
        nonlocal line_number
        line_number += 1
        return _line(source)

    try:
        return _replay(next_row, profile=profile)
    except ProtocolError as exc:
        # Keep the error class stable and never echo the raw capture.
        raise ProtocolError(f"line {line_number}: {exc}") from exc


def _replay(next_row, *, profile):
    header = next_row()
    need(header is not None and set(header) == {"format", "markets"}
         and header["format"] == "nex-market-data-replay-v1"
         and type(header["markets"]) is list and 1 <= len(header["markets"]) <= 64,
         "invalid replay header")
    adapter = BookReconstructor(_market(row) for row in header["markets"])
    events = sha256()
    events.update(_json(header) + b"\n")
    samples = []
    count = controls = published = fences = 0
    while (row := next_row()) is not None:
        kind = row.get("type")
        if kind == "frame":
            need(set(row) == {"type", "wall_ns", "mono_ns", "wire"} and type(row["wire"]) is str,
                 "invalid replay frame schema")
            try:
                raw = row["wire"].encode("utf-8")
            except UnicodeError as exc:
                raise ProtocolError("invalid replay frame UTF-8") from exc
            count += 1
            if profile:
                need(count <= MAX_PROFILE_FRAMES, "profile sample budget exceeded")
                start = perf_counter_ns()
            event = adapter.apply(raw, wall_ns=row["wall_ns"], mono_ns=row["mono_ns"])
            if profile:
                samples.append(perf_counter_ns() - start)
            events.update(_json(asdict(event)) + b"\n")
            published += len(event.confirmed)
            fences += len(event.fences)
        elif kind == "reset":
            need(set(row) == {"type", "conditions"} and type(row["conditions"]) is list
                 and 1 <= len(row["conditions"]) <= 64 and all(type(c) is str for c in row["conditions"]),
                 "invalid transport reset schema")
            adapter.reset_transport(row["conditions"])
            events.update(_json(row) + b"\n")
            controls += 1
        elif kind == "resync":
            need(set(row) in ({"type", "condition"}, {"type", "condition", "metadata"})
                 and type(row["condition"]) is str, "invalid resync schema")
            meta = _market(row["metadata"]) if "metadata" in row else None
            adapter.resynchronize(row["condition"], meta)
            events.update(_json(row) + b"\n")
            controls += 1
        else:
            raise ProtocolError("invalid replay line type")
    out = {"format": "nex-market-data-replay-v1", "frames": count, "controls": controls,
           "verified_pairs": published, "scoped_fences": fences, "events_sha256": events.hexdigest(),
           "adapter_counters": dict(adapter.stats), "source": "local-jsonl"}
    if profile:
        out["local_apply_latency"] = {"scope": "in-process synthetic/captured frames; no transport",
                                      "wall_clock": "perf_counter_ns", "distribution": _percentiles(samples)}
    return out

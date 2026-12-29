# PM DECODED NEX Market Data Toolkit

[![Offline CI](https://github.com/Msoppw/pm-decoded-nex-market-data-toolkit/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/Msoppw/pm-decoded-nex-market-data-toolkit/actions/workflows/test.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-15803d)](LICENSE)

Rebuild both sides of a binary order book from local market data. Detect a missing update, withhold inconsistent book pairs, and reproduce the decisions from the same capture. Useful for feed debugging, fixtures, and regression tests.

**Independent pre-release.** Tested on synthetic NEX-style inputs. No live NEX compatibility claim, network client, account access, or trading.

## Quick start

Python 3.11+. The runtime uses only the Python standard library. Run from a checkout before installing:

```sh
PYTHONPATH=src python -m nex_market_data replay examples/synthetic.jsonl
PYTHONPATH=src python -m nex_market_data replay examples/synthetic.jsonl --format csv
PYTHONPATH=src python -m unittest discover -s tests -v
```

For a larger synthetic timing run, use `PYTHONPATH=src python examples/profile_replay.py --frames 20000`.

The example emits four verified pairs from six frame records, detects one intentional sequence gap, and records one resync. The event digest is `ba5d04f2435390a623ce8473772f39628207ca1ffd669f44fe9694e56922e12b`. Generate the same input with `python examples/generate_demo.py`.

To replay a transport reset with the same sequence number on both sides of the reset, run:

```sh
PYTHONPATH=src python -m nex_market_data replay examples/transport_reset.jsonl
```

The initial snapshots publish one verified pair. The reset clears both books. The fresh YES snapshot alone adds no pair. The fresh NO snapshot brings the total to two. Expect three frames, one control, zero fences and digest `6803a4126482a4f52e50562505d30f86dd6c6ac31bcce1e8120c1fce61f52950`. Regenerate the synthetic input with `python examples/generate_demo.py --transport-reset > examples/transport_reset.jsonl`.

To install from this source tree using an existing local setuptools build backend:

```sh
python -m pip install . --no-index --no-build-isolation --no-deps
nex-market-data replay examples/synthetic.jsonl
```

## What happens when sequence 3 is missing?

| Input | Result |
| --- | --- |
| Both books at seq 1, then shared seq 2 | Two verified pairs |
| Delta at seq 4, missing seq 3 | Fence this market; publish no pair |
| Explicit resync, fresh YES snapshot at seq 4 | Wait for NO |
| Fresh NO snapshot at seq 4, then shared seq 5 | Publish at seq 4 and again at seq 5 |

```mermaid
flowchart LR
  A[Local JSONL capture] --> B[Strict frame validation]
  B --> C[Per-outcome books and cursors]
  C --> D{Fresh paired state?}
  D -->|Yes| E[Verified pair]
  D -->|Gap or invalid update| F[Scoped fence]
  F -->|Caller resync and fresh snapshots| C
  E --> G[Replay digest and diagnostics]
  F --> G
```

Run `PYTHONPATH=src python examples/walkthrough_gap.py` to see the exact fence reason and recovery using complementary updates. The pinned JSONL fixture tests shared sequencing, not complementary pricing; the toolkit does not prove that depth mirrors across outcomes.

A successful replay may report fences: exit 0 means the file was accepted, not that every frame produced a pair. A malformed record exits 2 with its physical JSONL line number and no partial summary. JSON is the default output; CSV is a two-column diagnostic summary, not an event or book export.

## Library usage

```python
from decimal import Decimal
from nex_market_data import BookReconstructor, Market, ProtocolError

market = Market("demo-1", "101", "102", Decimal("0.01"), 1_800_000_000_000_000_000)
engine = BookReconstructor([market])

# raw contains the next bytes from a public-data capture. Both clocks are
# recorded ingress values from that capture, not today's clock.
def ingest(raw: bytes, wall_ns: int, mono_ns: int):
    decision = engine.apply(raw, wall_ns=wall_ns, mono_ns=mono_ns)
    return decision.confirmed, decision.fences
```

Callers handle file ingestion or transports separately. On a transport break call `reset_transport`; after obtaining a known fresh stream, explicitly call `resynchronize` for a fenced condition and feed both fresh snapshots. Treat `ProtocolError` on unbound/malformed input as an ingestion failure: refrain from consuming old output until stream provenance is re-established.

- [Architecture, input schema, replay, and profiling semantics](docs/ARCHITECTURE.md)
- [Source provenance and release checks](docs/PROVENANCE.md)
- [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

Project updates: [@pm_decoded on X](https://x.com/pm_decoded).

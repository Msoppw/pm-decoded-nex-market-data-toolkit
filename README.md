# PM DECODED NEX Market Data Toolkit

Reconstruct both sides of a binary market from public market-data messages that you supply. Replay a local capture deterministically, detect gaps and inconsistent books, and measure local reconstruction latency. This is an independent, unofficial toolkit, not an exchange client or an SDK.

**Pre-release: synthetic inputs only; no live NEX compatibility claim.** No network access, credentials, account APIs, order handling, or persistent state. Tested against synthetic inputs only; no claim of compatibility with any particular service deployment. The documented frame subset is the compatibility contract.

## Try it locally

Python 3.11+. The runtime uses only the Python standard library. Run from a checkout before installing:

```sh
PYTHONPATH=src python -m nex_market_data replay examples/synthetic.jsonl
PYTHONPATH=src python -m nex_market_data replay examples/synthetic.jsonl --profile
PYTHONPATH=src python -m unittest discover -s tests -v
```

For a larger synthetic timing run, use `PYTHONPATH=src python examples/profile_replay.py --frames 20000`.

The example emits four verified pairs from six frame records, detects one intentional sequence gap, and records one resync. The event digest is `ba5d04f2435390a623ce8473772f39628207ca1ffd669f44fe9694e56922e12b`. Generate the same input with `python examples/generate_demo.py`.

To install from this source tree using an existing local setuptools build backend:

```sh
python -m pip install . --no-index --no-build-isolation --no-deps
nex-market-data replay examples/synthetic.jsonl
```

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

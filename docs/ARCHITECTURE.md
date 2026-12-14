# Architecture and wire contract

A caller registers immutable binary identities (`Market(condition, yes, no, tick_size, observed_ns)`). Condition IDs are 1–96 ASCII alphanumeric/underscore/hyphen characters starting with an alphanumeric character. Outcome IDs are decimal strings, length 1–78, unique across the instance. The two labels are structural only. `observed_ns` is caller-supplied metadata observation time. No third-party metadata source is assumed or contacted.

An adapter processes one UTF-8 bytes frame plus caller-supplied ingress UTC and monotonic clocks in nanoseconds. Both clocks must move forward or stay equal. A frame is one object or an array of up to 512 objects, at most 1 MiB, with duplicate JSON keys and nonfinite numbers rejected. Group by explicit known market before applying any updates. A failure that cannot be bound to a known condition raises `ProtocolError`; no earlier group is applied in that batch. A scoped validation failure fences its condition without replacing unrelated books. Empty, crossed, stale, and incomplete pairs are not published; crossed/locked books and scoped malformed depth fence that condition.

## Message shapes

| Field or message | Meaning |
| --- | --- |
| `market`, `event_type` | Explicit market identifier and kind |
| `book` | `asset_id`, `timestamp`, `bids` and `asks` arrays of `{price,size}`, optional `tick_size`, paired optional `epoch`/`seq`, optional `hash` |
| `price_change` | Market-level `timestamp`, `price_changes` array with the `asset_id`, `side` (`BUY` or `SELL`), `price`, absolute new `size`, `epoch`/`seq`, optional `best_bid`, `best_ask`, `hash` for each change |
| `tick_size_change` | `asset_id`, `old_tick_size`, `new_tick_size` |
| `new_market` | Ignored; never creates a trusted market mapping |
| `best_bid_ask`, `last_trade_price` | Validate bound outcome, do not mutate books |
| `market_resolved` | Fence the known condition; no settlement processing |

Timestamps are millisecond UNIX times as integers or bounded integer strings, with no future timestamps and a maximum age of 500 ms at apply time. Both outcomes must be in the same UUID epoch and sequence, fresh within 500 ms on both clocks and within 250 ms of one another. Those are local structural policies, not feed protocol or delivery guarantees. Prices are decimal values between 0 and 1 on a tick grid of 0.1/0.01/0.001/0.0001. Quantity uses up to six decimal places. A zero delta removes that level; snapshots require nonzero unique levels. Full depth is bounded to 2,048 levels per side; two sorted immutable tuples form a published view. At most 64 markets are held by an instance.

Sequence tracking is **per outcome** and assumes contiguous sequences for deltas, with paired publication only on equal outcomes' cursors. The first sequenced delta can establish a cursor after an unsequenced full cache; it cannot start an empty book. A snapshot can rebaseline at a later cursor within its epoch. Lower known-sequence updates are discarded when fresh enough to validate; a conflicting current delta fences. A newer full snapshot at the same cursor may replace depth; changed depth forces both snapshots to refresh before publication. A gap, changed epoch or malformed update on one outcome invalidates both legs of that condition. Explicit resynchronization is a caller acknowledgement, not evidence that the remote feed resubscribed. A changed tick additionally requires newer caller-supplied metadata with unchanged market/outcomes, then fresh snapshots.

Missing or empty hash values are allowed and counted. Nonempty hashes are counted as unverified unless the caller supplied a verifier. Its input is `(outcome_id, immutable_depth, hash_text)` for the final accepted update to each outcome in that condition batch; it must return literal `True`, otherwise the condition is fenced. The library does not implement a venue hash algorithm and rejects a reported top of book that conflicts with reconstructed depth. The returned SHA-256 of raw bytes is for provenance, not authenticity.

## Replay v1

The first newline-terminated JSON object has `format: "nex-market-data-replay-v1"` and `markets: [Market fields...]`. Subsequent lines:

- Frame: `{"type":"frame","wall_ns":1800000000000000000,"mono_ns":0,"wire":"...exact UTF-8 JSON text..."}`.
- Transport boundary: `{"type":"reset","conditions":["demo-1"]}`.
- Resync: `{"type":"resync","condition":"demo-1"}`, optionally with `metadata` matching the market schema for a tick transition.

The file is streamed with a per-line byte cap. It never uses the current time to interpret replay. The SHA-256 covers the canonical header, controls, and event decisions including frame raw digests and complete confirmed paired depths. Changing frame whitespace can change the digest; it proves identical replay output for identical input, not feed origin or full capture integrity. An invalid line causes exit 2 without a success summary. No persisted state is reused.

`--profile` reports nearest-rank p50/p95/p99/p99.9/max and sample count from the process's `perf_counter_ns`, capped at 200,000 frames. Timing covers strict frame decode, reconstruction, and local result generation, not file I/O, network, feed timing, hardware at a venue, or external callbacks in replay. A small fixture demonstrates semantics, not robust tail performance. The normal replay result does not contain timings.

## Limits

Synchronous and intended for one stream owner per instance. Concurrent callers need external synchronization. Validated means structurally consistent under these assumptions, not authenticated, tradeable, suitable for any financial use, or compatible with every possible feed. Feed capture, retries, heartbeat, access controls, and other networking are explicitly out of scope.

## Relationship to Polymarket NEX

The [official sequencing guide](https://docs.polymarket.com/nex/market-feed-sequencing) describes a shared market counter, separate outcome cursors, mirrored sequence numbers, an unsequenced initial snapshot, and recovery through resubscription. This toolkit models those concepts offline. Its strict freshness and pair-skew gates, conflicting-current-delta behavior, and optional hash verifier are local choices, not venue requirements. The library does not automatically resubscribe, verify the venue hash, or qualify post-trade full books from production; the project's supplied fixtures are synthetic. For a live integration use the official SDK and verify actual events independently.

## Public API and diagnostics

- `Market(condition, yes, no, tick_size, observed_ns)`: immutable caller-owned identity and observed metadata; pass a `Decimal` tick.
- `BookReconstructor(markets)`: synchronous in-memory reconstruction over a caller-supplied iterable. Call `apply(raw, wall_ns=…, mono_ns=…)` for each captured frame. Inspect `confirmed` and `fences` on its result.
- `reset_transport(conditions)` invalidates the named local books; `resynchronize(condition, metadata=None)` is an explicit caller acknowledgement before feeding fresh snapshots. Never reuse cached pairs across a reset.
- `replay(source, profile=False)`: consumes a binary newline-terminated JSONL stream and produces a summary. Protocol input failures carry the physical line number; never treat a prior successful summary as evidence for a refused file.

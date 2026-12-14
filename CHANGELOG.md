# Changelog

## 0.1.0rc2 (2026-12-14)

- Replay diagnostics include the failing JSONL line number.
- Optional CSV summaries for local scripts and profiling comparisons.
- CI asserts a known synthetic reconstruction digest and checks CLI failures.
- Added a gap/recovery walkthrough and contributor roadmap.
- Expanded the Quick Start, public API documentation, and contributor templates.

Experimental pre-release. Validation uses synthetic local inputs; live NEX compatibility is not verified. No networking or trading functionality.

## 0.1.0rc1 (first public pre-release)

- Binary market book reconstruction with scoped fences, paired sequence/epoch validation, and explicit resynchronization.
- Consecutive same-sequence full snapshots now advance the paired refresh threshold to the latest material depth change; an older peer snapshot cannot publish a mismatched pair.
- Bounded deterministic JSONL replay and opt-in local profiling.
- Standalone standard library runtime, synthetic regression cases, and local build and test commands.
- MIT licensing and least-privilege GitHub Actions.

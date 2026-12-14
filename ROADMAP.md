# Roadmap

The project stays offline and synthetic-first until independent evidence justifies a broader compatibility claim. These are contributor-ready proposals, not filed issues or promised release dates.

| Proposal | Labels | Acceptance criteria |
|---|---|---|
| Add a transport-reset walkthrough | good first issue, documentation | Use generated JSONL to show a one-sided snapshot after reset cannot republish; include an expected digest. |
| Document how to sanitize a local capture | documentation, help wanted | Explain preserving raw frame bytes and clocks; include one synthetic redaction example and no real identifiers or credentials. |
| Add fixture coverage for alternative post-trade full-book shapes | help wanted, enhancement | Cite the current official schema, add synthetic fixtures, and distinguish supported from rejected shapes. |
| Add a compact replay summary schema | enhancement | Document stable JSON fields and CSV metrics, including nil distribution for an input with zero frames. |

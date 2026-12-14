# Contributing

For non-security bugs and proposals, open an issue or pull request. See SECURITY.md for sensitive reports. Missing cases should come with small synthetic or expressly redistributable fixtures. Never submit production captures, account material, endpoints, credentials, or personal identifiers.

Run `PYTHONPATH=src python -m unittest discover -s tests -v` and check that local replay is deterministic. Keep the core offline. Preserve scoped fail-closed behavior and backwards-compatible documented input semantics; explain changes to the replay contract and update the changelog.

For a first contribution, read the [roadmap](ROADMAP.md) and include a synthetic reproducer. Run `PYTHONPATH=src python -m unittest discover -s tests -v`. Keep observed production compatibility claims out of patches without independently verifiable evidence. Do not include private captures, access tokens, or real account data.

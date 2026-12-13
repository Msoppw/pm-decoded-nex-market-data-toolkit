# Source provenance and release checklist

- The parser and state-machine approach derive from an existing PM DECODED first-party adapter. Examples and tests are newly authored using fictitious identifiers, prices, and ingress timestamps. No venue SDK, venue fixture, copied logs, or archived captures are bundled.
- The package declares no runtime dependencies. Modules import only the Python standard library and local modules. The build backend is setuptools (a build tool, not bundled library code); the GitHub workflow invokes only GitHub-maintained checkout and Python setup actions pinned to full commit IDs. No third-party application source is vendored or relicensed.
- The maintainer approved release of this standalone package under the MIT license. This is a technical provenance inventory, not a review of third-party trademarks or the redistribution rights of user-supplied data. The toolkit is not affiliated with any venue.
- Keep existing captures private. Prefer generated or expressly licensed samples, and check redistribution terms independently when preparing a public release. The toolkit does not guarantee rights to redistribute data someone supplies.
- Synthetic fixtures document the supported input subset. Hosted CI and synthetic captures do not validate compatibility with a live deployment.

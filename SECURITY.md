# Security

This candidate reconstructs public-data input and never initiates a connection. Local captures are still untrusted. Size limits and strict decoding help contain malformed input; they do not prove that a feed or file is authentic. Use a resource-limited process for very large/untrusted input. Never pass account or credential data. Only run hash callbacks you trust.

Use GitHub private vulnerability reporting for sensitive issues when enabled. If it is unavailable, do not disclose the vulnerability in a public issue. Include a minimal synthetic example. Do not post real captures, endpoints, credentials, personal information, or operational details. No response-time commitment is made for this pre-release.

For parser or disclosure bugs, use GitHub's private vulnerability reporting if enabled; otherwise request a private reporting channel without posting exploit details or captures. Treat untrusted recordings as untrusted input even with line and frame limits: isolate processing and enforce caller-owned total file size/time limits. The runtime has no third-party dependencies; packaging still depends on setuptools and CI downloads pinned Actions.

# Security

This candidate reconstructs public-data input and never initiates a connection. Local captures are still untrusted. Size limits and strict decoding help contain malformed input; they do not prove that a feed or file is authentic. Use a resource-limited process for very large/untrusted input. Never pass account or credential data. Only run hash callbacks you trust.

Use GitHub private vulnerability reporting for sensitive issues when enabled. If it is unavailable, do not disclose the vulnerability in a public issue. Include a minimal synthetic example. Do not post real captures, endpoints, credentials, personal information, or operational details. No response-time commitment is made for this pre-release.

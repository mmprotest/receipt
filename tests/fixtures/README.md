# Test fixtures

`fingerprint-v1.json` freezes one canonical JSON payload and its SHA-256. Unit tests
verify it byte-for-byte. Integration cases create real temporary Git repositories
so the fixture is independent of local paths, clocks, and Git object databases.

`receipt-v1-hash.json` freezes the canonical final-receipt SHA-256 calculation with
the `receipt_sha256` field omitted.

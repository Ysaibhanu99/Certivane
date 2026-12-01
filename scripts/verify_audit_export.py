"""Offline verifier for an exported Certivane audit ledger.

Usage:
    python -m scripts.verify_audit_export audit_export.json

Accepts a JSON list of entries (GET /audit/entries output) or {"entries": [...]}.
Reconstructs the SHA-256 hash chain without database access and verifies that
truncated entries (AUDIT-07) are bound to their original_payload_hash.
Exit code: 0 = intact, 1 = broken/malformed, 2 = usage error.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.audit import verify_audit_entries


def main(argv):
    if len(argv) != 2:
        print("usage: python -m scripts.verify_audit_export <audit_export.json>")
        return 2
    with open(argv[1], "r", encoding="utf-8") as f:
        data = json.load(f)

    entries = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        print("Invalid export: expected a JSON list of entries or {'entries': [...]}.")
        return 1

    valid, total, broken_id, message = verify_audit_entries(entries)
    print(message)
    if not valid:
        print(f"First broken entry: {broken_id}")
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

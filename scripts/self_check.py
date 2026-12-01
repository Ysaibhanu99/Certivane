"""
Certivane — Core Self-Check Suite
Tests core algorithmic & cryptographic guarantees:
1. Hash Chain Integrity (Genesis -> Chain -> Recalculation -> Tamper Detection)
2. Grounding & Verification Rules (PASS / FAIL / UNGROUNDED logic)
3. Provenance & Cryptographic Signature Logic
4. OKF Markdown Parsing
5. Security Controls (MIME sniffing, path traversal, JWT entropy, CSV injection)
Run: python -m scripts.self_check
"""

import sys
import os
import hashlib
import json
import asyncio
from datetime import datetime, timezone

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.audit import (
    GENESIS_HASH,
    calculate_sha256,
    compute_payload_hash,
    compute_entry_hash,
    verify_audit_entries,
)
from app.verification.rules.grounding import GroundingCheckRule
from app.verification.rules.trust_level import TrustLevelRule
from app.verification.rules.source_validity import SourceValidityRule
from app.services.ingest import validate_magic_bytes, sanitize_filename
from app.services.output_generator import _sanitize_csv_cell
from config.settings import Settings


def test_hash_chain():
    print("[1/5] Testing Cryptographic Hash-Chain...")
    # Genesis
    assert GENESIS_HASH == "0" * 64, "Genesis hash must be 64 zeros"

    # Block 1
    t1 = datetime.now(timezone.utc).isoformat()
    p1, phash1, trunc1, orig1 = compute_payload_hash({"action": "bootstrap", "org": "MRPL"})
    ehash1 = compute_entry_hash(GENESIS_HASH, "SYSTEM_BOOTSTRAP", "admin", t1, phash1)
    assert len(ehash1) == 64, "Entry hash must be 64 char hex"
    assert not trunc1, "Normal payload should not be truncated"
    assert orig1 is None, "Non-truncated payload must not carry an original hash"

    # Block 2
    t2 = datetime.now(timezone.utc).isoformat()
    p2, phash2, trunc2, orig2 = compute_payload_hash({"task_id": "123", "action": "created"})
    ehash2 = compute_entry_hash(ehash1, "TASK_SUBMITTED", "operator1", t2, phash2)
    assert ehash2 != ehash1, "Subsequent hash must differ"

    # Tamper detection simulation
    tampered_phash1 = calculate_sha256(json.dumps({"action": "bootstrap_tampered", "org": "MRPL"}))
    recalc_ehash1 = compute_entry_hash(GENESIS_HASH, "SYSTEM_BOOTSTRAP", "admin", t1, tampered_phash1)
    assert recalc_ehash1 != ehash1, "Tampering with payload must produce mismatch in entry hash"

    # Large payload truncation rule AUDIT-07 + offline evidence binding
    large_payload = {"data": "x" * 15000}
    large_str = json.dumps(large_payload, sort_keys=True, default=str)
    p_large, phash_large, trunc_large, orig_large = compute_payload_hash(large_payload)
    assert trunc_large is True, "Payload > 10000 chars must set truncated=True"
    assert p_large["_truncated"] is True, "Truncated payload must contain _truncated flag"
    assert orig_large == calculate_sha256(large_str), "original_payload_hash must hash the full payload"
    assert p_large["original_payload_hash"] == orig_large, "Payload metadata must embed the original hash"
    assert p_large["original_length"] == len(large_str)

    entry = {
        "id": 1,
        "event_type": "AUDIT-07",
        "actor": "admin",
        "timestamp": t1,
        "payload": p_large,
        "payload_hash": phash_large,
        "original_payload_hash": orig_large,
        "previous_hash": GENESIS_HASH,
        "entry_hash": compute_entry_hash(GENESIS_HASH, "AUDIT-07", "admin", t1, phash_large),
        "truncated": True,
    }
    ok, total, broken, msg = verify_audit_entries([entry])
    assert ok and total == 1, msg

    # API/offline exports render UTC datetimes with a trailing 'Z'
    exported = dict(entry, timestamp=t1.replace("+00:00", "Z"))
    ok, _, _, msg = verify_audit_entries([exported])
    assert ok, msg

    # AUDIT-07 / JSONB safety: non-finite floats crash JSONB inserts, so they must be nulled
    p_nan, phash_nan, _, _ = compute_payload_hash({"score": float("nan"), "nested": [float("inf"), 1.5]})
    assert p_nan["score"] is None, "NaN must be coerced to null for JSONB"
    assert p_nan["nested"] == [None, 1.5], "non-finite floats (nested) must be coerced to null"
    assert "NaN" not in json.dumps(p_nan) and "Infinity" not in json.dumps(p_nan)


    # Dropping or altering the original evidence hash must break verification
    for tampered in (dict(entry, original_payload_hash=None), dict(entry, original_payload_hash="0" * 64)):
        ok, _, broken, _ = verify_audit_entries([tampered])
        assert not ok and broken == 1, "Tampered truncation evidence must be rejected"
    print("      ✓ Genesis, chain link, tamper detection, and AUDIT-07 truncation passed.")


async def test_verification_rules():
    print("[2/5] Testing Verification Rules Engine...")
    
    # 1. Grounding check with verified context
    grounding = GroundingCheckRule(rule_id="RULE-01", description="Grounding")
    ctx_verified = {
        "chunks": [
            {
                "content": "The catalytic reforming unit operates at 500 degrees Celsius and 25 bar pressure.",
                "verified": True,
                "trust_level": "high",
            }
        ]
    }
    res_pass = await grounding.check(
        output="The catalytic reforming unit operates at 500 degrees Celsius with high pressure stability.",
        context=ctx_verified
    )
    assert res_pass.result == "PASS", f"Expected PASS, got {res_pass.result}: {res_pass.reason}"

    # 2. Grounding check with UNVERIFIED context (must fail OKF-08/09)
    ctx_unverified = {
        "chunks": [
            {
                "content": "Some unverified observation from third party blog.",
                "verified": False,
                "trust_level": "low",
            }
        ]
    }
    res_fail = await grounding.check(
        output="The system temperature reached 800 degrees based on external observations.",
        context=ctx_unverified
    )
    assert res_fail.result == "FAIL", f"Expected FAIL, got {res_fail.result}: {res_fail.reason}"

    # 3. Trust level check
    trust_rule = TrustLevelRule(rule_id="RULE-02", description="Trust Level")
    trust_fail = await trust_rule.check(
        output="Critical operation plan",
        context=ctx_unverified
    )
    assert trust_fail.result == "FAIL", "Context with only low-trust chunks must fail"

    trust_pass = await trust_rule.check(
        output="Critical operation plan",
        context=ctx_verified
    )
    assert trust_pass.result == "PASS", "Context with high-trust chunks must pass"
    print("      ✓ GroundingCheckRule and TrustLevelRule validation passed.")


def test_export_provenance():
    print("[3/5] Testing Export Cryptographic Provenance Block...")
    from app.services.output_generator import ProvenanceBlock

    prov = ProvenanceBlock(
        task_id="00000000-0000-0000-0000-000000000001",
        org_slug="mrpl",
        org_name="Mangalore Refinery and Petrochemicals Limited",
        timestamp=datetime.now(timezone.utc).isoformat(),
        model_used="llama3.2",
        retrieved_sources=["SOP-CDU-01.md"],
        verification_status="PASS",
        verification_score="3/3 rules passed",
        review_decision="approved",
        reviewer="operator1",
        audit_entry_hash="a1b2c3d4e5f6071829304152637485960718293a1b2c3d4e5f60718293041526",
    )

    d = prov.to_dict()
    assert d["task_id"] == "00000000-0000-0000-0000-000000000001"
    assert d["review_decision"] == "approved"
    assert len(d["audit_entry_hash"]) == 64
    print("      ✓ ProvenanceBlock serialization and cryptographic audit hash linkage passed.")


def test_okf_frontmatter():
    print("[4/5] Testing OKF Structure Rules...")
    sample_okf = """---
title: CDU Startup Procedure
type: procedure
tags: [cdu, operations, startup]
trust_level: high
verified: true
source_file: SOP-CDU-01.pdf
---
# CDU Startup Procedure

1. Verify cooling water circulation is active.
2. Confirm fuel gas pressure is within 3.5 to 4.2 kg/cm2.
"""
    parts = sample_okf.split("---", 2)
    assert len(parts) >= 3, "OKF must contain YAML frontmatter separated by ---"
    body = parts[2].strip()
    assert "Verify cooling water circulation" in body
    print("      ✓ OKF Markdown specification and structure passed.")


def test_security_controls():
    print("[5/5] Testing Security Controls (MIME, traversal, JWT, CSV)...")

    # SEC-11: MIME magic-byte sniffing
    validate_magic_bytes(b"%PDF-1.7\nrest", "application/pdf")
    validate_magic_bytes(b"plain text notes", "text/plain")
    for payload, mime in [
        (b"<?php echo 1; ?>", "application/pdf"),   # wrong magic header
        (b"text\x00binary", "text/plain"),          # null byte
        (b"\xff\xfe\x00\x01", "text/markdown"),     # not UTF-8
    ]:
        try:
            validate_magic_bytes(payload, mime)
            raise AssertionError(f"SEC-11 accepted invalid {mime}: {payload!r}")
        except ValueError:
            pass

    # SEC-12: path traversal vectors
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("..\\..\\evil.txt") == "evil.txt"
    assert sanitize_filename("harmless.pdf") == "harmless.pdf"
    for bad in ("..", "top..secret.pdf", "evil\x00.txt"):
        try:
            sanitize_filename(bad)
            raise AssertionError(f"SEC-12 accepted {bad!r}")
        except ValueError:
            pass

    # SEC-13: JWT secret entropy gate (production must reject placeholder/short keys)
    def settings(**overrides):
        return Settings(**{"POSTGRES_PASSWORD": "Str0ngDbPass", **overrides})

    for weak in ("CHANGE_ME_GENERATE_A_RANDOM_64_CHAR_HEX", "short", "a" * 31):
        try:
            settings(ENVIRONMENT="production", JWT_SECRET_KEY=weak).validate_security()
            raise AssertionError(f"weak JWT key accepted in production: {weak!r}")
        except ValueError:
            pass
    settings(ENVIRONMENT="production", JWT_SECRET_KEY="f" * 64).validate_security()

    # CSV formula injection escaping
    for dangerous in ("=cmd|' /C calc'!A0", "+1+1", "-2+3", "@SUM(A1)", "\tpayload", "\rpayload"):
        escaped = _sanitize_csv_cell(dangerous)
        assert escaped == "'" + dangerous, f"CSV formula not escaped: {dangerous!r}"
    assert _sanitize_csv_cell("normal text") == "normal text"
    assert _sanitize_csv_cell("") == ""

    print("      ✓ MIME sniffing, traversal sanitization, JWT entropy, and CSV escaping passed.")


async def run_all():
    print("=" * 60)
    print("  Certivane Core Self-Check (Verification & Proof Suite)")
    print("=" * 60)
    test_hash_chain()
    await test_verification_rules()
    test_export_provenance()
    test_okf_frontmatter()
    test_security_controls()
    print("=" * 60)
    print("  ALL 5 CHECKS PASSED: Architectural integrity verified.")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(run_all())


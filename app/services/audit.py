"""
Certivane — Audit Log Service (Hash-Chained & Tamper-Evident)
Enforces:
- AUDIT-02: Schema conformance
- AUDIT-03: entry_hash = SHA256(previous_hash || event_type || actor || timestamp || payload_hash)
- AUDIT-04: First entry previous_hash = '0'*64
- AUDIT-05: Chain verification across all entries
- AUDIT-07: Truncation if payload string > 10,000 chars
"""

import hashlib
import json
import math
import uuid
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Tuple
from sqlalchemy import select, desc, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.audit import AuditLog

GENESIS_HASH = "0" * 64
MAX_PAYLOAD_CHARS = 10000


def calculate_sha256(content: str) -> str:
    """Return SHA-256 hex digest of string."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _json_safe(value: Any) -> Any:
    """Coerce values JSONB cannot store (NaN/Infinity) into null, recursively.

    json.dumps emits bare NaN/Infinity tokens that PostgreSQL JSONB rejects, which
    would abort the whole transaction; the audit ledger is the trust boundary so it
    must never let a non-finite float reach the database.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def compute_payload_hash(payload: Dict[str, Any]) -> Tuple[Dict[str, Any], str, bool, Optional[str]]:
    """
    Format payload, apply truncation rule AUDIT-07 if length exceeds 10,000 chars,
    and compute payload SHA-256.

    Fine: the SHA-256 of the ORIGINAL full payload is always computed and returned
    (original_payload_hash), so truncated entries remain verifiable evidence:
    the hash binds the log entry to the full, un-truncated payload.
    """
    payload = _json_safe(payload)
    payload_str = json.dumps(payload, sort_keys=True, default=str)
    truncated = False
    original_payload_hash: Optional[str] = None

    if len(payload_str) > MAX_PAYLOAD_CHARS:
        truncated = True
        # Preserve evidentiary proof BEFORE truncation discards data
        original_payload_hash = calculate_sha256(payload_str)
        # Keep structured indicator and truncate content
        payload = {
            "_truncated": True,
            "preview": payload_str[:MAX_PAYLOAD_CHARS],
            "original_length": len(payload_str),
            "original_payload_hash": original_payload_hash
        }
        payload_str = json.dumps(payload, sort_keys=True, default=str)

    payload_hash = calculate_sha256(payload_str)
    return payload, payload_hash, truncated, original_payload_hash


def compute_entry_hash(
    previous_hash: str,
    event_type: str,
    actor: str,
    timestamp_str: str,
    payload_hash: str
) -> str:
    """
    AUDIT-03:
    entry_hash = SHA256(previous_hash || event_type || actor || timestamp || payload_hash)
    """
    raw = f"{previous_hash}{event_type}{actor}{timestamp_str}{payload_hash}"
    return calculate_sha256(raw)


async def get_latest_entry_hash(db: AsyncSession, org_id: uuid.UUID) -> str:
    """Retrieve hash of the most recent audit entry for the org, or GENESIS_HASH if empty."""
    stmt = (
        select(AuditLog.entry_hash)
        .where(AuditLog.org_id == org_id)
        .order_by(desc(AuditLog.id))
        .limit(1)
    )
    result = await db.execute(stmt)
    latest_hash = result.scalar_one_or_none()
    return latest_hash if latest_hash else GENESIS_HASH


async def record_audit_event(
    db: AsyncSession,
    event_type: str,
    actor: str,
    org_id: uuid.UUID,
    payload: Dict[str, Any],
    timestamp: Optional[datetime] = None
) -> AuditLog:
    """
    Create and persist a new hash-chained audit log entry.
    """
    now = timestamp or datetime.now(timezone.utc)
    # Ensure standardized ISO format string for deterministic hashing
    timestamp_str = now.isoformat()

    # AUDIT-03: the tail read + insert must be atomic or concurrent writers fork the
    # chain. A transaction-scoped advisory lock, keyed per org, serialises appends.
    # ponytail: held until the enclosing transaction commits, so concurrent pipelines
    # in one org serialise (ceiling: throughput). Upgrade to a dedicated short audit
    # transaction or a sequencer if append contention ever matters.
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"audit_chain:{org_id}"},
    )

    sanitized_payload, payload_hash, truncated, original_payload_hash = compute_payload_hash(payload)
    previous_hash = await get_latest_entry_hash(db, org_id)
    entry_hash = compute_entry_hash(
        previous_hash=previous_hash,
        event_type=event_type,
        actor=actor,
        timestamp_str=timestamp_str,
        payload_hash=payload_hash
    )

    entry = AuditLog(
        event_type=event_type,
        actor=actor,
        org_id=org_id,
        timestamp=now,
        payload=sanitized_payload,
        payload_hash=payload_hash,
        original_payload_hash=original_payload_hash,
        previous_hash=previous_hash,
        entry_hash=entry_hash,
        truncated=truncated
    )

    db.add(entry)
    await db.flush()  # assign ID and validate trigger constraints
    return entry


async def verify_audit_chain(
    db: AsyncSession,
    org_id: uuid.UUID
) -> Tuple[bool, int, Optional[int], str]:
    """
    AUDIT-05: Recalculate every entry's hash from scratch and report any mismatch.
    Returns: (is_valid, total_checked, first_broken_id, message)
    """
    stmt = (
        select(AuditLog)
        .where(AuditLog.org_id == org_id)
        .order_by(AuditLog.id.asc())
    )
    result = await db.execute(stmt)
    entries = result.scalars().all()

    return verify_audit_entries(entries)


def _entry_get(entry: Any, field: str, default: Any = None) -> Any:
    """Read a field from an ORM row or an offline JSON export dict."""
    if isinstance(entry, dict):
        return entry.get(field, default)
    return getattr(entry, field, default)


def _iso_timestamp(value: Any) -> str:
    """Normalise DB datetimes and exported ISO strings (incl. 'Z') to isoformat."""
    if isinstance(value, datetime):
        return value.isoformat()
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).isoformat()


def verify_audit_entries(entries: Any) -> Tuple[bool, int, Optional[int], str]:
    """
    AUDIT-05/AUDIT-07: Verify a full chain from ORM rows or an offline JSON export.

    Truncated entries are validated against the stored original_payload_hash so a
    preview is provably linked to the full evidence hash even without the original
    payload. Entries are sorted by id so paginated exports can be concatenated.
    """
    entries = sorted(entries, key=lambda e: _entry_get(e, "id"))
    if not entries:
        return True, 0, None, "Audit chain is empty and valid."

    expected_previous = GENESIS_HASH

    for entry in entries:
        entry_id = _entry_get(entry, "id")
        previous_hash = _entry_get(entry, "previous_hash")
        event_type = _entry_get(entry, "event_type")
        actor = _entry_get(entry, "actor")
        payload_hash = _entry_get(entry, "payload_hash")
        entry_hash = _entry_get(entry, "entry_hash")
        truncated = bool(_entry_get(entry, "truncated"))
        original_payload_hash = _entry_get(entry, "original_payload_hash")
        payload = _entry_get(entry, "payload")

        # Check previous_hash link
        if previous_hash != expected_previous:
            return False, len(entries), entry_id, (
                f"Broken chain link at entry ID {entry_id}: "
                f"stored previous_hash='{previous_hash}', expected='{expected_previous}'"
            )

        # Re-verify payload hash against the stored (possibly truncated) payload
        if not isinstance(payload, dict):
            return False, len(entries), entry_id, (
                f"Malformed payload at entry ID {entry_id}: expected a JSON object."
            )
        payload_str = json.dumps(payload, sort_keys=True, default=str)
        recalculated_payload_hash = calculate_sha256(payload_str)
        if recalculated_payload_hash != payload_hash:
            return False, len(entries), entry_id, (
                f"Payload tamper detected at entry ID {entry_id}: "
                f"stored hash='{payload_hash}', recalculated='{recalculated_payload_hash}'"
            )

        # AUDIT-07: truncated evidence must carry a bound original payload hash
        if truncated:
            if not isinstance(original_payload_hash, str) or len(original_payload_hash) != 64:
                return False, len(entries), entry_id, (
                    f"Missing original_payload_hash at truncated entry ID {entry_id}."
                )
            if payload.get("_truncated") is not True:
                return False, len(entries), entry_id, (
                    f"Truncated entry ID {entry_id} lacks the _truncated marker."
                )
            if payload.get("original_payload_hash") != original_payload_hash:
                return False, len(entries), entry_id, (
                    f"Truncation metadata mismatch at entry ID {entry_id}: payload field "
                    f"does not match stored original_payload_hash."
                )
            original_length = payload.get("original_length")
            preview = payload.get("preview")
            if not isinstance(original_length, int) or original_length <= MAX_PAYLOAD_CHARS:
                return False, len(entries), entry_id, (
                    f"Invalid original_length at truncated entry ID {entry_id}."
                )
            if not isinstance(preview, str) or len(preview) != MAX_PAYLOAD_CHARS:
                return False, len(entries), entry_id, (
                    f"Invalid preview length at truncated entry ID {entry_id}."
                )
        elif original_payload_hash is not None:
            return False, len(entries), entry_id, (
                f"Unexpected original_payload_hash on non-truncated entry ID {entry_id}."
            )

        # Re-verify entry hash
        timestamp_str = _iso_timestamp(_entry_get(entry, "timestamp"))
        recalculated_entry_hash = compute_entry_hash(
            previous_hash=previous_hash,
            event_type=event_type,
            actor=actor,
            timestamp_str=timestamp_str,
            payload_hash=payload_hash
        )
        if recalculated_entry_hash != entry_hash:
            return False, len(entries), entry_id, (
                f"Entry hash mismatch at entry ID {entry_id}: "
                f"stored='{entry_hash}', recalculated='{recalculated_entry_hash}'"
            )

        expected_previous = entry_hash

    return True, len(entries), None, f"Audit chain verified successfully ({len(entries)} entries intact)."

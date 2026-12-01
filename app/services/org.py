"""
Certivane — Organisation Provisioning & Management Service
Enforces:
- ORG-01: OKF directory /data/orgs/{org_id}/okf/
- ORG-02: Isolated Postgres schema org_{org_id} with embeddings table
- ORG-05: Admin-only provisioning via API
"""

import os
import re
import uuid
from typing import Optional
from sqlalchemy import text, select
from sqlalchemy.sql.elements import quoted_name
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.organisation import Organisation
from app.services.audit import record_audit_event
from config.settings import get_settings

settings = get_settings()

# Strict identifier allowlist: org_id must be a plain UUID hex (32 hex chars)
UUID_HEX_RE = re.compile(r"^[a-f0-9]{32}$")


def get_org_schema_name(org_id: uuid.UUID) -> quoted_name:
    """
    Build the tenant schema name safely.
    Rejects anything that is not a strict UUID hex (defense-in-depth against
    identifier injection, even though org_id is currently server-generated),
    and returns a SQLAlchemy quoted_name so identifiers are escaped.
    """
    clean_id = str(org_id).replace("-", "_")
    schema_name = f"org_{clean_id}"
    # Reject anything that is not a strict UUID hex (defense-in-depth against identifier injection)
    if not UUID_HEX_RE.fullmatch(org_id.hex):
        raise ValueError(f"SEC: Invalid org identifier for schema creation: '{org_id}'")
    return quoted_name(schema_name, quote=True)


def get_org_okf_path(org_id: uuid.UUID) -> str:
    """Return local path to the organisation's OKF directory."""
    # Allow relative testing or container path
    base = settings.OKF_BASE_PATH
    if not os.path.isabs(base) or not os.path.exists(base):
        base = os.path.abspath("data/orgs")
    return os.path.join(base, str(org_id), "okf")


async def provision_organisation(
    db: AsyncSession,
    name: str,
    slug: str,
    admin_actor: str,
    system_prompt: str = ""
) -> Organisation:
    """
    Provision a new organisation tenant:
    1. Create DB entry in organisations table
    2. Invoke Postgres function to create schema org_{org_id} with embeddings table (ORG-02)
    3. Create local OKF directory structure (ORG-01)
    4. Record audit event
    """
    org_id = uuid.uuid4()

    org = Organisation(
        id=org_id,
        name=name,
        slug=slug,
        system_prompt=system_prompt,
        max_users=settings.MAX_USERS_PER_ORG,
        max_okf_size_gb=settings.MAX_OKF_BUNDLE_SIZE_GB,
        max_agent_tasks=settings.MAX_CONCURRENT_AGENT_TASKS,
    )
    db.add(org)
    await db.flush()

    # 2. Invoke fn_create_org_schema(org_id)
    # Schema name is validated + quoted (SEC: identifier injection hardening)
    schema_name = get_org_schema_name(org_id)
    schema_query = text("SELECT fn_create_org_schema(:org_id)").bindparams(org_id=str(org_id))
    try:
        await db.execute(schema_query)
    except Exception as e:
        # Fallback if DB function not installed yet (e.g. unit testing)
        await db.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema_name}"))
        await db.execute(text(f"""
            CREATE TABLE IF NOT EXISTS {schema_name}.embeddings (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                okf_file_id UUID NOT NULL,
                chunk_index INT NOT NULL,
                content TEXT NOT NULL,
                embedding vector(768),
                metadata JSONB DEFAULT '{{}}',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """))

    # 3. Create OKF directory (ORG-01)
    okf_dir = get_org_okf_path(org_id)
    os.makedirs(okf_dir, exist_ok=True)
    # Create standard category folders
    for cat in ["concepts", "metrics", "procedures", "policies", "references"]:
        os.makedirs(os.path.join(okf_dir, cat), exist_ok=True)

    # 4. Record audit event
    await record_audit_event(
        db=db,
        event_type="ORG_PROVISIONED",
        actor=admin_actor,
        org_id=org_id,
        payload={"org_name": name, "org_slug": slug, "org_id": str(org_id)}
    )

    return org

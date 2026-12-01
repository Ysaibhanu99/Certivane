"""
Certivane -- Bootstrap Script
Creates the first organisation and org_admin user.
Run once after database initialisation:
    python -m scripts.bootstrap
"""

import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import AsyncSessionLocal, engine, Base
from app.models.organisation import Organisation
from app.models.user import User
from app.models.audit import AuditLog
from app.models.task import AgentTask, VerificationResult, Review, OKFFile, UploadedFile
from app.services.org import provision_organisation
from app.services.auth import hash_password
from app.services.audit import record_audit_event
from config.settings import get_settings

settings = get_settings()


async def bootstrap():
    print("=" * 60)
    print("  Certivane Bootstrap -- First-Run Setup")
    print("=" * 60)

    async with AsyncSessionLocal() as db:
        try:
            print("\n[1/3] Provisioning default organisation...")
            org = await provision_organisation(
                db=db,
                name="MRPL",
                slug="mrpl",
                admin_actor="system_bootstrap",
                system_prompt=(
                    "You are an AI assistant for MRPL (Mangalore Refinery and Petrochemicals Limited). "
                    "Provide accurate, safety-conscious responses grounded in verified operational knowledge. "
                    "Always cite your sources and flag any uncertainty."
                )
            )
            print(f"    Organisation: {org.name} (id={org.id})")

            print("\n[2/3] Creating org_admin user...")
            admin = User(
                org_id=org.id,
                username="admin",
                email="admin@mrpl.local",
                password_hash=hash_password("Certivane@2026"),
                role="org_admin"
            )
            db.add(admin)
            await db.flush()
            print(f"    Username: admin")
            print(f"    Password: Certivane@2026")
            print(f"    Role: org_admin")

            print("\n[3/3] Creating demo operator and auditor users...")
            operator = User(
                org_id=org.id,
                username="operator1",
                email="operator1@mrpl.local",
                password_hash=hash_password("Operator@2026"),
                role="operator"
            )
            auditor = User(
                org_id=org.id,
                username="auditor1",
                email="auditor1@mrpl.local",
                password_hash=hash_password("Auditor@2026"),
                role="auditor"
            )
            db.add(operator)
            db.add(auditor)
            await db.flush()
            print(f"    operator1 / Operator@2026 (operator)")
            print(f"    auditor1  / Auditor@2026  (auditor)")

            await record_audit_event(
                db=db,
                event_type="SYSTEM_BOOTSTRAP",
                actor="system_bootstrap",
                org_id=org.id,
                payload={
                    "admin_user": "admin",
                    "operator_user": "operator1",
                    "auditor_user": "auditor1",
                    "org_name": org.name,
                    "rules_version": settings.RULES_VERSION
                }
            )

            await db.commit()

            print("\n" + "=" * 60)
            print("  Bootstrap complete!")
            print('  Login: POST /auth/login')
            print('  Body: {"username":"admin","password":"Certivane@2026","org_slug":"mrpl"}')
            print("=" * 60)

        except Exception as e:
            await db.rollback()
            print(f"\n[ERROR] Bootstrap failed: {e}")
            raise


if __name__ == "__main__":
    asyncio.run(bootstrap())

"""
Certivane — Pluggable Verification Engine
Enforces:
- PIPE-15: Mandatory execution on all agent outputs
- PIPE-16: Sequential execution, single failure marks overall FAIL
- PIPE-17: Config-driven plugin loader via config/rules.yaml
- PIPE-19: Mandatory VERIFY audit logging
"""

import importlib
import os
import uuid
import yaml
from typing import List, Dict, Any, Tuple
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task import VerificationResult, AgentTask
from app.verification.base import BaseRule, VerificationRuleResult
from app.services.audit import record_audit_event


def load_rules_from_config(config_path: str = "config/rules.yaml") -> List[BaseRule]:
    """Dynamically instantiate rules declared in rules.yaml."""
    if not os.path.exists(config_path):
        return []

    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    rule_instances = []
    for item in data.get("rules", []):
        if not item.get("enabled", True):
            continue

        class_path = item["class"]
        module_name, class_name = class_path.rsplit(".", 1)
        try:
            mod = importlib.import_module(module_name)
            rule_cls = getattr(mod, class_name)
            rule_instance = rule_cls(
                rule_id=item["id"],
                description=item.get("description", "")
            )
            rule_instances.append(rule_instance)
        except Exception as e:
            print(f"[Warning] Failed to load rule {item['id']}: {e}")

    return rule_instances


async def run_verification_engine(
    db: AsyncSession,
    task: AgentTask,
    actor_username: str
) -> VerificationResult:
    """
    Run all registered verification rules on the agent's output.
    """
    rules = load_rules_from_config()
    rule_results: List[Dict[str, Any]] = []
    overall_result = "PASS"

    context = {
        "chunks": task.context_used.get("chunks", []) if task.context_used else [],
        "task_description": task.task_description,
        "org_id": task.org_id
    }

    output_text = task.agent_output or ""

    for rule in rules:
        try:
            res: VerificationRuleResult = await rule.check(output_text, context)
            rule_results.append({
                "rule_id": res.rule_id,
                "result": res.result,
                "reason": res.reason
            })
            if res.result == "FAIL":
                overall_result = "FAIL"
        except Exception as e:
            rule_results.append({
                "rule_id": rule.rule_id,
                "result": "FAIL",
                "reason": f"Execution error in rule: {str(e)}"
            })
            overall_result = "FAIL"

    # Persist in DB
    v_record = VerificationResult(
        task_id=task.id,
        org_id=task.org_id,
        overall_result=overall_result,
        rule_results=rule_results
    )
    db.add(v_record)
    await db.flush()

    # PIPE-19: Audit log verification event
    await record_audit_event(
        db=db,
        event_type="VERIFY",
        actor=f"verifier:{actor_username}",
        org_id=task.org_id,
        payload={
            "task_id": str(task.id),
            "overall_result": overall_result,
            "rules_checked_count": len(rule_results),
            "rule_results": rule_results
        }
    )

    return v_record

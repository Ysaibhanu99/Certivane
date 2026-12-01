"""
Certivane — Trust Level Verification Rule
"""

from typing import Dict, Any
from app.verification.base import BaseRule, VerificationRuleResult


class TrustLevelRule(BaseRule):
    """
    Fails if output relies exclusively on low-trust context sources.
    """
    async def check(self, output: str, context: Dict[str, Any]) -> VerificationRuleResult:
        chunks = context.get("chunks", [])
        if not chunks:
            return VerificationRuleResult(rule_id=self.rule_id, result="PASS")

        low_trust_count = sum(1 for c in chunks if c.get("trust_level") == "low")
        if low_trust_count == len(chunks):
            return VerificationRuleResult(
                rule_id=self.rule_id,
                result="FAIL",
                reason="TRUST_FAILURE: Output is derived exclusively from low-trust context."
            )

        return VerificationRuleResult(
            rule_id=self.rule_id,
            result="PASS",
            reason="Trust level check passed."
        )

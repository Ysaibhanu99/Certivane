"""
Certivane — Source Validity Verification Rule
Validates that every citation in the answer refers to a source that was actually
retrieved for this task. Catches fabricated provenance like
"Source: 'Java Language Specification'" or an external URL cited as evidence.
"""

import re
from typing import Dict, Any
from app.verification.base import BaseRule, VerificationRuleResult


class SourceValidityRule(BaseRule):
    """
    Verifies that cited sources in agent output correspond to legitimate source files.
    """
    async def check(self, output: str, context: Dict[str, Any]) -> VerificationRuleResult:
        chunks = context.get("chunks", [])
        known_sources = [c.get("source_file", "").lower() for c in chunks if c.get("source_file")]

        # URLs are never internal sources — citing one as evidence is ungrounded.
        if re.search(r'https?://', output, re.IGNORECASE):
            return VerificationRuleResult(
                rule_id=self.rule_id,
                result="FAIL",
                reason="INVALID_SOURCE: Answer cites an external URL; no such source exists in the knowledge base."
            )

        # Every "Source: <something>" segment must name one of the retrieved files.
        for segment in re.findall(r'Source[s]?\s*:\s*([^\n]{0,160})', output, re.IGNORECASE):
            seg = segment.lower()
            if not any(name in seg for name in known_sources if name):
                return VerificationRuleResult(
                    rule_id=self.rule_id,
                    result="FAIL",
                    reason=f"INVALID_SOURCE: Agent cited un-retrieved source '{segment[:80].strip()}'."
                )

        return VerificationRuleResult(
            rule_id=self.rule_id,
            result="PASS",
            reason="All cited sources validated against retrieved context."
        )

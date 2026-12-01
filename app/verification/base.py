"""
Certivane — Pluggable Verification Base Interface
Enforces:
- PIPE-17: BaseRule interface
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from pydantic import BaseModel


class VerificationRuleResult(BaseModel):
    rule_id: str
    result: str  # 'PASS' or 'FAIL'
    reason: Optional[str] = None
    details: Optional[Dict[str, Any]] = None


class BaseRule(ABC):
    """Abstract base class for all pluggable verification rules."""

    def __init__(self, rule_id: str, description: str = ""):
        self.rule_id = rule_id
        self.description = description

    @abstractmethod
    async def check(self, output: str, context: Dict[str, Any]) -> VerificationRuleResult:
        """
        Verify output against provided context.
        context includes:
        - chunks: list of retrieved context chunks
        - task_description: operator request
        - org_id: uuid
        - verified_okf_texts: list of texts from verified: true OKF files
        """
        pass

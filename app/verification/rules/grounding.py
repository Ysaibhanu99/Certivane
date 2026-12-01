"""
Certivane — Grounding Verification Rule
Enforces:
- OKF-08: Check against verified: true OKF files only
- OKF-09: Unverified claims flagged as UNGROUNDED
- Grounding is decided by a deterministic (temperature 0, JSON-mode) local LLM judge
  comparing the answer against the verified context. ponytail ceiling: the judge is
  the same local model that wrote the answer, so it is a heuristic entailment check,
  not a proof. Upgrade path: a small dedicated NLI model served locally.
"""

import json
from typing import Dict, Any
import httpx
from app.verification.base import BaseRule, VerificationRuleResult
from config.settings import get_settings

settings = get_settings()

REFUSAL_MARKER = "NOT_IN_KNOWLEDGE_BASE"

JUDGE_SYSTEM_PROMPT = """You are a strict fact-checking judge. You receive an ANSWER and a CONTEXT.
Decide whether every factual claim in the ANSWER is directly supported by the CONTEXT.
Reply ONLY with JSON: {"supported": true} or {"supported": false, "missing": "<claim not found>"}.
Rules:
- Paraphrasing of context content counts as supported.
- Any name, date, number, or fact that does not appear in the CONTEXT is unsupported.
- External sources, URLs, or general world knowledge do NOT count as support."""


async def _llm_judge(output: str, context_text: str) -> Dict[str, Any]:
    url = f"{settings.OLLAMA_HOST}/api/generate"
    payload = {
        "model": settings.OLLAMA_MODEL,
        "system": JUDGE_SYSTEM_PROMPT,
        "prompt": f"CONTEXT:\n{context_text[:8000]}\n\nANSWER:\n{output[:4000]}",
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.0, "seed": settings.OLLAMA_SEED},
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, json=payload)
    if resp.status_code != 200:
        raise RuntimeError(f"Judge model returned HTTP {resp.status_code}")
    data = resp.json()
    text = data.get("response") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("Judge model returned empty response")
    try:
        verdict = json.loads(text)
    except ValueError as e:
        raise RuntimeError("Judge model returned malformed JSON") from e
    if not isinstance(verdict, dict):
        raise RuntimeError("Judge model returned a non-object verdict")
    return verdict


class GroundingCheckRule(BaseRule):
    """
    Checks if output claims are supported by verified: true OKF files.
    """
    async def check(self, output: str, context: Dict[str, Any]) -> VerificationRuleResult:
        stripped = output.strip()
        # An honest refusal is grounded by definition — it claims nothing.
        if stripped.startswith(REFUSAL_MARKER):
            return VerificationRuleResult(
                rule_id=self.rule_id, result="PASS",
                reason="Answer is an explicit no-information refusal; nothing to ground."
            )

        chunks = context.get("chunks", [])
        verified_chunks = [c for c in chunks if c.get("verified") is True]

        if not chunks:
            if len(stripped) > 100:
                return VerificationRuleResult(
                    rule_id=self.rule_id,
                    result="FAIL",
                    reason="UNGROUNDED: Output contains substantive statements without any verified knowledge context."
                )
            return VerificationRuleResult(rule_id=self.rule_id, result="PASS")

        if not verified_chunks:
            return VerificationRuleResult(
                rule_id=self.rule_id,
                result="FAIL",
                reason="UNGROUNDED: Retrieved context contains no 'verified: true' knowledge files. Human override required."
            )

        # Cheap pre-check: answers that reach outside the knowledge base are
        # ungrounded by construction (world knowledge, external sources, URLs).
        lowered = stripped.lower()
        external_signals = ["http://", "https://", "external search", "further research"]
        for sig in external_signals:
            if sig in lowered:
                return VerificationRuleResult(
                    rule_id=self.rule_id,
                    result="FAIL",
                    reason=f"UNGROUNDED: Answer relies on outside knowledge ({sig!r}); knowledge base contains no such source."
                )

        context_text = "\n\n".join(c.get("content", "") for c in verified_chunks)
        try:
            verdict = await _llm_judge(stripped, context_text)
        except Exception as e:
            # Fail closed: a trust boundary must never PASS because the judge was down.
            return VerificationRuleResult(
                rule_id=self.rule_id,
                result="FAIL",
                reason=f"UNVERIFIABLE: grounding judge unavailable ({str(e)[:120]})."
            )
        if verdict.get("supported") is True:
            return VerificationRuleResult(
                rule_id=self.rule_id, result="PASS",
                reason=f"Grounded against {len(verified_chunks)} verified OKF source(s)."
            )
        missing = verdict.get("missing") or "claims not found in context"
        return VerificationRuleResult(
            rule_id=self.rule_id, result="FAIL",
            reason=f"UNGROUNDED: Unsupported claim(s): {str(missing)[:200]}"
        )

"""Runnable check for Ollama hardening: circuit breaker + strict response schema."""

import json

from app.services.circuit_breaker import CircuitBreaker, CircuitOpenError, get_breaker
from app.services.agent import parse_agent_response, OllamaResponseError


def check_breaker():
    b = CircuitBreaker("test", failure_threshold=3, recovery_seconds=30)
    assert b.allow_request()
    for _ in range(3):
        b.record_failure()
    assert b.state == "open"
    assert not b.allow_request(), "open breaker must reject"
    b.opened_at -= 31  # simulate the recovery window elapsing
    assert b.allow_request(), "half-open must allow a probe"
    b.record_failure()
    assert b.state == "open", "failed probe must re-open"
    assert not b.allow_request()
    b.opened_at -= 31
    assert b.allow_request()
    b.record_success()
    assert b.state == "closed" and b.failures == 0
    assert get_breaker("test2") is get_breaker("test2"), "registry must reuse instances"


def check_schema():
    good_list = json.dumps({
        "plan": [{"step_number": 1, "action": "Retrieve sources"}],
        "output": "Grounded answer.",
    })
    plan, output = parse_agent_response(good_list)
    assert plan["steps"][0]["action"] == "Retrieve sources"
    assert output == "Grounded answer."

    good_dict = json.dumps({
        "plan": {"steps": [{"step_number": 1, "action": "Summarise", "justification": "x", "expected_output": "y"}]},
        "output": "ok",
    })
    assert parse_agent_response(good_dict)[0]["steps"][0]["step_number"] == 1

    bad = [
        "not json at all",
        json.dumps({"output": "missing plan"}),
        json.dumps({"plan": [], "output": "empty plan"}),
        json.dumps({"plan": [{"step_number": 0, "action": "bad number"}], "output": "x"}),
        json.dumps({"plan": [{"step_number": 1, "action": ""}], "output": "x"}),
        json.dumps({"plan": [{"step_number": 1, "action": "ok"}], "output": "   "}),
        json.dumps(["plan"]),
    ]
    for payload in bad:
        try:
            parse_agent_response(payload)
            raise AssertionError(f"accepted malformed response: {payload!r}")
        except OllamaResponseError:
            pass

    assert issubclass(CircuitOpenError, RuntimeError)


if __name__ == "__main__":
    check_breaker()
    check_schema()
    print("Ollama circuit breaker + strict schema passing")

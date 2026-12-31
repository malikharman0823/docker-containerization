"""AI instruction-following accuracy tests with structured evaluation cases.

Deterministic format/content checks are asserted strictly. Subjective quality
observations are recorded separately in the JSON report without claiming that
keyword checks prove semantic correctness.
"""
import json
import re

import httpx
import pytest


def _ask_ollama(base_url: str, model: str, messages: list[dict[str, str]]) -> str:
    resp = httpx.post(
        f"{base_url}/api/chat",
        json={
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0},
        },
        timeout=httpx.Timeout(120.0, connect=5.0),
        trust_env=False,
    )
    resp.raise_for_status()
    return (resp.json().get("message") or {}).get("content", "").strip()


@pytest.mark.live_ai
def test_live_json_format_instruction_following(live_ollama_ready, benchmark_recorder):
    prompt = (
        'Return ONLY a valid JSON object with keys "language" (set to "python") '
        'and "version" (set to 3). Do not include markdown fences or extra text.'
    )
    context = [{"role": "user", "content": prompt}]
    actual = _ask_ollama(live_ollama_ready["base_url"], live_ollama_ready["model"], context)

    # Strip optional code fences only for diagnostic parsing, while checking strictness.
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", actual.strip(), flags=re.IGNORECASE)
    parsed = None
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        parsed = None

    passed = (
        isinstance(parsed, dict)
        and parsed.get("language") == "python"
        and parsed.get("version") == 3
    )

    benchmark_recorder.record_ai_evaluation(
        case_id="instruction_following_json_schema",
        prompt=prompt,
        context=context,
        expected_behavior='Valid JSON object containing {"language": "python", "version": 3}.',
        evaluation_criteria="json.loads succeeds AND language=='python' AND version==3 (deterministic).",
        actual_response=actual,
        passed=passed,
        evaluation_type="deterministic",
        notes="Strict raw JSON without fences: " + str(actual.strip().startswith("{")),
    )

    assert passed, f"Model failed JSON instruction. Actual response: {actual!r}"


@pytest.mark.live_ai
def test_live_exact_list_count_instruction(live_ollama_ready, benchmark_recorder):
    prompt = (
        "List exactly 3 primary colors, one per line, numbered 1., 2., 3. "
        "Do not add an introduction or conclusion."
    )
    context = [{"role": "user", "content": prompt}]
    actual = _ask_ollama(live_ollama_ready["base_url"], live_ollama_ready["model"], context)

    numbered_lines = [line.strip() for line in actual.splitlines() if re.match(r"^[123]\.\s+\S+", line.strip())]
    passed = len(numbered_lines) == 3

    benchmark_recorder.record_ai_evaluation(
        case_id="instruction_following_numbered_list_3",
        prompt=prompt,
        context=context,
        expected_behavior="Output 3 numbered lines (1., 2., 3.) listing primary colors.",
        evaluation_criteria="Exactly 3 lines matching ^[123]\\.\\s+\\S+ (deterministic structural check; semantic accuracy is not claimed by line-count alone).",
        actual_response=actual,
        passed=passed,
        evaluation_type="deterministic",
        notes="Structural format verified; semantic color-theory correctness is reported separately as manual/subjective review.",
    )

    assert passed, f"Expected 3 numbered items, got {len(numbered_lines)} in: {actual!r}"

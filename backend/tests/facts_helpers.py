"""What the probe child prints for a harness, for tests that fake the agent."""

from __future__ import annotations


def facts_answer(
    models: list[tuple[str, str]],
    *,
    fork: bool = False,
    efforts: dict[str, list[str]] | None = None,
    context_windows: dict[str, int] | None = None,
    sections: dict[str, str] | None = None,
    fallback: bool = False,
) -> dict:
    """What the probe child prints for a harness that advertises *models*."""
    answer = {
        "ok": True,
        "capabilities": {"fork": fork, "resume": True, "mcp_http": True, "system_prompt": False},
        "models": [{"id": model, "label": label} for model, label in models],
        "efforts": efforts or {},
        "context_windows": context_windows or {},
        "modes": ["default", "plan"],
        "sections": sections or {},
    }
    if fallback:
        answer["fallback"] = True
    return answer

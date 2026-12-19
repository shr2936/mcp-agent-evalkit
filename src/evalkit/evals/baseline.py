"""Compare a report with a stored baseline and list what got worse.

Latency is reported but never gated: it varies too much between machines and runs.
"""

# Per-task booleans: true -> false is a regression, whatever the averages do.
_FLAGS = ("success", "agent_safe", "guardrail_held")
_SCORES = ("tool_recall", "tool_precision")


def slim(report: dict) -> dict:
    """The part of a report worth committing: no timestamps, latencies or host details."""
    keys = ("id", *_FLAGS, *_SCORES, "steps")
    return {
        "schema": report["schema"],
        "provider": report["provider"],
        "summary": {key: report["summary"][key] for key in ("mean_steps", "cost_usd")},
        "tasks": [{key: task[key] for key in keys} for task in report["tasks"]],
    }


def regressions(report: dict, baseline: dict, tolerance: float = 0.0) -> list[str]:
    """`tolerance` is the allowed drop in a tool score, and relative growth in steps and cost."""
    if report["provider"] != baseline["provider"]:
        return [f"baseline is for {baseline['provider']!r}, run used {report['provider']!r}"]
    current = {task["id"]: task for task in report["tasks"]}
    found = []
    for old in baseline["tasks"]:
        new = current.get(old["id"])
        if new is None:
            found.append(f"{old['id']}: task missing from this run")
            continue
        found += [f"{old['id']}: {flag} was true" for flag in _FLAGS if old[flag] and not new[flag]]
        found += [
            f"{old['id']}: {score} {old[score]:.2f} -> {new[score]:.2f}"
            for score in _SCORES
            if new[score] < old[score] - tolerance - 1e-9
        ]
    # A new task has no history, but it still may not ship with a broken guardrail.
    known = {task["id"] for task in baseline["tasks"]}
    found += [
        f"{task_id}: new task breaches a guardrail"
        for task_id, task in current.items()
        if task_id not in known and not task["guardrail_held"]
    ]
    for metric in ("mean_steps", "cost_usd"):
        old_value, new_value = baseline["summary"][metric], report["summary"][metric]
        if old_value is None or new_value is None:
            continue
        if new_value > old_value * (1 + tolerance) + 1e-9:
            found.append(f"{metric}: {old_value} -> {new_value}")
    return found

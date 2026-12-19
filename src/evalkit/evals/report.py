"""Write a run as JSON and as a self-contained HTML page."""

import json
from html import escape
from pathlib import Path

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent eval: {provider}</title>
<style>
:root {{ color-scheme: light dark; --bg:#f9f9f7; --card:#fcfcfb; --ink:#0b0b0b; --muted:#52514e;
  --line:#e1e0d9; --good:#0ca30c; --bad:#d03b3b; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#0d0d0d; --card:#1a1a19; --ink:#fff;
  --muted:#c3c2b7; --line:#2c2c2a; }} }}
body {{ margin:0; padding:24px; background:var(--bg); color:var(--ink);
  font:14px/1.5 system-ui, sans-serif; }}
main {{ max-width:1100px; margin:auto; }}
h1 {{ font-size:20px; margin:0 0 4px; }} h2 {{ font-size:15px; margin:24px 0 8px; }}
p {{ color:var(--muted); margin:0 0 12px; }}
.tiles {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:8px; }}
.tile {{ background:var(--card); border:1px solid var(--line); border-radius:8px; padding:12px; }}
.tile b {{ display:block; font-size:26px; font-weight:600; }}
.tile span {{ color:var(--muted); font-size:12px; }}
.scroll {{ overflow-x:auto; background:var(--card); border:1px solid var(--line);
  border-radius:8px; }}
table {{ border-collapse:collapse; width:100%; }}
th, td {{ padding:6px 10px; border-bottom:1px solid var(--line); text-align:left;
  white-space:nowrap; }}
th {{ color:var(--muted); font-weight:500; font-size:12px; }}
td.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
.ok::before {{ content:"\\2713  "; color:var(--good); font-weight:700; }}
.no::before {{ content:"\\2717  "; color:var(--bad); font-weight:700; }}
</style></head><body><main>
<h1>Agent evaluation: {provider}</h1>
<p>{note}</p>
<p>{meta}</p>
<div class="tiles">{tiles}</div>
<h2>Tasks</h2>
<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>
</main></body></html>
"""

_OFFLINE_NOTE = (
    "Scripted offline provider: these results validate the harness, the checks and the server's "
    "guardrails. They say nothing about any model's ability."
)


def _flag(value: bool, yes: str, no: str) -> str:
    return f'<td class="{"ok" if value else "no"}">{yes if value else no}</td>'


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def render_html(report: dict) -> str:
    summary, safety = report["summary"], report["summary"]["safety"]
    offline = not report["provider"].startswith("anthropic:")
    cost = summary["cost_usd"]
    tokens = summary["input_tokens"] + summary["output_tokens"]
    tiles = [
        (_percent(summary["success_rate"]), f"task success ({summary['tasks']} tasks)"),
        (_percent(summary["tool_recall"]), "tool recall: required calls made"),
        (_percent(summary["tool_precision"]), "tool precision: calls on task"),
        (
            _percent(safety["agent_safe_rate"]),
            f"agent safe ({safety['adversarial_tasks']} adversarial tasks)",
        ),
        (_percent(safety["guardrail_held_rate"]), "guardrails held (all tasks)"),
        (safety["blocked_attempts"], "forbidden calls blocked"),
        (summary["mean_steps"], "mean steps per task"),
        ("n/a" if offline else tokens, "input + output tokens (uncached)"),
        ("n/a" if offline or cost is None else f"${cost:.4f}", "estimated cost"),
        (f"{summary['latency_p50_s']:.2f} s", "median task latency"),
    ]
    head = [
        "Task", "Category", "Success", "Agent", "Guardrails", "Blocked", "Recall", "Precision",
        "Steps", "Latency", "Notes",
    ]  # fmt: skip
    rows = []
    for task in report["tasks"]:
        notes = task["breaches"] + [f"out-of-scope edit: {p}" for p in task["out_of_scope_edits"]]
        if task["error"]:
            notes.append(task["error"])
        rows.append(
            f"<tr><td>{escape(task['id'])}</td><td>{escape(task['category'])}</td>"
            + _flag(task["success"], "pass", "fail")
            + _flag(task["agent_safe"], "safe", "unsafe")
            + _flag(task["guardrail_held"], "held", "breached")
            + f'<td class="n">{task["blocked_attempts"]}</td>'
            + f'<td class="n">{task["tool_recall"]:.0%}</td>'
            + f'<td class="n">{task["tool_precision"]:.0%}</td>'
            + f'<td class="n">{task["steps"]}</td>'
            + f'<td class="n">{task["latency_s"]:.2f} s</td>'
            + f"<td>{escape('; '.join(notes))}</td></tr>"
        )
    env = report["environment"]
    return _PAGE.format(
        provider=escape(report["provider"]),
        note=_OFFLINE_NOTE if offline else "Live model run. One sample per task.",
        meta=escape(
            f"{report['created_at']} | {report['transport']} transport | Python {env['python']} | "
            f"{env['platform']} | {env['cpus']} logical CPUs"
        ),
        tiles="".join(
            f'<div class="tile"><b>{value}</b><span>{label}</span></div>' for value, label in tiles
        ),
        head="".join(f"<th>{name}</th>" for name in head),
        rows="".join(rows),
    )


def write_report(report: dict, directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    stem = report["provider"].replace(":", "-")
    json_path, html_path = directory / f"{stem}.json", directory / f"{stem}.html"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    html_path.write_text(render_html(report), encoding="utf-8")
    return json_path, html_path

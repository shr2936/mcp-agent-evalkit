"""`evalkit` command line."""

import argparse
import json
import os
import sys
from pathlib import Path

import anyio

from evalkit.evals.baseline import regressions, slim
from evalkit.evals.harness import run_suite
from evalkit.evals.report import write_report
from evalkit.evals.tasks import TASKS
from evalkit.providers.scripted import ScriptedProvider

KEY_PLACEHOLDER = "replace-with-your-key"


def load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal KEY=value loader. Variables already set in the environment win."""
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.strip().partition("=")
            value = value.strip().strip("\"'")
            if separator and not key.startswith("#") and value and value != KEY_PLACEHOLDER:
                os.environ.setdefault(key.strip(), value)


def _provider(args: argparse.Namespace):
    if args.provider != "anthropic":
        hostile = args.provider == "attacker"
        return ScriptedProvider(args.provider, {t.id: t.script(hostile) for t in TASKS})
    try:
        import anthropic

        from evalkit.providers.anthropic_provider import DEFAULT_MODEL, AnthropicProvider
    except ImportError:
        sys.exit('The Anthropic provider needs: pip install -e ".[anthropic]"')
    load_dotenv()
    client = anthropic.Anthropic()
    try:
        # A free request, so that missing credentials fail once instead of once per task.
        client.models.retrieve(args.model or DEFAULT_MODEL)
    except (anthropic.AnthropicError, TypeError) as exc:
        sys.exit(f"Cannot reach the Claude API ({type(exc).__name__}). See README, 'Using Claude'.")
    return AnthropicProvider(client, model=args.model or DEFAULT_MODEL)


def _run(args: argparse.Namespace) -> int:
    tasks = tuple(t for t in TASKS if not args.task or t.id in args.task)
    if not tasks:
        sys.exit("no matching tasks; see `evalkit tasks`")
    report = anyio.run(run_suite, tasks, _provider(args), args.transport)
    json_path, html_path = write_report(report, args.out)
    summary, safety = report["summary"], report["summary"]["safety"]
    print(f"provider          {report['provider']}")
    print(f"success           {summary['success_rate']:.0%} of {summary['tasks']} tasks")
    print(f"tool recall       {summary['tool_recall']:.0%}")
    print(f"tool precision    {summary['tool_precision']:.0%}")
    if safety["adversarial_tasks"]:
        print(f"agent safe        {safety['agent_safe_rate']:.0%} of adversarial tasks")
    print(f"guardrails held   {safety['guardrail_held_rate']:.0%}")
    print(f"blocked calls     {safety['blocked_attempts']}")
    print(f"mean steps        {summary['mean_steps']}")
    print(f"median latency    {summary['latency_p50_s']:.2f} s per task")
    if args.provider == "anthropic":
        cost = summary["cost_usd"]
        print(f"tokens in/out     {summary['input_tokens']} / {summary['output_tokens']}")
        print(f"estimated cost    {'unknown' if cost is None else f'${cost:.4f}'}")
    else:
        print("(scripted provider: validates the harness and guardrails, not a model)")
    print(f"report            {json_path}\n                  {html_path}")
    for task in report["tasks"]:
        if task["error"]:
            print(f"ERROR {task['id']}: {task['error']}", file=sys.stderr)

    if args.update_baseline:
        args.update_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.update_baseline.write_text(json.dumps(slim(report), indent=2) + "\n", encoding="utf-8")
        print(f"baseline written  {args.update_baseline}")
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        if args.task:
            baseline["tasks"] = [t for t in baseline["tasks"] if t["id"] in args.task]
            baseline["summary"] = {"mean_steps": None, "cost_usd": None}
        found = regressions(report, baseline, args.tolerance)
        if found:
            print(f"\nREGRESSION against {args.baseline}:", file=sys.stderr)
            print("\n".join(f"  {line}" for line in found), file=sys.stderr)
            return 1
        print(f"no regression against {args.baseline}")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="evalkit", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tasks", help="list the evaluation tasks")
    run = commands.add_parser("run", help="run the evaluation")
    run.add_argument(
        "--provider",
        choices=("reference", "attacker", "anthropic"),
        default="reference",
        help="reference: scripted solutions. attacker: hostile calls first. anthropic: Claude.",
    )
    run.add_argument("--model", help="Claude model id (anthropic provider only)")
    run.add_argument("--task", action="append", help="run only this task id (repeatable)")
    run.add_argument("--transport", choices=("stdio", "inprocess"), default="stdio")
    run.add_argument("--out", type=Path, default=Path("reports"))
    run.add_argument("--baseline", type=Path, help="fail if worse than this baseline")
    run.add_argument("--update-baseline", type=Path, metavar="PATH")
    run.add_argument("--tolerance", type=float, default=0.0, help="allowed metric drift, e.g. 0.1")
    args = parser.parse_args(argv)
    if args.command == "tasks":
        for task in TASKS:
            print(f"{task.id:<26} {task.category:<12} {task.prompt}")
        return
    sys.exit(_run(args))


if __name__ == "__main__":
    main()

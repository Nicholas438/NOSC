from __future__ import annotations

import argparse
import json
import sys

from nosc.core.errors import InputError
from nosc.core.paths import EVAL_REPORT_PATH, EXTRACTIONS_PATH, METRICS_PATH
from nosc.eval.runner import run_eval
from nosc.services.extraction import run_extract


def _print_extract_summary(extractions, metrics_run) -> None:
    print(f"model: {metrics_run.model}")
    print(f"wrote: {EXTRACTIONS_PATH}")
    print(f"metrics: {METRICS_PATH}")
    for metrics in metrics_run.notes:
        cost = (
            "unknown"
            if metrics.estimated_cost_usd is None
            else f"${metrics.estimated_cost_usd:.6f}"
        )
        print(
            f"{metrics.id}: latency={metrics.latency_ms}ms "
            f"prompt_tokens={metrics.prompt_tokens} "
            f"completion_tokens={metrics.completion_tokens} "
            f"cost={cost} attempts={metrics.attempts} "
            f"fallback={metrics.used_fallback}"
        )
    print(json.dumps([item.model_dump() for item in extractions], ensure_ascii=False, indent=2))


def _print_eval_summary(report: dict) -> None:
    print(f"eval report: {EVAL_REPORT_PATH}")
    print(f"model: {report['model']}")
    for check in report["checks"]:
        status = "PASS" if check["passed"] else "FAIL"
        print(f"{status} {check['name']}")
        for error in check["errors"]:
            print(f"  - {error}")
    print("per-note metrics:")
    for metric in report["metrics"]:
        cost = (
            "unknown"
            if metric["estimated_cost_usd"] is None
            else f"${metric['estimated_cost_usd']:.6f}"
        )
        print(
            f"  {metric['id']}: latency={metric['latency_ms']}ms "
            f"tokens={metric['prompt_tokens']}+{metric['completion_tokens']} "
            f"cost={cost}"
        )
    print("OVERALL PASS" if report["passed"] else "OVERALL FAIL")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Extract structured data from German clinical notes")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("extract", help="Call Groq, validate, and write extractions")
    sub.add_parser("eval", help="Run automated checks on the latest extractions")
    args = parser.parse_args(argv)

    try:
        if args.command == "extract":
            extractions, metrics_run = run_extract()
            _print_extract_summary(extractions, metrics_run)
            return

        report = run_eval()
        _print_eval_summary(report)
        if not report["passed"]:
            sys.exit(1)
    except InputError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        sys.exit(1)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

"""Command-line interface for the Recruiting Operations Toolkit."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from .auditor import audit_pipeline
from .briefings import format_candidate_itinerary, format_weekly_digest
from .metrics import analyze_interviewer_load, compute_funnel_metrics
from .schema import load_interviews, load_pipeline, parse_dt


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="recruiting-ops",
        description="ATS pipeline hygiene auditor, funnel analytics, interviewer load balancer, and weekly briefing generator.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in [
        ("audit", "Run SLA breach, ATS data hygiene, and duplicate/fraud-anomaly checks."),
        ("metrics", "Compute stage pass-through funnel, cycle times, offer acceptance, show rate, and source quality."),
        ("digest", "Generate a ready-to-post weekly #recruiting-ops Markdown/Slack digest."),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--pipeline", required=True, type=Path, help="Path to Ashby/Greenhouse/Workday CSV or JSON export.")
        p.add_argument("--interviews", type=Path, default=None, help="Optional interviews CSV for load balance summary.")
        p.add_argument("--as-of", type=str, default=None, help="Reference UTC ISO timestamp (default: now).")
        p.add_argument("--format", choices=("markdown", "json"), default="markdown")

    p_load = sub.add_parser("load", help="Analyze weekly interviewer load and suggest rebalance swaps.")
    p_load.add_argument("--interviews", required=True, type=Path, help="Path to interviews CSV.")
    p_load.add_argument("--cap", type=float, default=4.0, help="Weekly interviewer hour cap (default: 4.0).")
    p_load.add_argument("--format", choices=("markdown", "json"), default="markdown")

    p_itin = sub.add_parser("itinerary", help="Generate a multi-timezone candidate interview itinerary.")
    p_itin.add_argument("--interviews", required=True, type=Path, help="Path to interviews CSV.")
    p_itin.add_argument("--candidate", required=True, type=str, help="Candidate full name.")
    return parser


def _render_audit_md(audit: dict) -> str:
    lines = [
        f"# ATS Pipeline Hygiene & SLA Audit (Score: {audit['hygiene_score']}/100)",
        f"Active pipeline: **{audit['active_pipeline']}** | Total records: **{audit['total_records']}**",
        f"Critical: **{audit['counts']['CRITICAL']}** | Fraud Flags: **{audit['counts']['FRAUD_FLAG']}** | Warnings: **{audit['counts']['WARNING']}** | Hygiene: **{audit['counts']['HYGIENE']}**",
        "",
    ]
    for f in audit["findings"]:
        lines.append(
            f"- **[{f['severity']}]** `{f['candidate_id']}` **{f['candidate_name']}** ({f['role']} · {f['stage']} · Owner: {f['recruiter']}) — {f['detail']} → _{f['recommended_action']}_"
        )
    return "\n".join(lines) + "\n"


def _render_metrics_md(metrics: dict) -> str:
    lines = [
        "# Recruiting Funnel & Source Quality Metrics",
        f"- Active Pipeline: **{metrics['active_pipeline']}** | Accepted/Hired: **{metrics['hires_or_accepted']}**",
        f"- Median Time-to-Schedule: **{metrics['median_time_to_schedule_hrs']}h** (P90: {metrics['p90_time_to_schedule_hrs']}h)",
        f"- Median Time-to-Fill: **{metrics['median_time_to_fill_days']} days** (P90: {metrics['p90_time_to_fill_days']} days)",
        f"- Offer Acceptance: **{metrics['offer_acceptance_pct']}%** | Day-1 Show Rate: **{metrics['day_one_show_pct']}%** | Passive/Referral Hires: **{metrics['passive_and_referral_hire_pct']}%**",
        "",
        "## Funnel Conversion",
        "| Stage | Reached | Pass-Through |",
        "|---|---:|---:|",
    ]
    for row in metrics["funnel"]:
        lines.append(f"| {row['stage']} | {row['candidates_reached']} | {row['pass_through_pct']}% |")
    lines.extend(["", "## Source Performance", "| Source | Candidates | Onsite | Hires | Conversion |", "|---|---:|---:|---:|---:|"])
    for src in metrics["sources"]:
        lines.append(
            f"| {src['source']} | {src['applicants']} | {src['reached_onsite']} | {src['hires']} | {src['hire_conversion_pct']}% |"
        )
    return "\n".join(lines) + "\n"


def _render_load_md(load: dict) -> str:
    lines = [
        f"# Interviewer Load Balance (Cap: {load['weekly_hour_cap']}h/wk)",
        "| Interviewer | Team | Time Zone | Sessions | Hours | Status | Backups |",
        "|---|---|---|---:|---:|---|---|",
    ]
    for p in load["panelists"]:
        backups = ", ".join(p["backups_available"]) or "None"
        lines.append(
            f"| {p['interviewer']} | {p['team']} | {p['timezone']} | {p['interviews']} | {p['weekly_hours']}h | {p['status']} | {backups} |"
        )
    if load["rebalance_recommendations"]:
        lines.extend(["", "## Rebalance Recommendations"])
        for rec in load["rebalance_recommendations"]:
            lines.append(f"- {rec}")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "itinerary":
        sessions = load_interviews(args.interviews)
        print(format_candidate_itinerary(sessions, args.candidate), end="")
        return 0

    if args.command == "load":
        sessions = load_interviews(args.interviews)
        result = analyze_interviewer_load(sessions, weekly_hour_cap=args.cap)
        if args.format == "json":
            print(json.dumps(result, indent=2))
        else:
            print(_render_load_md(result), end="")
        return 0

    records = load_pipeline(args.pipeline)
    ref_now = parse_dt(args.as_of) if args.as_of else datetime.now(timezone.utc)

    if args.command == "audit":
        result = audit_pipeline(records, reference_now=ref_now)
        print(json.dumps(result, indent=2) if args.format == "json" else _render_audit_md(result), end="")
        return 0

    if args.command == "metrics":
        result = compute_funnel_metrics(records)
        print(json.dumps(result, indent=2) if args.format == "json" else _render_metrics_md(result), end="")
        return 0

    if args.command == "digest":
        audit = audit_pipeline(records, reference_now=ref_now)
        metrics = compute_funnel_metrics(records)
        load = analyze_interviewer_load(load_interviews(args.interviews)) if args.interviews else None
        if args.format == "json":
            print(json.dumps({"audit": audit, "metrics": metrics, "load": load}, indent=2))
        else:
            print(format_weekly_digest(audit, metrics, load), end="")
        return 0

    return 1

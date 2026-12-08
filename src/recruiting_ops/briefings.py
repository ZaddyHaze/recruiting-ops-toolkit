"""Weekly #recruiting-ops Slack/Markdown digest and multi-timezone candidate itinerary briefings."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .schema import InterviewSession

TZ_SHORT = {
    "America/Los_Angeles": "PT",
    "America/Denver": "MT",
    "America/New_York": "ET",
    "Asia/Taipei": "CST (Taipei)",
    "Asia/Singapore": "SGT",
    "UTC": "UTC",
}


def format_weekly_digest(
    audit: dict[str, Any],
    metrics: dict[str, Any],
    load: dict[str, Any] | None = None,
) -> str:
    """Render a concise weekly #recruiting-ops Markdown/Slack digest."""
    lines: list[str] = [
        "# Weekly Recruiting Operations & Pipeline Health Digest",
        f"_Snapshot: {audit['reference_now_utc'][:16].replace('T', ' ')} UTC_",
        "",
        "## 1. Executive KPI Snapshot",
        f"- **ATS Hygiene & SLA Score:** {audit['hygiene_score']} / 100",
        f"- **Active Pipeline:** {metrics['active_pipeline']} candidates (of {metrics['total_candidates']} total tracked)",
        f"- **Median Time-to-Schedule:** {metrics['median_time_to_schedule_hrs']}h (P90: {metrics['p90_time_to_schedule_hrs']}h)",
        f"- **Median Time-to-Fill:** {metrics['median_time_to_fill_days']} days (P90: {metrics['p90_time_to_fill_days']} days)",
        f"- **Offer Acceptance Rate:** {metrics['offer_acceptance_pct']}% | **Day-1 Show Rate:** {metrics['day_one_show_pct']}%",
        f"- **Passive & Referral Hire Share:** {metrics['passive_and_referral_hire_pct']}%",
        "",
        "## 2. Priority SLA & Fraud Action Queue",
        (
            f"- **Critical SLA Breaches:** {audit['counts']['CRITICAL']} | "
            f"**Fraud/Anomaly Flags:** {audit['counts']['FRAUD_FLAG']} | "
            f"**Warnings:** {audit['counts']['WARNING']} | "
            f"**Data Hygiene Gaps:** {audit['counts']['HYGIENE']}"
        ),
    ]

    top_issues = audit["findings"][:6]
    if top_issues:
        lines.append("")
        for item in top_issues:
            lines.append(
                f"- **[{item['severity']}] {item['candidate_name']} ({item['role']} — {item['stage']}):** "
                f"{item['detail']} _Action: {item['recommended_action']}_"
            )

    lines.extend(["", "## 3. Stage Pass-Through Funnel"])
    for row in metrics["funnel"]:
        lines.append(f"- **{row['stage']}:** {row['candidates_reached']} reached ({row['pass_through_pct']}% pass-through)")

    lines.extend(["", "## 4. Source Quality (Top Channels)"])
    for src in metrics["sources"][:5]:
        lines.append(
            f"- **{src['source']}:** {src['applicants']} candidates → {src['reached_onsite']} onsite → "
            f"{src['hires']} hires ({src['hire_conversion_pct']}% conversion)"
        )

    if load:
        lines.extend(
            [
                "",
                "## 5. Interviewer Load Balance",
                f"- **Total Scheduled Sessions:** {load['total_sessions']} | **Overloaded Panelists (>{load['weekly_hour_cap']}h/wk):** {load['overloaded_count']}",
            ]
        )
        for rec in load["rebalance_recommendations"]:
            lines.append(f"- {rec}")

    return "\n".join(lines) + "\n"


def format_candidate_itinerary(
    sessions: list[InterviewSession],
    candidate_name: str,
) -> str:
    """Generate a white-glove multi-timezone candidate itinerary and internal panel brief."""
    matched = [s for s in sessions if s.candidate_name.lower() == candidate_name.lower()]
    if not matched:
        return f"No scheduled interview sessions found for '{candidate_name}'.\n"

    matched.sort(key=lambda s: s.start_utc)
    first = matched[0]
    cand_tz = ZoneInfo(first.candidate_tz)
    cand_label = TZ_SHORT.get(first.candidate_tz, first.candidate_tz)

    lines = [
        f"# Interview Itinerary — {first.candidate_name}",
        f"**Role:** {first.role}  ",
        f"**Candidate Time Zone:** {first.candidate_tz} ({cand_label})",
        "",
        "## Candidate Schedule (Local Time)",
        "| Time (" + cand_label + ") | Duration | Session | Interviewer | Interviewer Local Time | Backup |",
        "|---|---:|---|---|---|---|",
    ]

    for s in matched:
        local_start = s.start_utc.astimezone(cand_tz)
        local_end = (s.start_utc + timedelta(minutes=s.duration_mins)).astimezone(cand_tz)
        int_tz = ZoneInfo(s.interviewer_tz)
        int_start = s.start_utc.astimezone(int_tz)
        int_label = TZ_SHORT.get(s.interviewer_tz, s.interviewer_tz)
        time_range = f"{local_start.strftime('%a %b %d, %I:%M %p')} – {local_end.strftime('%I:%M %p')}"
        int_time = f"{int_start.strftime('%a %b %d, %I:%M %p')} {int_label}"
        backup = s.backup_interviewer or "TBD — assign before loop"
        lines.append(
            f"| {time_range} | {s.duration_mins}m | {s.interview_type} | {s.interviewer} ({s.interviewer_team}) | {int_time} | {backup} |"
        )

    lines.extend(
        [
            "",
            "## Coordinator Pre-Loop Checklist",
            "- [ ] Calendar invites confirmed with video links and prep brief 24h in advance",
            "- [ ] Interviewer scorecards & focus areas attached in ATS",
            "- [ ] Backup panelist notified for every slot; shadow pairing confirmed where eligible",
            "- [ ] Debrief scheduled within 24h of final session (SLA: scorecards submitted within 24h)",
        ]
    )
    return "\n".join(lines) + "\n"

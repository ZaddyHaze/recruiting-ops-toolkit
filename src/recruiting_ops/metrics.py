"""Funnel conversion analytics, source quality, and interviewer load balancing."""

from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any

from .schema import CandidateRecord, InterviewSession, STAGE_ORDER

PASSIVE_KEYWORDS = ("outbound", "linkedin recruiter", "x-ray", "sourced", "passive", "referral")


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = (len(ordered) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(ordered) - 1)
    frac = idx - lo
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * frac, 1)


def _stage_index(stage: str) -> int:
    try:
        return STAGE_ORDER.index(stage)
    except ValueError:
        return 0


def compute_funnel_metrics(records: list[CandidateRecord]) -> dict[str, Any]:
    """Compute stage conversion funnel, cycle times, offer acceptance, show rate, and source quality."""
    stage_reached: dict[str, int] = {stage: 0 for stage in STAGE_ORDER}
    for rec in records:
        max_idx = _stage_index(rec.stage)
        for idx in range(max_idx + 1):
            stage_reached[STAGE_ORDER[idx]] += 1

    funnel: list[dict[str, Any]] = []
    for i, stage in enumerate(STAGE_ORDER):
        count = stage_reached[stage]
        prev = stage_reached[STAGE_ORDER[i - 1]] if i > 0 else count
        conversion = round((count / prev) * 100.0, 1) if prev > 0 else 0.0
        funnel.append(
            {
                "stage": stage,
                "candidates_reached": count,
                "pass_through_pct": 100.0 if i == 0 else conversion,
            }
        )

    # Time-to-schedule (hours)
    tts_vals = [r.time_to_schedule_hrs for r in records if r.time_to_schedule_hrs is not None]
    median_tts = round(median(tts_vals), 1) if tts_vals else None
    p90_tts = _percentile(tts_vals, 0.90)

    # Time-to-fill (days from applied_at to offer_extended_at for accepted/started offers)
    ttf_days: list[float] = []
    for rec in records:
        if rec.applied_at and rec.offer_extended_at and rec.offer_accepted is True:
            days = (rec.offer_extended_at - rec.applied_at).total_seconds() / 86400.0
            if days >= 0:
                ttf_days.append(days)
    median_ttf = round(median(ttf_days), 1) if ttf_days else None
    p90_ttf = _percentile(ttf_days, 0.90)

    # Offer acceptance rate
    decided_offers = [r for r in records if r.offer_accepted is not None]
    accepted_offers = [r for r in decided_offers if r.offer_accepted is True]
    offer_acceptance_pct = (
        round((len(accepted_offers) / len(decided_offers)) * 100.0, 1) if decided_offers else None
    )

    # Day-1 show rate
    tracked_starts = [r for r in records if r.started_day_one is not None]
    showed_starts = [r for r in tracked_starts if r.started_day_one is True]
    day_one_show_pct = (
        round((len(showed_starts) / len(tracked_starts)) * 100.0, 1) if tracked_starts else None
    )

    # Source quality breakdown & passive/non-applicant hire share
    source_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"applicants": 0, "onsite": 0, "hires": 0})
    total_hires = 0
    passive_hires = 0
    for rec in records:
        src = rec.source or "Unknown"
        source_stats[src]["applicants"] += 1
        if _stage_index(rec.stage) >= _stage_index("Onsite Loop"):
            source_stats[src]["onsite"] += 1
        if rec.offer_accepted is True or rec.stage in {"Accepted", "Started"}:
            source_stats[src]["hires"] += 1
            total_hires += 1
            if any(k in src.lower() for k in PASSIVE_KEYWORDS):
                passive_hires += 1

    passive_hire_pct = round((passive_hires / total_hires) * 100.0, 1) if total_hires else None

    sources_table = [
        {
            "source": src,
            "applicants": vals["applicants"],
            "reached_onsite": vals["onsite"],
            "hires": vals["hires"],
            "hire_conversion_pct": round((vals["hires"] / vals["applicants"]) * 100.0, 1) if vals["applicants"] else 0.0,
        }
        for src, vals in sorted(source_stats.items(), key=lambda kv: (-kv[1]["hires"], -kv[1]["applicants"]))
    ]

    # Department active counts
    dept_active: dict[str, int] = defaultdict(int)
    for rec in records:
        if rec.status.lower() == "active":
            dept_active[rec.department] += 1

    return {
        "total_candidates": len(records),
        "active_pipeline": sum(dept_active.values()),
        "hires_or_accepted": total_hires,
        "median_time_to_schedule_hrs": median_tts,
        "p90_time_to_schedule_hrs": p90_tts,
        "median_time_to_fill_days": median_ttf,
        "p90_time_to_fill_days": p90_ttf,
        "offer_acceptance_pct": offer_acceptance_pct,
        "day_one_show_pct": day_one_show_pct,
        "passive_and_referral_hire_pct": passive_hire_pct,
        "funnel": funnel,
        "sources": sources_table,
        "active_by_department": dict(sorted(dept_active.items(), key=lambda kv: -kv[1])),
    }


def analyze_interviewer_load(
    sessions: list[InterviewSession],
    weekly_hour_cap: float = 4.0,
) -> dict[str, Any]:
    """Measure weekly interview load per engineer, flag burnout risks, and recommend swaps/shadows."""
    load: dict[str, dict[str, Any]] = {}
    for s in sessions:
        entry = load.setdefault(
            s.interviewer,
            {
                "interviewer": s.interviewer,
                "team": s.interviewer_team,
                "timezone": s.interviewer_tz,
                "interviews": 0,
                "total_mins": 0,
                "shadow_slots": 0,
                "backups_named": set(),
            },
        )
        entry["interviews"] += 1
        entry["total_mins"] += s.duration_mins
        if s.is_shadow_eligible:
            entry["shadow_slots"] += 1
        if s.backup_interviewer:
            entry["backups_named"].add(s.backup_interviewer)

    panelists: list[dict[str, Any]] = []
    for entry in load.values():
        hours = round(entry["total_mins"] / 60.0, 2)
        status = "OVERLOADED" if hours > weekly_hour_cap else ("NEAR_CAP" if hours >= weekly_hour_cap * 0.75 else "HEALTHY")
        panelists.append(
            {
                "interviewer": entry["interviewer"],
                "team": entry["team"],
                "timezone": entry["timezone"],
                "interviews": entry["interviews"],
                "weekly_hours": hours,
                "status": status,
                "shadow_slots": entry["shadow_slots"],
                "backups_available": sorted(entry["backups_named"]),
            }
        )

    panelists.sort(key=lambda p: (-p["weekly_hours"], p["interviewer"]))

    # Pair overloaded interviewers with lowest-load teammates
    recommendations: list[str] = []
    by_team: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in panelists:
        by_team[p["team"]].append(p)

    for p in panelists:
        if p["status"] == "OVERLOADED":
            candidates = sorted(
                [t for t in by_team[p["team"]] if t["interviewer"] != p["interviewer"] and t["weekly_hours"] < weekly_hour_cap],
                key=lambda t: t["weekly_hours"],
            )
            if candidates:
                alt = candidates[0]
                recommendations.append(
                    f"Rebalance {p['interviewer']} ({p['weekly_hours']}h/{p['interviews']} loops) → shift 1–2 {p['team']} sessions to {alt['interviewer']} ({alt['weekly_hours']}h)."
                )
            elif p["backups_available"]:
                recommendations.append(
                    f"Rebalance {p['interviewer']} ({p['weekly_hours']}h) → activate backup panelist ({', '.join(p['backups_available'])})."
                )
            else:
                recommendations.append(
                    f"Expand {p['team']} interviewer pool: {p['interviewer']} is at {p['weekly_hours']}h with no low-load backup."
                )

    return {
        "total_sessions": len(sessions),
        "weekly_hour_cap": weekly_hour_cap,
        "overloaded_count": sum(1 for p in panelists if p["status"] == "OVERLOADED"),
        "panelists": panelists,
        "rebalance_recommendations": recommendations,
    }

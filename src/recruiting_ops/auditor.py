"""ATS pipeline hygiene auditor, SLA breach detector, and fraud-anomaly scanner."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from .schema import CandidateRecord

DEFAULT_SLA_HOURS = {
    "unscheduled_screen": 24.0,
    "overdue_scorecard": 24.0,
    "critical_scorecard": 48.0,
    "stale_debrief": 48.0,
    "stale_offer": 72.0,
    "preboarding_gap": 48.0,
}

US_LOCATION_TOKENS = (
    ", co", ", ca", ", ny", ", tx", ", wa", ", ma", ", il", ", ut", ", az",
    "united states", "usa", "denver", "mountain view", "san francisco", "new york", "seattle",
)


@dataclass(frozen=True)
class AuditFinding:
    severity: str  # CRITICAL, WARNING, HYGIENE, FRAUD_FLAG
    category: str
    candidate_id: str
    candidate_name: str
    role: str
    stage: str
    recruiter: str
    hours_elapsed: float | None
    detail: str
    recommended_action: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _hours_between(start: datetime | None, now: datetime) -> float | None:
    if start is None:
        return None
    delta = (now - start).total_seconds() / 3600.0
    return round(max(0.0, delta), 1)


def _looks_us_location(location: str) -> bool:
    low = (location or "").lower()
    return any(tok in low for tok in US_LOCATION_TOKENS)


def audit_pipeline(
    records: list[CandidateRecord],
    reference_now: datetime | None = None,
    sla_hours: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Run SLA, data hygiene, and duplicate/fraud-anomaly checks across a pipeline."""
    now = reference_now or datetime.now(timezone.utc)
    sla = {**DEFAULT_SLA_HOURS, **(sla_hours or {})}
    findings: list[AuditFinding] = []

    active = [r for r in records if r.status.lower() == "active"]

    # 1. Duplicate & fraud anomaly detection (across all records)
    by_resume_hash: dict[str, list[CandidateRecord]] = defaultdict(list)
    by_phone: dict[str, list[CandidateRecord]] = defaultdict(list)
    for rec in records:
        if rec.resume_hash:
            by_resume_hash[rec.resume_hash].append(rec)
        digits = "".join(ch for ch in rec.phone if ch.isdigit())
        if len(digits) >= 10:
            by_phone[digits[-10:]].append(rec)

    for rhash, group in by_resume_hash.items():
        unique_emails = {g.email for g in group if g.email}
        if len(group) > 1 and len(unique_emails) > 1:
            for g in group:
                findings.append(
                    AuditFinding(
                        severity="FRAUD_FLAG",
                        category="Duplicate Resume Hash Across Identities",
                        candidate_id=g.candidate_id,
                        candidate_name=g.candidate_name,
                        role=g.role,
                        stage=g.stage,
                        recruiter=g.recruiter or "Unassigned",
                        hours_elapsed=_hours_between(g.applied_at, now),
                        detail=f"Resume hash {rhash[:10]} matches {len(group)} applications using distinct emails ({', '.join(sorted(unique_emails))}).",
                        recommended_action="Hold scheduling; verify candidate identity before spending interviewer panel time.",
                    )
                )

    for digits, group in by_phone.items():
        unique_names = {g.candidate_name.lower() for g in group}
        if len(unique_names) > 1:
            for g in group:
                findings.append(
                    AuditFinding(
                        severity="FRAUD_FLAG",
                        category="Shared Phone Across Distinct Names",
                        candidate_id=g.candidate_id,
                        candidate_name=g.candidate_name,
                        role=g.role,
                        stage=g.stage,
                        recruiter=g.recruiter or "Unassigned",
                        hours_elapsed=_hours_between(g.applied_at, now),
                        detail=f"Phone ending {digits[-4:]} appears on {len(unique_names)} different candidate names.",
                        recommended_action="Trigger identity verification checkpoint prior to live technical screen.",
                    )
                )

    # 2. Per-candidate SLA, hygiene, and geo-mismatch checks
    for rec in active:
        stage_hrs = _hours_between(rec.stage_entered_at, now)
        interview_hrs = _hours_between(rec.last_interview_at, now)

        # Geo mismatch fraud signal
        if rec.ip_country and _looks_us_location(rec.candidate_location) and rec.ip_country != "US":
            findings.append(
                AuditFinding(
                    severity="FRAUD_FLAG",
                    category="Location / Submission Country Mismatch",
                    candidate_id=rec.candidate_id,
                    candidate_name=rec.candidate_name,
                    role=rec.role,
                    stage=rec.stage,
                    recruiter=rec.recruiter or "Unassigned",
                    hours_elapsed=_hours_between(rec.applied_at, now),
                    detail=f"Stated location '{rec.candidate_location}' conflicts with submission IP country '{rec.ip_country}'.",
                    recommended_action="Route to manual triage lane; verify work authorization and location on live video screen.",
                )
            )

        # Missing required ATS ownership / attribution
        if not rec.recruiter:
            findings.append(
                AuditFinding(
                    severity="HYGIENE",
                    category="Missing Recruiter Owner",
                    candidate_id=rec.candidate_id,
                    candidate_name=rec.candidate_name,
                    role=rec.role,
                    stage=rec.stage,
                    recruiter="Unassigned",
                    hours_elapsed=stage_hrs,
                    detail="Active candidate has no assigned recruiter/coordinator owner in ATS.",
                    recommended_action="Assign recruiter owner immediately so candidate does not stall without SLA coverage.",
                )
            )

        if not rec.source:
            findings.append(
                AuditFinding(
                    severity="HYGIENE",
                    category="Missing Source Attribution",
                    candidate_id=rec.candidate_id,
                    candidate_name=rec.candidate_name,
                    role=rec.role,
                    stage=rec.stage,
                    recruiter=rec.recruiter or "Unassigned",
                    hours_elapsed=stage_hrs,
                    detail="Source channel is blank, degrading funnel conversion and ROI reporting.",
                    recommended_action="Backfill source tag (Referral, Outbound, Inbound Board, Agency) in ATS.",
                )
            )

        # Unscheduled active interview stage SLA (>24h)
        if rec.stage in {"Recruiter Screen", "Technical Screen", "Onsite Loop"} and not rec.scheduled_interview and rec.last_interview_at is None:
            if stage_hrs is not None and stage_hrs > sla["unscheduled_screen"]:
                sev = "CRITICAL" if stage_hrs >= 48 else "WARNING"
                findings.append(
                    AuditFinding(
                        severity=sev,
                        category="Unscheduled Interview SLA Breach",
                        candidate_id=rec.candidate_id,
                        candidate_name=rec.candidate_name,
                        role=rec.role,
                        stage=rec.stage,
                        recruiter=rec.recruiter or "Unassigned",
                        hours_elapsed=stage_hrs,
                        detail=f"In '{rec.stage}' for {stage_hrs:.1f}h with no interview scheduled (SLA: {sla['unscheduled_screen']:.0f}h).",
                        recommended_action="Send self-scheduling link or propose 3 concrete panel windows today.",
                    )
                )

        # Overdue interviewer scorecard after completed interview
        if rec.last_interview_at is not None and not rec.scorecard_submitted:
            if interview_hrs is not None and interview_hrs > sla["overdue_scorecard"]:
                sev = "CRITICAL" if interview_hrs >= sla["critical_scorecard"] else "WARNING"
                findings.append(
                    AuditFinding(
                        severity=sev,
                        category="Overdue Interviewer Scorecard",
                        candidate_id=rec.candidate_id,
                        candidate_name=rec.candidate_name,
                        role=rec.role,
                        stage=rec.stage,
                        recruiter=rec.recruiter or "Unassigned",
                        hours_elapsed=interview_hrs,
                        detail=f"Interview completed {interview_hrs:.1f}h ago without submitted scorecard (SLA: {sla['overdue_scorecard']:.0f}h).",
                        recommended_action="Nudge interviewer on Slack with direct scorecard link before memory decays.",
                    )
                )

        # Stalled Debrief
        if rec.stage == "Debrief" and stage_hrs is not None and stage_hrs > sla["stale_debrief"]:
            findings.append(
                AuditFinding(
                    severity="CRITICAL",
                    category="Stalled Debrief Decision",
                    candidate_id=rec.candidate_id,
                    candidate_name=rec.candidate_name,
                    role=rec.role,
                    stage=rec.stage,
                    recruiter=rec.recruiter or "Unassigned",
                    hours_elapsed=stage_hrs,
                    detail=f"Candidate waiting in Debrief for {stage_hrs:.1f}h (SLA: {sla['stale_debrief']:.0f}h).",
                    recommended_action="Lock 20-min decision sync with hiring manager and send warm status update to candidate.",
                )
            )

        # Stalled Offer
        if rec.stage == "Offer" and stage_hrs is not None and stage_hrs > sla["stale_offer"]:
            findings.append(
                AuditFinding(
                    severity="CRITICAL",
                    category="Offer Approval / Closing Delay",
                    candidate_id=rec.candidate_id,
                    candidate_name=rec.candidate_name,
                    role=rec.role,
                    stage=rec.stage,
                    recruiter=rec.recruiter or "Unassigned",
                    hours_elapsed=stage_hrs,
                    detail=f"Offer stage open {stage_hrs:.1f}h (SLA: {sla['stale_offer']:.0f}h) — high competing-offer risk.",
                    recommended_action="Escalate comp/exec approval and schedule recruiter closing call within 24h.",
                )
            )

        # Pre-boarding gap after offer acceptance (protects Day-1 show rate!)
        if rec.stage == "Accepted" and not rec.preboarding_complete:
            if stage_hrs is not None and stage_hrs > sla["preboarding_gap"]:
                findings.append(
                    AuditFinding(
                        severity="WARNING",
                        category="Incomplete Pre-Boarding / Day-1 Risk",
                        candidate_id=rec.candidate_id,
                        candidate_name=rec.candidate_name,
                        role=rec.role,
                        stage=rec.stage,
                        recruiter=rec.recruiter or "Unassigned",
                        hours_elapsed=stage_hrs,
                        detail=f"Offer accepted {stage_hrs:.1f}h ago with incomplete background/onboarding checklist.",
                        recommended_action="Trigger pre-boarding verification and send Day-1 itinerary to protect show rate.",
                    )
                )

    severity_rank = {"CRITICAL": 0, "FRAUD_FLAG": 1, "WARNING": 2, "HYGIENE": 3}
    findings.sort(key=lambda f: (severity_rank.get(f.severity, 9), -(f.hours_elapsed or 0.0)))

    counts = {
        "CRITICAL": sum(1 for f in findings if f.severity == "CRITICAL"),
        "FRAUD_FLAG": sum(1 for f in findings if f.severity == "FRAUD_FLAG"),
        "WARNING": sum(1 for f in findings if f.severity == "WARNING"),
        "HYGIENE": sum(1 for f in findings if f.severity == "HYGIENE"),
    }

    # Weighted 0–100 ATS Hygiene & SLA Health Score
    denom = max(1, len(active))
    penalty = (
        counts["CRITICAL"] * 7.5
        + counts["WARNING"] * 3.5
        + counts["HYGIENE"] * 2.5
        + counts["FRAUD_FLAG"] * 2.0
    ) / (denom / 12.0)
    hygiene_score = round(max(0.0, min(100.0, 100.0 - penalty)), 1)

    return {
        "reference_now_utc": now.isoformat(),
        "total_records": len(records),
        "active_pipeline": len(active),
        "hygiene_score": hygiene_score,
        "counts": counts,
        "findings": [f.to_dict() for f in findings],
    }

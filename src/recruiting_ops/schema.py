"""Unified ATS schema normalization across Ashby, Greenhouse, and Workday exports."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STAGE_ORDER = [
    "Application",
    "Recruiter Screen",
    "Technical Screen",
    "Onsite Loop",
    "Debrief",
    "Offer",
    "Accepted",
    "Started",
]

STAGE_ALIASES = {
    "application": "Application",
    "applied": "Application",
    "new": "Application",
    "application review": "Application",
    "recruiter screen": "Recruiter Screen",
    "phone screen": "Recruiter Screen",
    "hm screen": "Recruiter Screen",
    "technical screen": "Technical Screen",
    "tech screen": "Technical Screen",
    "panel": "Technical Screen",
    "onsite": "Onsite Loop",
    "onsite loop": "Onsite Loop",
    "final round": "Onsite Loop",
    "debrief": "Debrief",
    "offer": "Offer",
    "offer approval": "Offer",
    "offer extended": "Offer",
    "accepted": "Accepted",
    "offer accepted": "Accepted",
    "pre-boarding": "Accepted",
    "started": "Started",
    "hired": "Started",
    "day 1 started": "Started",
}

COLUMN_ALIASES: dict[str, list[str]] = {
    "candidate_id": ["candidate_id", "id", "application_id", "applicant_id"],
    "candidate_name": ["candidate_name", "name", "candidate", "full_name"],
    "email": ["email", "candidate_email", "email_address"],
    "phone": ["phone", "phone_number"],
    "role": ["role", "job_title", "requisition", "opening", "position"],
    "department": ["department", "team", "org"],
    "stage": ["stage", "current_stage", "interview_stage", "status_stage"],
    "status": ["status", "disposition", "application_status"],
    "source": ["source", "source_channel", "origin", "candidate_source"],
    "recruiter": ["recruiter", "owner", "recruiter_owner", "coordinator"],
    "applied_at": ["applied_at", "created_at", "application_date"],
    "stage_entered_at": ["stage_entered_at", "last_stage_change", "stage_updated_at"],
    "last_interview_at": ["last_interview_at", "interview_completed_at"],
    "scorecard_submitted": ["scorecard_submitted", "feedback_submitted", "has_scorecard"],
    "scheduled_interview": ["scheduled_interview", "has_upcoming_interview", "interview_scheduled"],
    "offer_extended_at": ["offer_extended_at", "offer_date"],
    "offer_accepted": ["offer_accepted", "accepted_offer"],
    "started_day_one": ["started_day_one", "day_one_show", "showed_day_one"],
    "preboarding_complete": ["preboarding_complete", "background_check_clear", "prestart_ready"],
    "resume_hash": ["resume_hash", "document_hash", "file_hash"],
    "candidate_location": ["candidate_location", "location", "stated_location"],
    "ip_country": ["ip_country", "submission_country"],
    "time_to_schedule_hrs": ["time_to_schedule_hrs", "tts_hours", "scheduling_turnaround_hrs"],
}


@dataclass(frozen=True)
class CandidateRecord:
    candidate_id: str
    candidate_name: str
    email: str
    phone: str
    role: str
    department: str
    stage: str
    status: str  # Active, Rejected, Withdrawn, Hired
    source: str
    recruiter: str
    applied_at: datetime | None
    stage_entered_at: datetime | None
    last_interview_at: datetime | None
    scorecard_submitted: bool
    scheduled_interview: bool
    offer_extended_at: datetime | None
    offer_accepted: bool | None
    started_day_one: bool | None
    preboarding_complete: bool
    resume_hash: str
    candidate_location: str
    ip_country: str
    time_to_schedule_hrs: float | None


@dataclass(frozen=True)
class InterviewSession:
    session_id: str
    candidate_name: str
    role: str
    interviewer: str
    interviewer_team: str
    interviewer_tz: str
    candidate_tz: str
    start_utc: datetime
    duration_mins: int
    interview_type: str
    is_shadow_eligible: bool
    backup_interviewer: str


def parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    raw = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    raw = str(value or "").strip().lower()
    return raw in {"true", "1", "yes", "y", "complete", "completed", "submitted"}


def parse_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    raw = str(value).strip().lower()
    if not raw:
        return None
    if raw in {"true", "1", "yes", "y"}:
        return True
    if raw in {"false", "0", "no", "n"}:
        return False
    return None


def parse_float(value: Any) -> float | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def normalize_stage(raw_stage: str) -> str:
    key = (raw_stage or "").strip().lower()
    return STAGE_ALIASES.get(key, raw_stage.strip() or "Application")


def _pick(row: dict[str, Any], field: str) -> str:
    lowered = {k.strip().lower(): v for k, v in row.items()}
    for alias in COLUMN_ALIASES[field]:
        if alias in lowered and lowered[alias] is not None:
            return str(lowered[alias]).strip()
    return ""


def load_pipeline(path: str | Path) -> list[CandidateRecord]:
    """Load an Ashby, Greenhouse, or Workday pipeline export (CSV or JSON)."""
    file_path = Path(path)
    if file_path.suffix.lower() == ".json":
        rows = json.loads(file_path.read_text(encoding="utf-8"))
    else:
        with file_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))

    records: list[CandidateRecord] = []
    for idx, row in enumerate(rows, start=1):
        records.append(
            CandidateRecord(
                candidate_id=_pick(row, "candidate_id") or f"CAND-{idx:04d}",
                candidate_name=_pick(row, "candidate_name") or "Unknown Candidate",
                email=_pick(row, "email").lower(),
                phone=_pick(row, "phone"),
                role=_pick(row, "role") or "Unassigned Role",
                department=_pick(row, "department") or "General",
                stage=normalize_stage(_pick(row, "stage")),
                status=_pick(row, "status") or "Active",
                source=_pick(row, "source"),
                recruiter=_pick(row, "recruiter"),
                applied_at=parse_dt(_pick(row, "applied_at")),
                stage_entered_at=parse_dt(_pick(row, "stage_entered_at")),
                last_interview_at=parse_dt(_pick(row, "last_interview_at")),
                scorecard_submitted=parse_bool(_pick(row, "scorecard_submitted")),
                scheduled_interview=parse_bool(_pick(row, "scheduled_interview")),
                offer_extended_at=parse_dt(_pick(row, "offer_extended_at")),
                offer_accepted=parse_optional_bool(_pick(row, "offer_accepted")),
                started_day_one=parse_optional_bool(_pick(row, "started_day_one")),
                preboarding_complete=parse_bool(_pick(row, "preboarding_complete")),
                resume_hash=_pick(row, "resume_hash"),
                candidate_location=_pick(row, "candidate_location"),
                ip_country=_pick(row, "ip_country").upper(),
                time_to_schedule_hrs=parse_float(_pick(row, "time_to_schedule_hrs")),
            )
        )
    return records


def load_interviews(path: str | Path) -> list[InterviewSession]:
    """Load scheduled interview sessions for load balancing and multi-TZ itineraries."""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    sessions: list[InterviewSession] = []
    for row in rows:
        start_dt = parse_dt(row.get("start_utc"))
        if start_dt is None:
            continue
        sessions.append(
            InterviewSession(
                session_id=(row.get("session_id") or "").strip(),
                candidate_name=(row.get("candidate_name") or "").strip(),
                role=(row.get("role") or "").strip(),
                interviewer=(row.get("interviewer") or "").strip(),
                interviewer_team=(row.get("interviewer_team") or "").strip(),
                interviewer_tz=(row.get("interviewer_tz") or "America/Los_Angeles").strip(),
                candidate_tz=(row.get("candidate_tz") or "America/Denver").strip(),
                start_utc=start_dt,
                duration_mins=int(row.get("duration_mins") or 45),
                interview_type=(row.get("interview_type") or "Technical").strip(),
                is_shadow_eligible=parse_bool(row.get("is_shadow_eligible")),
                backup_interviewer=(row.get("backup_interviewer") or "").strip(),
            )
        )
    return sessions

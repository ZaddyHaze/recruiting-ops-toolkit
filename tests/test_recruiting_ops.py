"""Automated unit tests for recruiting_ops toolkit."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from recruiting_ops.auditor import audit_pipeline
from recruiting_ops.briefings import format_candidate_itinerary, format_weekly_digest
from recruiting_ops.metrics import analyze_interviewer_load, compute_funnel_metrics
from recruiting_ops.schema import load_interviews, load_pipeline, normalize_stage

REF_NOW = datetime(2026, 12, 8, 22, 0, tzinfo=timezone.utc)


class RecruitingOpsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pipeline = load_pipeline(ROOT / "data" / "sample_pipeline.csv")
        self.interviews = load_interviews(ROOT / "data" / "sample_interviews.csv")

    def test_stage_normalization_aliases(self) -> None:
        self.assertEqual(normalize_stage("Phone Screen"), "Recruiter Screen")
        self.assertEqual(normalize_stage("final round"), "Onsite Loop")
        self.assertEqual(normalize_stage("Offer Extended"), "Offer")
        self.assertEqual(normalize_stage("Hired"), "Started")

    def test_audit_detects_sla_hygiene_and_fraud(self) -> None:
        result = audit_pipeline(self.pipeline, reference_now=REF_NOW)
        self.assertEqual(result["total_records"], 28)
        self.assertGreater(result["counts"]["CRITICAL"], 0)
        self.assertGreater(result["counts"]["FRAUD_FLAG"], 0)
        self.assertGreater(result["counts"]["HYGIENE"], 0)
        self.assertGreaterEqual(result["hygiene_score"], 0.0)
        self.assertLessEqual(result["hygiene_score"], 100.0)

        categories = {f["category"] for f in result["findings"]}
        self.assertIn("Duplicate Resume Hash Across Identities", categories)
        self.assertIn("Location / Submission Country Mismatch", categories)
        self.assertIn("Overdue Interviewer Scorecard", categories)
        self.assertIn("Offer Approval / Closing Delay", categories)
        self.assertIn("Missing Recruiter Owner", categories)
        self.assertIn("Missing Source Attribution", categories)

    def test_funnel_metrics_math(self) -> None:
        metrics = compute_funnel_metrics(self.pipeline)
        self.assertEqual(metrics["total_candidates"], 28)
        self.assertEqual(metrics["hires_or_accepted"], 8)
        # 8 accepted vs 1 rejected offer = 88.9%
        self.assertEqual(metrics["offer_acceptance_pct"], 88.9)
        # 5 showed day 1 vs 1 no-show = 83.3%
        self.assertEqual(metrics["day_one_show_pct"], 83.3)
        self.assertIsNotNone(metrics["median_time_to_fill_days"])
        self.assertIsNotNone(metrics["median_time_to_schedule_hrs"])
        self.assertGreater(metrics["passive_and_referral_hire_pct"], 50.0)

    def test_interviewer_load_balancer_flags_overload(self) -> None:
        load = analyze_interviewer_load(self.interviews, weekly_hour_cap=4.0)
        self.assertEqual(load["overloaded_count"], 1)
        top = load["panelists"][0]
        self.assertEqual(top["interviewer"], "Dr. Aris Thorne")
        self.assertEqual(top["status"], "OVERLOADED")
        self.assertEqual(top["weekly_hours"], 5.0)
        self.assertTrue(any("Linnea Park" in rec for rec in load["rebalance_recommendations"]))

    def test_digest_and_multi_tz_itinerary(self) -> None:
        audit = audit_pipeline(self.pipeline, reference_now=REF_NOW)
        metrics = compute_funnel_metrics(self.pipeline)
        load = analyze_interviewer_load(self.interviews, weekly_hour_cap=4.0)

        digest = format_weekly_digest(audit, metrics, load)
        self.assertIn("Weekly Recruiting Operations & Pipeline Health Digest", digest)
        self.assertIn("Offer Acceptance Rate", digest)
        self.assertIn("Dr. Aris Thorne", digest)

        itinerary = format_candidate_itinerary(self.interviews, "Gavin Brooks")
        self.assertIn("Interview Itinerary — Gavin Brooks", itinerary)
        self.assertIn("CST (Taipei)", itinerary)
        self.assertIn("ET", itinerary)
        self.assertIn("Coordinator Pre-Loop Checklist", itinerary)


if __name__ == "__main__":
    unittest.main()

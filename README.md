# Recruiting Operations Toolkit

A lightweight, zero-dependency **Recruiting Operations & Coordination Workbench** built to treat hiring as a measurable, high-craft system. Designed for high-growth teams running **Ashby, Greenhouse, or Workday** that want clean ATS hygiene, automated SLA enforcement, fraud/duplicate triage, interviewer load balancing, and multi-time-zone interview coordination.

> **Interactive Browser Demo:** Open [`docs/index.html`](docs/index.html) directly in any browser (or publish via GitHub Pages) to explore the live dashboard with sample scale-up data or drag-and-drop your own ATS CSV export.

---

## Why I Built This

High-velocity hiring breaks down in predictable places: candidates waiting more than 24 hours to be scheduled, overdue interviewer scorecards delaying debriefs, overloaded engineers burning out on panels, duplicate/fraudulent inbound spam burying real talent, and pre-boarding gaps causing preventable Day-1 drop-off.

This toolkit automates the operational hygiene checks and weekly reporting loops that Recruiting Coordinators and Recruiting Operations Specialists run every week—with clean JSON/Markdown outputs designed to plug straight into Slack, Notion, or AI/MCP workflows.

## Key Capabilities

1. **Unified ATS Schema Mapper (`src/recruiting_ops/schema.py`)**
   - Normalizes CSV/JSON exports across **Ashby, Greenhouse, and Workday** column naming conventions and stage aliases.
2. **ATS Pipeline Hygiene, SLA Breach & Fraud-Anomaly Auditor (`src/recruiting_ops/auditor.py`)**
   - Flags unscheduled candidates breaching 24h/48h SLAs, overdue interviewer scorecards, stalled debriefs (>48h), delayed offer approvals (>72h), and incomplete pre-boarding checklists protecting Day-1 show rate.
   - Surfaces missing recruiter ownership and blank source attribution.
   - Detects **duplicate resume hashes across distinct emails**, **shared phone numbers across distinct identities**, and **stated-location vs. submission-country mismatches** before interviewer panel time is spent.
   - Calculates a weighted **0–100 ATS Hygiene & SLA Score**.
3. **Funnel Analytics & Interviewer Load Balancer (`src/recruiting_ops/metrics.py`)**
   - Tracks stage-to-stage pass-through conversion, Median & P90 **Time-to-Schedule** and **Time-to-Fill**, **Offer Acceptance Rate**, **Day-1 Show Rate**, and **Passive/Referral Hire Share**.
   - Measures weekly interview hours per panelist, flags overloaded engineers, and recommends balanced swaps with lower-load teammates or designated backup panelists.
4. **Weekly `#recruiting-ops` Digest & Multi-Time-Zone Itinerary Generator (`src/recruiting_ops/briefings.py`)**
   - Outputs a copy-ready weekly Markdown/Slack pipeline health briefing.
   - Generates candidate-ready interview itineraries across US (`PT`/`MT`/`ET`) and APAC (`Taipei`/`Singapore`) time zones with internal backup panelists and pre-loop coordinator checklists.
5. **Zero-Build Interactive Web Workbench (`docs/index.html`)**
   - Client-side interactive dashboard supporting custom CSV drag-and-drop, filterable SLA/fraud triage, visual funnel & source analytics, interviewer load balancing, multi-time-zone loop conversion, and one-click Slack digest copy.

---

## Quick Start (Python 3.10+, Zero External Dependencies)

```bash
# Run the full test suite
python3 -m unittest discover -s tests -v

# 1. Audit ATS pipeline hygiene, SLA breaches, and fraud flags
PYTHONPATH=src python3 -m recruiting_ops audit \
  --pipeline data/sample_pipeline.csv \
  --as-of 2026-12-08T22:00:00Z

# 2. Compute funnel conversion, cycle times, and source quality
PYTHONPATH=src python3 -m recruiting_ops metrics \
  --pipeline data/sample_pipeline.csv

# 3. Check weekly interviewer load balance & rebalance recommendations
PYTHONPATH=src python3 -m recruiting_ops load \
  --interviews data/sample_interviews.csv \
  --cap 4.0

# 4. Generate a weekly #recruiting-ops Slack/Markdown digest (or --format json for MCP/AI pipelines)
PYTHONPATH=src python3 -m recruiting_ops digest \
  --pipeline data/sample_pipeline.csv \
  --interviews data/sample_interviews.csv \
  --as-of 2026-12-08T22:00:00Z

# 5. Generate a multi-timezone candidate interview itinerary (US + Taipei)
PYTHONPATH=src python3 -m recruiting_ops itinerary \
  --interviews data/sample_interviews.csv \
  --candidate "Gavin Brooks"
```

## Example Weekly Digest Output

```markdown
# Weekly Recruiting Operations & Pipeline Health Digest
## 1. Executive KPI Snapshot
- ATS Hygiene & SLA Score: 52.7 / 100
- Active Pipeline: 17 candidates (of 28 total tracked)
- Median Time-to-Schedule: 11.8h (P90: 24.5h)
- Median Time-to-Fill: 13.1 days (P90: 14.3 days)
- Offer Acceptance Rate: 88.9% | Day-1 Show Rate: 83.3%
- Passive & Referral Hire Share: 62.5%
```

## Architecture

```text
Ashby / Greenhouse / Workday Export (CSV / JSON)
        │
        ▼
  schema.py          ── Normalizes stages, timestamps, and ATS column aliases
        │
   ┌────┴──────────────────────┐
   ▼                           ▼
auditor.py                  metrics.py
• SLA Breach Detection      • Stage Pass-Through Funnel
• ATS Hygiene Scoring       • Median/P90 TTF & TTS
• Fraud/Duplicate Triage    • Offer Acceptance & Day-1 Show Rate
                            • Interviewer Load Balancer
   └────────────┬──────────────┘
                ▼
          briefings.py      ── Weekly #recruiting-ops Digest & Multi-TZ Itineraries
                │
                ▼
         docs/index.html    ── Standalone Interactive Workbench (GitHub Pages Ready)
```

---

## Author

**Travis Hergenreder** — Recruiting Operations & Talent Acquisition Specialist  
Denver, CO | [linkedin.com/in/travisherg](https://www.linkedin.com/in/travisherg) | travisherg@gmail.com

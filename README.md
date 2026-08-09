# med-reconcile-agent

**Autonomous Medication Reconciliation & Drug Interaction Safety Agent**

An agentic AI system that autonomously reconciles a patient's medication list at hospital discharge, detects clinically significant drug-drug interactions, surfaces FDA safety alerts, and generates a structured discharge safety report — all in a single pipeline run.

---

## The Problem

Post-discharge medication errors affect **50–53% of patients** (Keers et al., 2013). Adverse drug events are the leading cause of 30-day hospital readmissions. Manual medication reconciliation by a clinical pharmacist takes 45–90 minutes per patient and is prone to omissions under time pressure.

This agent automates the core reconciliation workflow using an autonomous multi-step reasoning loop — not a chatbot wrapper.

---

## Architecture: 6-Step Agentic Loop

```
Input: patient info + raw medication list
  │
  ▼
Step 1: Parse medication list (normalization preprocessing)
  │
  ▼
Step 2: [TOOL] tool_normalize_medication()
        → RxNorm live API (with offline reference fallback)
        → Maps brand names, generics, misspellings → canonical RxCUI
  │
  ▼
Step 3: [TOOL] tool_check_interactions()
        → RxNav DDI live API (with curated reference fallback)
        → Pairwise interaction check across all normalized medications
  │
  ▼
Step 4: [TOOL] tool_get_fda_alerts()
        → OpenFDA live API (with curated reference fallback)
        → Black-box warnings, MedWatch alerts, safety communications
  │
  ▼
Step 5: [REASONING] tool_prioritize_interactions()
        → Severity ranking: CRITICAL > MAJOR > MODERATE > MINOR
        → Risk-level assessment for overall medication profile
  │
  ▼
Step 6: [SYNTHESIS] tool_generate_report()
        → Structured discharge safety report with action items
  │
  ▼
Output: JSON report + formatted clinical summary
```

Each step calls an explicit tool function with a defined input/output contract — this is genuine tool-calling agentic architecture, not a monolithic pipeline.

---

## Offline-First Design

The agent tries live APIs first (NIH RxNorm, RxNav, OpenFDA) and silently falls back to a comprehensive offline reference database when APIs are unreachable. The offline database mirrors the exact JSON response shapes of the live APIs and contains 15 medications, 8 clinically validated interactions, and 4 FDA safety alerts.

This design reflects real-world clinical informatics constraints: hospital networks frequently restrict outbound API calls, and patient safety cannot depend on network availability.

---

## Quick Start

```bash
git clone https://github.com/ai-summer2025/med-reconcile-agent
cd med-reconcile-agent
pip install -r requirements.txt

# Run demo (72-year-old cardiac patient, 11 medications)
python agent.py --demo

# Run with custom patient file
python agent.py --patient-file examples/patient_meds.json

# Force offline mode
python agent.py --demo --no-live-api

# Save full JSON report
python agent.py --demo --output report.json

# Quiet mode (report only, no agent logging)
python agent.py --demo --quiet
```

---

## Example Output (truncated)

```
======================================================================
  MEDICATION RECONCILIATION DISCHARGE SAFETY REPORT
======================================================================

Patient: Patient A  |  MRN: MRN-2024-00817
Discharge: 2026-08-09  |  Dx: Acute decompensated heart failure

  OVERALL RISK: [CRITICAL]
  Interactions: 5 total  (CRITICAL: 1, MAJOR: 2, MODERATE: 2)
  Unrecognized (pharmacist review needed): herbal supplement

──────────────────────────────────────────────────────────────────────
  DRUG INTERACTIONS (priority order)
──────────────────────────────────────────────────────────────────────

  [CRITICAL] Warfarin + Amiodarone
    Mechanism : CYP2C9 inhibition
    Effects   : Bleeding, Hemorrhage, Elevated INR
    Action    : Reduce warfarin dose by 30-50%; monitor INR every 3-5 days until stable.

  [MAJOR] Warfarin + Aspirin
    Mechanism : Protein displacement + platelet inhibition
    Effects   : GI bleeding, Prolonged bleeding time, Bruising
    Action    : Use lowest effective aspirin dose (<=81 mg/day); monitor closely.
...
```

---

## Patient File Format

```json
{
  "patient_info": {
    "name": "Patient B",
    "mrn": "MRN-2024-00999",
    "age": 68,
    "discharge_date": "2026-08-09",
    "admitting_diagnosis": "Atrial fibrillation"
  },
  "medications": [
    "warfarin", "amiodarone", "digoxin", "furosemide", "lisinopril"
  ]
}
```

---

## Running Tests

```bash
python -m pytest test_agent.py -v
```

---

## Data Sources

| Source | Usage | Mode |
|--------|-------|------|
| NIH RxNorm REST API | Drug normalization / RxCUI lookup | Live (fallback: offline reference) |
| NLM RxNav DDI API | Drug-drug interaction pairs | Live (fallback: offline reference) |
| FDA OpenFDA API | Safety alerts, black-box warnings | Live (fallback: offline reference) |

---

## Clinical Evidence Base

- Keers RN et al. (2013). *Causes of medication administration errors in hospitals.* Drug Safety, 36(11), 1045–1067.
- FDA Drug Safety Communications: Amiodarone (2022), Simvastatin (2021), Clopidogrel (2021), Warfarin (2023)
- RxNav DDI interaction database (NLM, National Library of Medicine)

---

## Disclaimer

This tool is for **clinical decision support and research purposes only**. All findings must be verified by a licensed clinical pharmacist or physician before any clinical action is taken. This software does not provide medical advice.

---

## License

MIT License. See [LICENSE](LICENSE) for details.

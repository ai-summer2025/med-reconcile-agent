# 🏥 med-reconcile-agent

> **Autonomous Medication Reconciliation Agent** — detects discrepancies and drug interactions across care transitions using a 6-step agentic pipeline + the free FDA OpenFDA API.

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Tests: 78 passing](https://img.shields.io/badge/tests-78%20passing-brightgreen)]()
[![No paid APIs](https://img.shields.io/badge/APIs-free%20only-orange)](https://open.fda.gov/)
[![Healthcare AI](https://img.shields.io/badge/domain-healthcare%20AI-red)]()

---

## The Problem

**1 in 7 patients experiences a medication error during care transitions** — hospital admission, ICU transfer, or discharge. These errors — omitted home medications, dangerous new additions, unreviewed dose changes, and drug-drug interactions — cause approximately **350,000 adverse drug events annually in the US** (IOM 2007) costing **$5.6 billion/year** (AHRQ 2023).

The bottleneck is manual. A pharmacist must:
1. Collect medication lists from multiple sources (home, outpatient pharmacy, prior hospital records)
2. Compare them against what was ordered during admission and what's being prescribed at discharge
3. Flag every discrepancy and assess its clinical significance
4. Check all drug pairs for interactions
5. Prioritize a clinician action list — before the patient leaves

For a patient on 10+ medications, this takes **60–90 minutes of expert pharmacist time**. For a 300-bed hospital with 50 daily discharges, it's impossible to do thoroughly for every patient.

A January 2026 JMIR scoping review of **94 AI studies** on medication reconciliation found that:
- **Only 2 of 94 studies** addressed discrepancy *identification*
- **Zero studies** addressed discrepancy *resolution*
- AI use in reconciliation "remains limited"

**This agent closes that gap.**

---

## How It Works

`med-reconcile-agent` runs a **6-step autonomous pipeline** on every patient at the moment of care transition:

```
┌─────────────────────────────────────────────────────────────────────┐
│                   MEDICATION RECONCILIATION AGENT                    │
├──────────┬──────────┬──────────┬──────────┬──────────┬─────────────┤
│ Step 1   │ Step 2   │ Step 3   │ Step 4   │ Step 5   │   Step 6    │
│ INTAKE   │RECONCILE │  LOOKUP  │INTERACTIONS│STRATIFY │   REPORT   │
│          │          │          │          │          │             │
│ Parse &  │ Diff home│ Enrich   │ Check all│ Score    │ Generate   │
│ normalize│ vs disch-│ via FDA  │ discharge│ overall  │ clinician- │
│ all 3    │ arge;    │ OpenFDA  │ drug pairs│ risk;    │ ready      │
│ settings │ classify │ API (free│ for known│ prioritize│ action     │
│          │ each     │ no key)  │ interactions│ actions │ report    │
│ HOME     │ change   │          │          │          │             │
│ ADMISSION│          │          │          │ CRITICAL │ JSON + CLI  │
│ DISCHARGE│ OMITTED  │ Pharm    │ CRITICAL │ HIGH     │ output      │
│          │ ADDED    │ class +  │ MAJOR    │ MODERATE │             │
│          │ DOSE UP  │ warnings │ MODERATE │ LOW      │             │
│          │ ROUTE    │          │ MINOR    │          │             │
│          │ FREQ     │          │          │          │             │
│          │ ALLERGY! │          │          │          │             │
└──────────┴──────────┴──────────┴──────────┴──────────┴─────────────┘
```

### What it detects

| Category | Examples |
|----------|---------|
| **Allergy conflicts** | Ibuprofen prescribed to patient with NSAID allergy — `CRITICAL` |
| **High-alert omissions** | Warfarin missing from discharge orders — `HIGH` |
| **Dangerous additions** | Opioid added to patient already on benzodiazepine — `CRITICAL` |
| **Drug interactions** | Warfarin + amiodarone, opioid + benzo, SSRI + MAOI, QT-prolonging pairs |
| **Dose changes** | Furosemide doubled from home dose — verify intent |
| **Cardiac drug omissions** | Beta-blocker abruptly stopped post-MI — `MODERATE` |
| **Polypharmacy flags** | 10+ medications -> pharmacist consult triggered |
| **Elderly risk adjustment** | Age >= 75 -> 1.3x risk multiplier per STOPP/START criteria |

### Drug database (embedded, fully offline)

- **34 drug classes** covering 300+ medications
- **Brand -> generic name normalization** (Lipitor -> atorvastatin, etc.)
- **35 class-level interactions** with mechanism and clinical guidance
- **25 individual drug-pair interactions** with specific clinical notes
- **High-alert medication list** (ISMP 2023)
- **FDA OpenFDA enrichment** for therapeutic class and black-box warnings (optional, free)

---

## Installation

```bash
git clone https://github.com/ai-summer2025/med-reconcile-agent.git
cd med-reconcile-agent
pip install -r requirements.txt
```

**Python 3.9+ required. No paid API keys.** (FDA OpenFDA is free and public.)

---

## Usage

### Run a demo case

```bash
# Case 1: Elderly diabetic patient at hospital discharge (9 home meds -> complex discharge)
python reconcile_agent.py --demo

# Case 2: Cardiac patient (NSTEMI + AFib) — triple antithrombotic therapy detected
python reconcile_agent.py --demo-case 2

# Case 3: Elderly polypharmacy (83yo bipolar + NSAIDs prescribed despite documented NSAID allergy!)
python reconcile_agent.py --demo-case 3

# Fully offline mode (no FDA API calls)
python reconcile_agent.py --demo --no-openfda

# Save JSON report
python reconcile_agent.py --demo-case 2 --output report.json

# Verbose agent log
python reconcile_agent.py --demo --verbose
```

### Run on your own patient case

```bash
python reconcile_agent.py --patient my_patient.json
```

Your case file format (see `demo_cases/` for examples):

```json
{
  "patient": {
    "id": "PT-001",
    "name": "Patient Name",
    "age": 72,
    "weight_kg": 70,
    "allergies": ["penicillin"],
    "primary_dx": "HTN, T2DM, Heart Failure"
  },
  "home_medications": [
    {"name": "Metformin", "dose": "1000mg", "route": "PO", "frequency": "BID", "indication": "T2DM"},
    {"name": "Lisinopril", "dose": "10mg", "route": "PO", "frequency": "daily", "indication": "HTN"}
  ],
  "admission_medications": [...],
  "discharge_medications": [...]
}
```

> **Brand names are automatically resolved to generics** — you can use "Lipitor", "Lasix", "Coumadin", etc.

---

## Example Output

```
╔══════════════════════════════════════════════════════╗
║      🏥  Med-Reconcile Agent  v1.0                   ║
║  Autonomous Medication Reconciliation Pipeline        ║
╚══════════════════════════════════════════════════════╝

  Patient:  Robert K. | Age: 65 | Dx: NSTEMI, Atrial Fibrillation, HTN
  Meds:     6 home | 7 admission | 8 discharge

  ▶  Step 1/6: INTAKE   Parsing and normalizing medication lists
  ▶  Step 2/6: RECONCILE  Comparing HOME vs DISCHARGE
  ▶  Step 3/6: LOOKUP   Enriching via FDA OpenFDA drug label API
  ▶  Step 4/6: INTERACT  Checking all discharge medication pairs
  ▶  Step 5/6: STRATIFY  Computing overall risk score
  ▶  Step 6/6: REPORT   Generating clinician-ready report

  Pipeline complete in 1.23s

════════════════════════════════════════════════════════════
  MEDICATION RECONCILIATION REPORT
════════════════════════════════════════════════════════════
  Patient:    Robert K.  |  Age: 65  |  Weight: 85.0 kg
  Allergies:  codeine

  🔴  OVERALL RISK: HIGH  (score: 44.0)
  Reconciliation reviewed 6 home meds vs 8 discharge meds.
  Found 3 discrepancy(ies) (1 critical/high) and 6 interaction(s) (5 critical/major).
  Pharmacist consultation REQUIRED before discharge.

  ⚠️  HIGH-ALERT MEDICATIONS ON DISCHARGE:
      • warfarin
      • simvastatin  ← FDA warns: cap at 20mg with amiodarone

  DISCREPANCIES (3):
   1. [   HIGH] ADDED               — clopidogrel 75mg PO daily
       Comparison: HOME -> DISCHARGE
       Action:  NEW high-alert medication added... verify DAPT indication

  DRUG INTERACTIONS (6):
   1. [ CRITICAL] warfarin ↔ aspirin
       Mechanism:  Aspirin inhibits COX-1 (antiplatelet) AND displaces warfarin from albumin...
       Action:     IMMEDIATE ACTION — Contact prescriber before patient leaves.

   2. [   MAJOR] simvastatin ↔ amiodarone
       Mechanism:  Amiodarone inhibits CYP3A4; simvastatin exposure increases >3x. FDA limit: 20mg
       Action:     Contact prescriber within 1 hour...

  💊  PHARMACIST CONSULTATION REQUIRED BEFORE DISCHARGE
```

---

## Running Tests

```bash
python -m pytest test_main.py -v
```

**78 tests** covering:
- Drug name normalization (brand -> generic, case insensitivity, edge cases)
- Drug class classification
- High-alert medication identification
- Interaction detection (critical/major/moderate/minor)
- Each agent step (INTAKE, RECONCILE, LOOKUP, INTERACT, STRATIFY)
- End-to-end demo cases (all 3 scenarios)
- Report structure and JSON serializability
- Custom patient case loading

---

## Why This Matters

| Metric | Value |
|--------|-------|
| Annual US adverse drug events (transitions) | ~350,000 (IOM) |
| Annual cost of medication errors | $5.6 billion (AHRQ) |
| % occurring at care transitions | 67% |
| Time saved per reconciliation | 60–90 minutes of pharmacist time |
| AI tools for discrepancy *resolution* (2026) | **0 published** (JMIR scoping review) |

This agent runs a full reconciliation in **under 2 seconds** and produces an immediately actionable clinical report — enabling pharmacists to focus on the highest-risk patients rather than data entry.

---

## Architecture

```
med-reconcile-agent/
├── reconcile_agent.py    # 6-step autonomous pipeline + CLI
├── drug_db.py            # Embedded drug interaction database (fully offline)
│                         #   • 34 drug classes, 300+ medications
│                         #   • 35 class-level interactions
│                         #   • 25 individual drug-pair interactions
│                         #   • Brand -> generic normalization (200+ drugs)
│                         #   • High-alert medication list (ISMP 2023)
├── test_main.py          # 78 unit + integration tests
├── requirements.txt      # pytest only
└── demo_cases/           # 3 realistic patient scenarios
    ├── case1_discharge_diabetes.json
    ├── case2_cardiac_admission.json
    └── case3_polypharmacy_elderly.json
```

---

## Data Sources

| Data | Source |
|------|--------|
| Drug class interactions | FDA Drug Labels via OpenFDA API (public domain) |
| Black Box Warning interactions | FDA Drug Safety Communications |
| High-alert medications | ISMP High-Alert Medications List (2023) |
| Elderly medication criteria | STOPP/START v3 (O'Mahony et al., Age Ageing 2023) |
| Clinical pharmacology notes | Evidence-based references embedded in `drug_db.py` |
| OpenFDA enrichment | https://open.fda.gov/apis/ — free, no API key required |

**This tool is for educational and research purposes only.** It is not a substitute for clinical judgment by a licensed pharmacist or physician. All outputs should be reviewed by a qualified healthcare professional before clinical decisions are made.

---

## Contributing

Pull requests welcome! Highest-value contributions:

1. **Extend the interaction database** (`drug_db.py`) — add more drug classes and pairs
2. **Add FHIR support** — parse medication resources from HL7 FHIR R4 MedicationRequest bundles
3. **NLP parser** — extract medications from free-text clinical notes (using SpaCy + scispaCy)
4. **Allergen cross-reactivity** — penicillin -> cephalosporin cross-reactivity logic
5. **Renal dose adjustment** — flag medications requiring dose adjustment at CKD Stage >= 3
6. **Stewardship rules** — STOPP/START full criteria implementation for older adults

```bash
git checkout -b feature/fhir-support
# make your changes
python -m pytest test_main.py -v  # all tests must pass
git commit -m "feat: add FHIR MedicationRequest parsing"
```

---

## License

MIT License — free to use, fork, and build on.

```
Copyright (c) 2026 ai-summer2025
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files, to deal in the Software
without restriction, including without limitation the rights to use, copy,
modify, merge, publish, distribute, sublicense, and/or sell copies of the
Software.
```

---

## References

1. JMIR (2026). AI-Based Automation for Medication Reconciliation: Scoping Review. doi:10.2196/86760
2. Institute of Medicine (2007). *Preventing Medication Errors*. National Academies Press.
3. AHRQ (2023). Medication Reconciliation Technical Brief. Publication No. 23-EHC025.
4. O'Mahony et al. (2023). STOPP/START criteria for potentially inappropriate prescribing in older people. *Age and Ageing*, 52(4).
5. ISMP (2023). ISMP List of High-Alert Medications in Acute Care Settings.
6. FDA OpenFDA Drug Label API: https://open.fda.gov/apis/drug/label/

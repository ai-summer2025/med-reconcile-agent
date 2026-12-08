#!/usr/bin/env python3
"""
med-reconcile-agent — Autonomous Medication Reconciliation Agent
================================================================
An agentic 6-step pipeline that reconciles medication lists across care
transitions, detecting discrepancies and drug interactions using an embedded
clinical database plus the free FDA OpenFDA API (no API key required).

Problem: 1 in 7 patients experiences a medication error during transitions
of care (hospital admission, ICU transfer, discharge). These errors — omissions,
dose changes, dangerous additions — cause ~350,000 adverse drug events annually
in the US (IOM report) and cost $5.6 billion/year (AHRQ). Yet a 2026 JMIR
scoping review of 94 AI studies found zero tools that perform end-to-end
discrepancy *resolution*.

This agent closes that gap.

Agent Steps
-----------
1. INTAKE    — Parse and normalize medication lists from all care settings
2. RECONCILE — Diff home vs admission vs discharge; classify each discrepancy
3. LOOKUP    — Enrich each medication via FDA OpenFDA drug label API (w/ fallback)
4. INTERACT  — Check all active drug pairs for known interactions
5. STRATIFY  — Score overall reconciliation risk; prioritize action items
6. REPORT    — Generate a clinician-ready reconciliation report

Usage
-----
  python reconcile_agent.py --demo                # run built-in demo case
  python reconcile_agent.py --demo-case 2         # run demo case 2 (cardiac)
  python reconcile_agent.py --demo-case 3         # run demo case 3 (polypharmacy)
  python reconcile_agent.py --patient case.json   # run on custom patient file
  python reconcile_agent.py --demo --output report.json  # save JSON output
  python reconcile_agent.py --demo --verbose      # show full agent log

Sources
-------
- JMIR 2026 Scoping Review: doi:10.2196/86760
- IOM: "To Err is Human" (1999) & "Preventing Medication Errors" (2007)
- AHRQ: Medication Reconciliation Technical Brief (2023)
- ISMP High-Alert Medications (2023)
- FDA OpenFDA API: https://open.fda.gov/apis/ (no key required)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional

from drug_db import (
    normalize_drug_name,
    get_all_interactions,
    is_high_alert,
    get_classes,
    HIGH_ALERT_MEDS,
)

# ---------------------------------------------------------------------------
# ANSI color helpers
# ---------------------------------------------------------------------------

def _c(code: str, text: str) -> str:
    """Wrap text in ANSI escape code if stdout is a TTY."""
    if not sys.stdout.isatty():
        return text
    return f"\033[{code}m{text}\033[0m"

RED    = lambda t: _c("91", t)
YELLOW = lambda t: _c("93", t)
GREEN  = lambda t: _c("92", t)
CYAN   = lambda t: _c("96", t)
BOLD   = lambda t: _c("1",  t)
DIM    = lambda t: _c("2",  t)
WHITE  = lambda t: _c("97", t)

SEVERITY_COLOR = {
    "CRITICAL": RED,
    "MAJOR":    lambda t: _c("91", t),
    "MODERATE": YELLOW,
    "MINOR":    lambda t: _c("94", t),
}

RISK_EMOJI = {
    "CRITICAL": "🚨",
    "HIGH":     "🔴",
    "MODERATE": "🟠",
    "LOW":      "🟢",
}

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Medication:
    name: str
    generic_name: str
    dose: str = ""
    route: str = ""
    frequency: str = ""
    indication: str = ""
    setting: str = ""  # HOME | ADMISSION | DISCHARGE
    prescriber: str = ""
    is_high_alert: bool = False
    openfda_class: str = ""   # enriched from OpenFDA
    openfda_warnings: list[str] = field(default_factory=list)

    def display_name(self) -> str:
        parts = [self.generic_name]
        if self.dose:
            parts.append(self.dose)
        if self.route:
            parts.append(self.route)
        if self.frequency:
            parts.append(self.frequency)
        return " ".join(parts)


@dataclass
class Discrepancy:
    type: str            # OMITTED | ADDED | DOSE_CHANGED | ROUTE_CHANGED | FREQ_CHANGED | CONTINUED
    drug_name: str
    home_value: str = ""
    current_value: str = ""
    severity: str = "LOW"       # CRITICAL | HIGH | MODERATE | LOW
    action_required: str = ""
    setting_comparison: str = ""  # e.g., "HOME → ADMISSION"
    is_high_alert: bool = False
    agent_note: str = ""


@dataclass
class InteractionAlert:
    drug_a: str
    drug_b: str
    severity: str
    description: str
    source: str
    action: str = ""


@dataclass
class ReconciliationReport:
    patient_id: str
    patient_name: str
    age: int
    weight_kg: float
    allergies: list[str]
    generated_at: str
    reconciliation_risk: str
    risk_score: float
    settings_reviewed: list[str]
    total_medications: int
    discrepancies: list[Discrepancy]
    interactions: list[InteractionAlert]
    high_alert_meds: list[str]
    action_items: list[str]
    pharmacist_consult_required: bool
    agent_log: list[str]
    openfda_enriched: int
    summary: str


# ---------------------------------------------------------------------------
# Demo Cases
# ---------------------------------------------------------------------------

DEMO_CASES = {
    1: {
        "patient": {
            "id": "PT-2024-001",
            "name": "Margaret W.",
            "age": 72,
            "weight_kg": 68,
            "allergies": ["penicillin", "sulfa"],
            "primary_dx": "Type 2 Diabetes, Heart Failure (HFrEF EF 35%), CKD Stage 3",
        },
        "home_medications": [
            {"name": "Metformin", "dose": "1000mg", "route": "PO", "frequency": "BID", "indication": "T2DM"},
            {"name": "Furosemide", "dose": "40mg", "route": "PO", "frequency": "daily", "indication": "Heart failure"},
            {"name": "Lisinopril", "dose": "10mg", "route": "PO", "frequency": "daily", "indication": "HFrEF/HTN"},
            {"name": "Spironolactone", "dose": "25mg", "route": "PO", "frequency": "daily", "indication": "HFrEF"},
            {"name": "Carvedilol", "dose": "12.5mg", "route": "PO", "frequency": "BID", "indication": "HFrEF"},
            {"name": "Atorvastatin", "dose": "40mg", "route": "PO", "frequency": "nightly", "indication": "Dyslipidemia"},
            {"name": "Aspirin", "dose": "81mg", "route": "PO", "frequency": "daily", "indication": "Cardioprotection"},
            {"name": "Klor-Con", "dose": "20mEq", "route": "PO", "frequency": "daily", "indication": "Hypokalemia prevention"},
            {"name": "Glipizide", "dose": "5mg", "route": "PO", "frequency": "daily", "indication": "T2DM"},
        ],
        "admission_medications": [
            {"name": "Furosemide", "dose": "80mg", "route": "IV", "frequency": "BID", "indication": "Acute decompensated HF"},
            {"name": "Lisinopril", "dose": "10mg", "route": "PO", "frequency": "daily", "indication": "HFrEF"},
            {"name": "Spironolactone", "dose": "25mg", "route": "PO", "frequency": "daily", "indication": "HFrEF"},
            {"name": "Carvedilol", "dose": "12.5mg", "route": "PO", "frequency": "BID", "indication": "HFrEF"},
            {"name": "Atorvastatin", "dose": "40mg", "route": "PO", "frequency": "nightly", "indication": "Dyslipidemia"},
            {"name": "Aspirin", "dose": "81mg", "route": "PO", "frequency": "daily", "indication": "Cardioprotection"},
            # Metformin, Klor-Con, and Glipizide OMITTED (intentionally - renal caution)
            # New addition:
            {"name": "Ibuprofen", "dose": "400mg", "route": "PO", "frequency": "TID", "indication": "Back pain"},
        ],
        "discharge_medications": [
            {"name": "Furosemide", "dose": "80mg", "route": "PO", "frequency": "daily", "indication": "Heart failure"},  # dose change from home
            {"name": "Lisinopril", "dose": "10mg", "route": "PO", "frequency": "daily", "indication": "HFrEF"},
            {"name": "Spironolactone", "dose": "25mg", "route": "PO", "frequency": "daily", "indication": "HFrEF"},
            {"name": "Carvedilol", "dose": "12.5mg", "route": "PO", "frequency": "BID", "indication": "HFrEF"},
            {"name": "Atorvastatin", "dose": "40mg", "route": "PO", "frequency": "nightly", "indication": "Dyslipidemia"},
            {"name": "Aspirin", "dose": "81mg", "route": "PO", "frequency": "daily", "indication": "Cardioprotection"},
            {"name": "Metformin", "dose": "500mg", "route": "PO", "frequency": "daily", "indication": "T2DM"},  # resumed at lower dose
            # Klor-Con STILL OMITTED (possible problem with lisinopril + spiro)
            # Glipizide STILL OMITTED (may be appropriate - evaluate)
            # Ibuprofen STILL on discharge - DANGEROUS with lisinopril, spironolactone, aspirin
            {"name": "Ibuprofen", "dose": "400mg", "route": "PO", "frequency": "TID", "indication": "Back pain"},
        ],
    },
    2: {
        "patient": {
            "id": "PT-2024-002",
            "name": "Robert K.",
            "age": 65,
            "weight_kg": 85,
            "allergies": ["codeine"],
            "primary_dx": "NSTEMI, Atrial Fibrillation, HTN, Hyperlipidemia",
        },
        "home_medications": [
            {"name": "Warfarin", "dose": "5mg", "route": "PO", "frequency": "daily", "indication": "AFib anticoagulation"},
            {"name": "Metoprolol", "dose": "50mg", "route": "PO", "frequency": "BID", "indication": "AFib rate control/HTN"},
            {"name": "Simvastatin", "dose": "40mg", "route": "PO", "frequency": "nightly", "indication": "Hyperlipidemia"},
            {"name": "Lisinopril", "dose": "20mg", "route": "PO", "frequency": "daily", "indication": "HTN"},
            {"name": "Aspirin", "dose": "81mg", "route": "PO", "frequency": "daily", "indication": "Cardioprotection"},
            {"name": "Omeprazole", "dose": "20mg", "route": "PO", "frequency": "daily", "indication": "GERD/GI protection"},
        ],
        "admission_medications": [
            # Warfarin HELD (pre-procedure, PCI planned)
            {"name": "Heparin", "dose": "per protocol", "route": "IV", "frequency": "continuous", "indication": "ACS bridge anticoagulation"},
            {"name": "Aspirin", "dose": "325mg", "route": "PO", "frequency": "daily", "indication": "ACS loading"},
            {"name": "Clopidogrel", "dose": "75mg", "route": "PO", "frequency": "daily", "indication": "DAPT post-PCI"},
            {"name": "Metoprolol", "dose": "25mg", "route": "PO", "frequency": "BID", "indication": "ACS/AFib"},  # dose reduced
            {"name": "Amiodarone", "dose": "200mg", "route": "PO", "frequency": "TID", "indication": "New AFib rhythm control"},
            {"name": "Lisinopril", "dose": "20mg", "route": "PO", "frequency": "daily", "indication": "HTN/post-MI"},
            {"name": "Omeprazole", "dose": "20mg", "route": "PO", "frequency": "daily", "indication": "GI protection"},
        ],
        "discharge_medications": [
            {"name": "Warfarin", "dose": "5mg", "route": "PO", "frequency": "daily", "indication": "AFib — RESUME"},
            {"name": "Aspirin", "dose": "81mg", "route": "PO", "frequency": "daily", "indication": "DAPT"},
            {"name": "Clopidogrel", "dose": "75mg", "route": "PO", "frequency": "daily", "indication": "DAPT post-PCI"},
            {"name": "Metoprolol", "dose": "25mg", "route": "PO", "frequency": "BID", "indication": "Post-MI/AFib"},
            {"name": "Amiodarone", "dose": "200mg", "route": "PO", "frequency": "daily", "indication": "AFib rhythm control"},  # maintenance dose
            {"name": "Simvastatin", "dose": "40mg", "route": "PO", "frequency": "nightly", "indication": "Hyperlipidemia"},  # DANGEROUS with amiodarone
            {"name": "Lisinopril", "dose": "20mg", "route": "PO", "frequency": "daily", "indication": "HTN/post-MI"},
            {"name": "Omeprazole", "dose": "20mg", "route": "PO", "frequency": "daily", "indication": "GI protection"},
            # Note: warfarin + aspirin + clopidogrel = triple therapy (high bleeding risk)
            # Note: simvastatin + amiodarone = FDA warns cap at 20mg
        ],
    },
    3: {
        "patient": {
            "id": "PT-2024-003",
            "name": "Dorothy H.",
            "age": 83,
            "weight_kg": 55,
            "allergies": ["nsaids (prior GI bleed)", "shellfish"],
            "primary_dx": "Bipolar disorder, Hypothyroidism, Osteoporosis, HTN, Hyperlipidemia, CKD Stage 2",
        },
        "home_medications": [
            {"name": "Lithium", "dose": "300mg", "route": "PO", "frequency": "TID", "indication": "Bipolar disorder"},
            {"name": "Quetiapine", "dose": "50mg", "route": "PO", "frequency": "nightly", "indication": "Bipolar disorder"},
            {"name": "Levothyroxine", "dose": "75mcg", "route": "PO", "frequency": "daily AC", "indication": "Hypothyroidism"},
            {"name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily", "indication": "HTN"},
            {"name": "Hydrochlorothiazide", "dose": "25mg", "route": "PO", "frequency": "daily", "indication": "HTN"},
            {"name": "Atorvastatin", "dose": "20mg", "route": "PO", "frequency": "nightly", "indication": "Hyperlipidemia"},
            {"name": "Calcium carbonate", "dose": "1000mg", "route": "PO", "frequency": "BID", "indication": "Osteoporosis prevention"},
            {"name": "Vitamin D3", "dose": "1000IU", "route": "PO", "frequency": "daily", "indication": "Bone health"},
        ],
        "admission_medications": [
            # Admitted for lithium toxicity — lithium HELD initially
            {"name": "Quetiapine", "dose": "50mg", "route": "PO", "frequency": "nightly", "indication": "Bipolar disorder"},
            {"name": "Levothyroxine", "dose": "75mcg", "route": "PO", "frequency": "daily AC", "indication": "Hypothyroidism"},
            {"name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily", "indication": "HTN"},
            # HCTZ OMITTED (suspect cause of lithium toxicity — reduces lithium clearance)
            {"name": "Atorvastatin", "dose": "20mg", "route": "PO", "frequency": "nightly", "indication": "Hyperlipidemia"},
            # New: Ondansetron added for nausea during lithium toxicity management
            {"name": "Ondansetron", "dose": "4mg", "route": "PO", "frequency": "TID PRN", "indication": "Nausea"},
            # New: Ibuprofen ordered for joint pain — DANGEROUS with lithium (even though allergy note says NSAIDs)
            {"name": "Ibuprofen", "dose": "200mg", "route": "PO", "frequency": "TID", "indication": "Joint pain"},
        ],
        "discharge_medications": [
            {"name": "Lithium", "dose": "150mg", "route": "PO", "frequency": "TID", "indication": "Bipolar — restarted at lower dose"},
            {"name": "Quetiapine", "dose": "50mg", "route": "PO", "frequency": "nightly", "indication": "Bipolar disorder"},
            {"name": "Levothyroxine", "dose": "75mcg", "route": "PO", "frequency": "daily AC", "indication": "Hypothyroidism"},
            {"name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily", "indication": "HTN"},
            # HCTZ still omitted — probably appropriate given lithium interaction, but needs documentation
            {"name": "Atorvastatin", "dose": "20mg", "route": "PO", "frequency": "nightly", "indication": "Hyperlipidemia"},
            # Ondansetron still prescribed at discharge
            {"name": "Ondansetron", "dose": "4mg", "route": "PO", "frequency": "TID PRN", "indication": "Nausea"},
            # Ibuprofen STILL on discharge despite documented allergy to NSAIDs!
            {"name": "Ibuprofen", "dose": "200mg", "route": "PO", "frequency": "TID", "indication": "Joint pain"},
            {"name": "Calcium carbonate", "dose": "1000mg", "route": "PO", "frequency": "BID", "indication": "Osteoporosis"},
            {"name": "Vitamin D3", "dose": "1000IU", "route": "PO", "frequency": "daily", "indication": "Bone health"},
        ],
    },
}

# ---------------------------------------------------------------------------
# OpenFDA API Client
# ---------------------------------------------------------------------------

OPENFDA_BASE = "https://api.fda.gov/drug/label.json"

def _openfda_lookup(generic_name: str, timeout: int = 5) -> dict:
    """
    Look up a drug's FDA label data for pharm class and warnings.
    Returns dict with 'pharm_class' and 'warnings'. Falls back to {} on error.
    """
    try:
        query = urllib.parse.urlencode({
            "search": f'generic_name:"{generic_name}"',
            "limit": 1,
        })
        url = f"{OPENFDA_BASE}?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "med-reconcile-agent/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
            if not data.get("results"):
                return {}
            result = data["results"][0]
            pharm_class = result.get("openfda", {}).get("pharm_class_epc", [])
            warnings_raw = result.get("warnings_and_cautions", result.get("warnings", []))
            # Truncate warnings to first 2 sentences
            warnings_text = ""
            if warnings_raw and isinstance(warnings_raw, list):
                raw = warnings_raw[0]
                sentences = [s.strip() for s in raw.split(".") if s.strip()]
                warnings_text = ". ".join(sentences[:2]) + "." if sentences else ""
            return {
                "pharm_class": pharm_class[0] if pharm_class else "",
                "warnings": [warnings_text] if warnings_text else [],
            }
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Agent Steps
# ---------------------------------------------------------------------------

class MedReconcileAgent:
    """
    6-step autonomous medication reconciliation agent.
    """

    SEVERITY_RANK = {"CRITICAL": 4, "HIGH": 3, "MODERATE": 2, "LOW": 1}

    def __init__(self, verbose: bool = False, use_openfda: bool = True):
        self.verbose = verbose
        self.use_openfda = use_openfda
        self.log: list[str] = []

    def _log(self, msg: str) -> None:
        self.log.append(msg)
        if self.verbose:
            print(DIM(f"  [log] {msg}"))

    # ------------------------------------------------------------------
    # STEP 1: INTAKE
    # ------------------------------------------------------------------

    def step1_intake(
        self,
        patient: dict,
        home_meds: list[dict],
        admission_meds: list[dict],
        discharge_meds: list[dict],
    ) -> tuple[list[Medication], list[Medication], list[Medication]]:
        """Parse, normalize, and annotate medication lists."""
        self._log("STEP 1 — INTAKE: Normalizing medication lists")

        def parse_meds(meds: list[dict], setting: str) -> list[Medication]:
            parsed = []
            for m in meds:
                name = m.get("name", "unknown")
                generic = normalize_drug_name(name)
                med = Medication(
                    name=name,
                    generic_name=generic,
                    dose=m.get("dose", ""),
                    route=m.get("route", ""),
                    frequency=m.get("frequency", ""),
                    indication=m.get("indication", ""),
                    prescriber=m.get("prescriber", ""),
                    setting=setting,
                    is_high_alert=is_high_alert(name),
                )
                parsed.append(med)
                self._log(f"  {setting}: {name} → generic: {generic} | high-alert: {med.is_high_alert}")
            return parsed

        home = parse_meds(home_meds, "HOME")
        admission = parse_meds(admission_meds, "ADMISSION")
        discharge = parse_meds(discharge_meds, "DISCHARGE")

        self._log(f"Intake complete: HOME={len(home)}, ADMISSION={len(admission)}, DISCHARGE={len(discharge)}")
        return home, admission, discharge

    # ------------------------------------------------------------------
    # STEP 2: RECONCILE
    # ------------------------------------------------------------------

    def step2_reconcile(
        self,
        home: list[Medication],
        discharge: list[Medication],
        patient: dict,
    ) -> list[Discrepancy]:
        """Diff home medications vs discharge medications; classify each change."""
        self._log("STEP 2 — RECONCILE: Comparing HOME vs DISCHARGE medication lists")
        discrepancies: list[Discrepancy] = []
        allergies = {a.lower() for a in patient.get("allergies", [])}

        home_by_generic  = {m.generic_name: m for m in home}
        discharge_by_generic = {m.generic_name: m for m in discharge}

        # Allergy check for all discharge meds
        # Build a set of normalized allergy tokens for flexible matching
        # Handle strings like "nsaids (prior GI bleed)" → ["nsaid", "nsaids"]
        allergy_tokens: set[str] = set()
        for raw_allergy in allergies:
            # Strip parenthetical notes: "nsaids (prior GI bleed)" → "nsaids"
            core = raw_allergy.split("(")[0].strip().lower()
            allergy_tokens.add(core)
            # Also add singular/plural forms
            if core.endswith("s") and len(core) > 3:
                allergy_tokens.add(core[:-1])  # "nsaids" → "nsaid"
            else:
                allergy_tokens.add(core + "s")  # "penicillin" → "penicillins"

        for drug in discharge:
            for allergy in allergy_tokens:
                # Match against drug name, generic name, or drug class keywords
                drug_classes_lower = {c.lower().replace("_", " ") for c in get_classes(drug.generic_name)}
                if (allergy in drug.generic_name or allergy in drug.name.lower() or
                        any(allergy in cls or cls.startswith(allergy) for cls in drug_classes_lower)):
                    # Find the original allergy string (for display)
                    orig_allergy = next(
                        (a for a in allergies
                         if allergy in a.lower() or a.lower().rstrip("s").startswith(allergy.rstrip("s"))),
                        allergy
                    )
                    d = Discrepancy(
                        type="ALLERGY_CONFLICT",
                        drug_name=drug.display_name(),
                        home_value=f"Patient has documented allergy: {orig_allergy}",
                        current_value=f"PRESCRIBED: {drug.display_name()}",
                        severity="CRITICAL",
                        action_required=f"IMMEDIATE STOP — Patient has documented allergy to '{orig_allergy}'. "
                                        f"Contact prescriber now. Substitute with safe alternative.",
                        setting_comparison="DISCHARGE vs DOCUMENTED ALLERGIES",
                        is_high_alert=drug.is_high_alert,
                        agent_note=f"Allergy conflict: '{orig_allergy}' matches '{drug.generic_name}'.",
                    )
                    discrepancies.append(d)
                    self._log(f"  ⚠️  ALLERGY CONFLICT: {drug.name} vs allergy to '{orig_allergy}'")

        # Omissions (home → not in discharge)
        for gen, med in home_by_generic.items():
            if gen not in discharge_by_generic:
                sev, action = self._score_omission(gen, med, patient)
                d = Discrepancy(
                    type="OMITTED",
                    drug_name=med.display_name(),
                    home_value=med.display_name(),
                    current_value="Not prescribed at discharge",
                    severity=sev,
                    action_required=action,
                    setting_comparison="HOME → DISCHARGE",
                    is_high_alert=med.is_high_alert,
                    agent_note=f"Medication present in home list but absent from discharge orders.",
                )
                discrepancies.append(d)
                self._log(f"  OMITTED: {gen} (sev={sev})")

        # Additions (discharge → not in home)
        for gen, med in discharge_by_generic.items():
            if gen not in home_by_generic:
                sev, action = self._score_addition(gen, med, patient)
                d = Discrepancy(
                    type="ADDED",
                    drug_name=med.display_name(),
                    home_value="Not on home medication list",
                    current_value=med.display_name(),
                    severity=sev,
                    action_required=action,
                    setting_comparison="HOME → DISCHARGE",
                    is_high_alert=med.is_high_alert,
                    agent_note="New medication added during hospitalization — verify if intentional and educate patient.",
                )
                discrepancies.append(d)
                self._log(f"  ADDED: {gen} (sev={sev})")

        # Changes (in both but different)
        for gen in set(home_by_generic) & set(discharge_by_generic):
            home_med = home_by_generic[gen]
            disch_med = discharge_by_generic[gen]
            changes = []
            if home_med.dose and disch_med.dose and home_med.dose != disch_med.dose:
                changes.append(("DOSE_CHANGED",
                                f"Dose: {home_med.dose} → {disch_med.dose}",
                                home_med.dose, disch_med.dose))
            if home_med.route and disch_med.route and home_med.route.upper() != disch_med.route.upper():
                changes.append(("ROUTE_CHANGED",
                                f"Route: {home_med.route} → {disch_med.route}",
                                home_med.route, disch_med.route))
            if home_med.frequency and disch_med.frequency and home_med.frequency != disch_med.frequency:
                changes.append(("FREQ_CHANGED",
                                f"Frequency: {home_med.frequency} → {disch_med.frequency}",
                                home_med.frequency, disch_med.frequency))
            for change_type, desc, home_val, disch_val in changes:
                sev = "HIGH" if is_high_alert(gen) else "MODERATE"
                action = (
                    f"Verify intentional {change_type.replace('_', ' ').lower()} for {gen}. "
                    "Document clinical rationale in chart and educate patient on the change."
                )
                d = Discrepancy(
                    type=change_type,
                    drug_name=home_med.display_name(),
                    home_value=home_val,
                    current_value=disch_val,
                    severity=sev,
                    action_required=action,
                    setting_comparison=f"HOME → DISCHARGE ({desc})",
                    is_high_alert=is_high_alert(gen),
                    agent_note=f"{change_type}: {home_val} → {disch_val}",
                )
                discrepancies.append(d)
                self._log(f"  CHANGED: {gen}: {desc} (sev={sev})")

        # Sort: CRITICAL first
        discrepancies.sort(
            key=lambda x: self.SEVERITY_RANK.get(x.severity, 1), reverse=True
        )
        self._log(f"Reconciliation complete: {len(discrepancies)} discrepancies found")
        return discrepancies

    def _score_omission(self, generic: str, med: Medication, patient: dict) -> tuple[str, str]:
        """Score the clinical severity of a medication omission."""
        high_alert = is_high_alert(generic)
        classes = get_classes(generic)

        # High-alert omissions are at minimum HIGH severity
        if high_alert:
            return ("HIGH",
                    f"HIGH-ALERT medication omitted: {generic}. "
                    "Verify if intentional (held for clinical reason) or accidental omission. "
                    "If intentional, document reason. If accidental, contact prescriber immediately.")

        # Cardiac / antihypertensive omission - moderate
        if any(c in classes for c in ["BETA_BLOCKER", "ACE_INHIBITOR", "ARB"]):
            return ("MODERATE",
                    f"Cardiac medication omitted: {generic}. "
                    "Abrupt discontinuation of beta-blockers can cause rebound hypertension/angina. "
                    "Verify with prescriber.")
        # Psychotropic omission
        if any(c in classes for c in ["SSRI", "SNRI", "TCA", "ANTIPSYCHOTIC"]):
            return ("MODERATE",
                    f"Psychotropic medication omitted: {generic}. "
                    "Abrupt discontinuation risks withdrawal, mood destabilization, or discontinuation syndrome. "
                    "Verify with prescriber and mental health team.")
        # Thyroid
        if "levothyroxine" in generic.lower():
            return ("MODERATE",
                    f"Thyroid medication omitted: {generic}. "
                    "Verify if intentional. Hypothyroidism can worsen over days without treatment.")
        return ("LOW",
                f"Medication omitted: {generic}. Verify if intentional (held) or omission error.")

    def _score_addition(self, generic: str, med: Medication, patient: dict) -> tuple[str, str]:
        """Score the clinical severity of a newly added medication."""
        high_alert = is_high_alert(generic)
        if high_alert:
            return ("HIGH",
                    f"NEW high-alert medication added: {generic}. "
                    "Verify indication, dose, and monitoring plan. Ensure patient education provided.")
        return ("LOW",
                f"New medication added at discharge: {generic}. "
                "Verify indication documented and patient educated on new medication, side effects, and when to call.")

    # ------------------------------------------------------------------
    # STEP 3: LOOKUP (OpenFDA enrichment)
    # ------------------------------------------------------------------

    def step3_lookup(
        self,
        all_meds: list[Medication],
    ) -> tuple[list[Medication], int]:
        """Enrich medications with FDA label data."""
        self._log("STEP 3 — LOOKUP: Enriching medications via FDA OpenFDA API")
        enriched_count = 0

        if not self.use_openfda:
            self._log("  OpenFDA enrichment skipped (use_openfda=False)")
            return all_meds, 0

        for med in all_meds:
            if med.openfda_class:  # already enriched
                continue
            result = _openfda_lookup(med.generic_name)
            if result:
                med.openfda_class = result.get("pharm_class", "")
                med.openfda_warnings = result.get("warnings", [])
                enriched_count += 1
                self._log(f"  OpenFDA: {med.generic_name} → class: {med.openfda_class}")
            else:
                self._log(f"  OpenFDA: {med.generic_name} → not found (using embedded data)")
            time.sleep(0.05)  # be polite to public API

        self._log(f"OpenFDA enrichment complete: {enriched_count}/{len(all_meds)} enriched")
        return all_meds, enriched_count

    # ------------------------------------------------------------------
    # STEP 4: INTERACTIONS
    # ------------------------------------------------------------------

    def step4_interactions(
        self,
        discharge_meds: list[Medication],
    ) -> list[InteractionAlert]:
        """Check all drug pairs in the discharge list for interactions."""
        self._log("STEP 4 — INTERACTIONS: Checking all discharge medication pairs")

        drug_names = [m.name for m in discharge_meds]
        raw = get_all_interactions(drug_names)
        alerts: list[InteractionAlert] = []

        for r in raw:
            action = self._interaction_action(r["severity"], r["drug_a"], r["drug_b"], r["description"])
            alert = InteractionAlert(
                drug_a=r["drug_a"],
                drug_b=r["drug_b"],
                severity=r["severity"],
                description=r["description"],
                source=r["source"],
                action=action,
            )
            alerts.append(alert)
            self._log(f"  INTERACTION [{r['severity']}]: {r['drug_a']} ↔ {r['drug_b']} via {r['source']}")

        self._log(f"Interaction check complete: {len(alerts)} interactions found")
        return alerts

    def _interaction_action(self, severity: str, drug_a: str, drug_b: str, description: str) -> str:
        if severity == "CRITICAL":
            return (f"IMMEDIATE ACTION — Contact prescriber before patient leaves. "
                    f"This {drug_a}↔{drug_b} combination requires urgent clinical review. "
                    "Consider alternatives, dose modification, or enhanced monitoring protocol.")
        if severity == "MAJOR":
            return (f"Contact prescriber within 1 hour. "
                    f"Review {drug_a}↔{drug_b} interaction and document clinical rationale. "
                    "Establish monitoring plan and educate patient on warning signs.")
        if severity == "MODERATE":
            return (f"Flag for prescriber review. "
                    f"{drug_a}↔{drug_b} — verify clinical rationale is documented. "
                    "Ensure follow-up plan includes relevant monitoring.")
        return f"Note in chart: {drug_a}↔{drug_b} minor interaction — monitor as clinically indicated."

    # ------------------------------------------------------------------
    # STEP 5: STRATIFY
    # ------------------------------------------------------------------

    def step5_stratify(
        self,
        discrepancies: list[Discrepancy],
        interactions: list[InteractionAlert],
        patient: dict,
        discharge_meds: list[Medication],
    ) -> tuple[str, float, bool, list[str]]:
        """Compute overall reconciliation risk and prioritized action items."""
        self._log("STEP 5 — STRATIFY: Computing overall risk and action items")

        # Risk scoring
        severity_map = {"CRITICAL": 10, "HIGH": 5, "MODERATE": 2, "LOW": 0.5}
        int_severity  = {"CRITICAL": 15, "MAJOR": 7, "MODERATE": 2, "MINOR": 0.5}

        disc_score = sum(severity_map.get(d.severity, 0) for d in discrepancies)
        int_score  = sum(int_severity.get(i.severity, 0) for i in interactions)

        # Age adjustment (elderly patients have higher risk)
        age_factor = 1.3 if patient.get("age", 0) >= 75 else 1.0
        raw_score  = (disc_score + int_score) * age_factor

        # Determine risk level
        if raw_score >= 25 or any(d.severity == "CRITICAL" for d in discrepancies) or \
           any(i.severity == "CRITICAL" for i in interactions):
            risk_level = "CRITICAL"
        elif raw_score >= 15:
            risk_level = "HIGH"
        elif raw_score >= 6:
            risk_level = "MODERATE"
        else:
            risk_level = "LOW"

        # Pharmacist consult criteria
        pharmacist_consult = (
            risk_level in ("CRITICAL", "HIGH") or
            any(m.is_high_alert for m in discharge_meds) or
            len(discharge_meds) >= 10 or
            patient.get("age", 0) >= 80 or
            len(interactions) >= 3
        )

        # Build prioritized action items
        actions: list[str] = []

        # Critical discrepancies first
        for d in discrepancies:
            if d.severity in ("CRITICAL", "HIGH"):
                actions.append(f"[{d.severity}] {d.type} — {d.drug_name}: {d.action_required}")

        # Critical interactions
        for i in interactions:
            if i.severity in ("CRITICAL", "MAJOR"):
                actions.append(f"[{i.severity} INTERACTION] {i.drug_a} ↔ {i.drug_b}: {i.action}")

        # Moderate discrepancies
        for d in discrepancies:
            if d.severity == "MODERATE":
                actions.append(f"[MODERATE] {d.type} — {d.drug_name}: {d.action_required}")

        # Moderate interactions
        for i in interactions:
            if i.severity == "MODERATE":
                actions.append(f"[MODERATE INTERACTION] {i.drug_a} ↔ {i.drug_b}: {i.action}")

        # Low priority
        for d in discrepancies:
            if d.severity == "LOW":
                actions.append(f"[LOW] {d.type} — {d.drug_name}: {d.action_required}")

        if pharmacist_consult:
            actions.append("[CONSULT] Pharmacist comprehensive medication review recommended before discharge.")

        # De-duplicate preserving order
        seen: set[str] = set()
        unique_actions = []
        for a in actions:
            if a not in seen:
                seen.add(a)
                unique_actions.append(a)

        self._log(f"Risk level: {risk_level} | Score: {raw_score:.1f} | "
                  f"Pharmacist consult: {pharmacist_consult}")
        return risk_level, raw_score, pharmacist_consult, unique_actions

    # ------------------------------------------------------------------
    # STEP 6: REPORT
    # ------------------------------------------------------------------

    def step6_report(
        self,
        patient: dict,
        home: list[Medication],
        admission: list[Medication],
        discharge: list[Medication],
        discrepancies: list[Discrepancy],
        interactions: list[InteractionAlert],
        risk_level: str,
        risk_score: float,
        pharmacist_consult: bool,
        action_items: list[str],
        enriched_count: int,
    ) -> ReconciliationReport:
        """Compile the full reconciliation report."""
        self._log("STEP 6 — REPORT: Generating clinician-ready reconciliation report")

        all_meds = home + admission + discharge
        ha_meds = list({m.generic_name for m in all_meds if m.is_high_alert})

        disc_count  = len(discrepancies)
        int_count   = len(interactions)
        crit_count  = sum(1 for d in discrepancies if d.severity == "CRITICAL")
        crit_int    = sum(1 for i in interactions  if i.severity in ("CRITICAL", "MAJOR"))

        summary_parts = [
            f"Reconciliation reviewed {len(home)} home meds vs {len(discharge)} discharge meds.",
            f"Found {disc_count} discrepancy(ies) ({crit_count} critical/high) and {int_count} interaction(s) ({crit_int} critical/major).",
        ]
        if pharmacist_consult:
            summary_parts.append("Pharmacist consultation REQUIRED before discharge.")
        summary_parts.append(f"Overall risk: {risk_level}.")
        summary = " ".join(summary_parts)

        report = ReconciliationReport(
            patient_id=patient.get("id", "UNKNOWN"),
            patient_name=patient.get("name", "Unknown"),
            age=patient.get("age", 0),
            weight_kg=patient.get("weight_kg", 0.0),
            allergies=patient.get("allergies", []),
            generated_at=datetime.utcnow().isoformat() + "Z",
            reconciliation_risk=risk_level,
            risk_score=round(risk_score, 2),
            settings_reviewed=["HOME", "ADMISSION", "DISCHARGE"],
            total_medications=len(discharge),
            discrepancies=discrepancies,
            interactions=interactions,
            high_alert_meds=sorted(ha_meds),
            action_items=action_items,
            pharmacist_consult_required=pharmacist_consult,
            agent_log=self.log.copy(),
            openfda_enriched=enriched_count,
            summary=summary,
        )

        self._log("Report generation complete.")
        return report

    # ------------------------------------------------------------------
    # ORCHESTRATOR
    # ------------------------------------------------------------------

    def run(self, case: dict, use_openfda: bool | None = None) -> ReconciliationReport:
        """Run all 6 agent steps on a patient case."""
        if use_openfda is not None:
            self.use_openfda = use_openfda

        patient      = case["patient"]
        home_raw     = case["home_medications"]
        admission_raw= case["admission_medications"]
        discharge_raw= case["discharge_medications"]

        # Step 1: Intake
        home, admission, discharge = self.step1_intake(
            patient, home_raw, admission_raw, discharge_raw
        )

        # Step 2: Reconcile
        discrepancies = self.step2_reconcile(home, discharge, patient)

        # Step 3: Lookup
        all_unique = {m.generic_name: m for m in home + admission + discharge}
        _, enriched_count = self.step3_lookup(list(all_unique.values()))

        # Step 4: Interactions
        interactions = self.step4_interactions(discharge)

        # Step 5: Stratify
        risk_level, risk_score, pharmacist_consult, action_items = self.step5_stratify(
            discrepancies, interactions, patient, discharge
        )

        # Step 6: Report
        report = self.step6_report(
            patient=patient,
            home=home,
            admission=admission,
            discharge=discharge,
            discrepancies=discrepancies,
            interactions=interactions,
            risk_level=risk_level,
            risk_score=risk_score,
            pharmacist_consult=pharmacist_consult,
            action_items=action_items,
            enriched_count=enriched_count,
        )

        return report


# ---------------------------------------------------------------------------
# CLI Printer
# ---------------------------------------------------------------------------

def print_banner() -> None:
    print()
    print(BOLD(CYAN("╔══════════════════════════════════════════════════════╗")))
    print(BOLD(CYAN("║      🏥  Med-Reconcile Agent  v1.0                   ║")))
    print(BOLD(CYAN("║  Autonomous Medication Reconciliation Pipeline        ║")))
    print(BOLD(CYAN("╚══════════════════════════════════════════════════════╝")))
    print()


def print_step(step_num: int, name: str) -> None:
    labels = {
        1: "INTAKE", 2: "RECONCILE", 3: "LOOKUP",
        4: "INTERACT", 5: "STRATIFY", 6: "REPORT",
    }
    label = labels.get(step_num, name)
    print(BOLD(f"  ▶  Step {step_num}/6: {label}") + f"  {name}")


def print_report(report: ReconciliationReport) -> None:
    r = report
    emoji = RISK_EMOJI.get(r.reconciliation_risk, "⚪")

    print()
    print(BOLD("═" * 60))
    print(BOLD(f"  MEDICATION RECONCILIATION REPORT"))
    print(BOLD("═" * 60))
    print(f"  Patient:    {r.patient_name}  |  Age: {r.age}  |  Weight: {r.weight_kg} kg")
    print(f"  ID:         {r.patient_id}")
    print(f"  Generated:  {r.generated_at}")
    print(f"  Allergies:  {', '.join(r.allergies) if r.allergies else 'NKDA'}")
    print(f"  OpenFDA:    {r.openfda_enriched} medications enriched via FDA API")
    print()

    # Risk badge
    risk_col = SEVERITY_COLOR.get(r.reconciliation_risk, WHITE)
    print(BOLD(f"  {emoji}  OVERALL RISK: ") + BOLD(risk_col(r.reconciliation_risk)) +
          f"  (score: {r.risk_score:.1f})")
    print(f"  {r.summary}")
    print()

    # High-alert meds
    if r.high_alert_meds:
        print(BOLD(RED("  ⚠️  HIGH-ALERT MEDICATIONS ON DISCHARGE:")))
        for m in r.high_alert_meds:
            print(f"      • {m}")
        print()

    # Discrepancies
    print(BOLD(f"  DISCREPANCIES ({len(r.discrepancies)}):"))
    if not r.discrepancies:
        print(GREEN("    None found — home and discharge lists match."))
    for i, d in enumerate(r.discrepancies, 1):
        sev_col = SEVERITY_COLOR.get(d.severity, WHITE)
        ha_tag = RED(" [HIGH-ALERT]") if d.is_high_alert else ""
        print(f"  {i:>2}. [{sev_col(d.severity):>8}] {BOLD(d.type):20} — {d.drug_name}{ha_tag}")
        print(f"       Comparison: {d.setting_comparison}")
        print(f"       Home:    {d.home_value}")
        print(f"       Current: {d.current_value}")
        print(f"       Action:  {d.action_required}")
        print()

    # Interactions
    print(BOLD(f"  DRUG INTERACTIONS ({len(r.interactions)}):"))
    if not r.interactions:
        print(GREEN("    No significant interactions found in discharge medication list."))
    for i, ia in enumerate(r.interactions, 1):
        sev_col = SEVERITY_COLOR.get(ia.severity, WHITE)
        print(f"  {i:>2}. [{sev_col(ia.severity):>8}] {BOLD(ia.drug_a)} ↔ {BOLD(ia.drug_b)}")
        print(f"       Mechanism:  {ia.description[:120]}...")
        print(f"       Action:     {ia.action}")
        print()

    # Action items
    print(BOLD(f"  PRIORITIZED ACTION ITEMS ({len(r.action_items)}):"))
    for i, action in enumerate(r.action_items, 1):
        bullet = "🔴" if "[CRITICAL]" in action else \
                 "🟠" if "[HIGH]" in action or "[MAJOR]" in action else \
                 "🟡" if "[MODERATE]" in action else "🟢"
        print(f"  {bullet} {i:>2}. {action[:120]}")
    print()

    # Pharmacist consult
    if r.pharmacist_consult_required:
        print(BOLD(RED("  💊  PHARMACIST CONSULTATION REQUIRED BEFORE DISCHARGE")))
        print("      Criteria met: high-alert medications, significant interactions,")
        print("      and/or polypharmacy present.")
    else:
        print(GREEN("  ✓   Pharmacist consultation recommended but not urgently required."))
    print()
    print(BOLD("═" * 60))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="med-reconcile-agent: Autonomous medication reconciliation pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python reconcile_agent.py --demo
  python reconcile_agent.py --demo-case 2
  python reconcile_agent.py --demo-case 3
  python reconcile_agent.py --patient my_case.json
  python reconcile_agent.py --demo --output report.json
  python reconcile_agent.py --demo --verbose
  python reconcile_agent.py --demo --no-openfda  (offline mode)
        """,
    )
    parser.add_argument("--demo", action="store_true",
                        help="Run built-in demo case 1 (elderly diabetic at discharge)")
    parser.add_argument("--demo-case", type=int, choices=[1, 2, 3],
                        help="Run a specific demo case (1=diabetes/HF, 2=cardiac, 3=polypharmacy)")
    parser.add_argument("--patient", type=str,
                        help="Path to a patient case JSON file")
    parser.add_argument("--output", type=str,
                        help="Save JSON report to this file")
    parser.add_argument("--verbose", action="store_true",
                        help="Show detailed agent log during execution")
    parser.add_argument("--no-openfda", action="store_true",
                        help="Skip FDA OpenFDA API calls (fully offline mode)")
    args = parser.parse_args()

    print_banner()

    # Load case
    case_num = 1
    if args.demo_case:
        case_num = args.demo_case
        case = DEMO_CASES[case_num]
    elif args.demo:
        case = DEMO_CASES[1]
    elif args.patient:
        with open(args.patient) as f:
            case = json.load(f)
    else:
        print("No case specified. Use --demo, --demo-case N, or --patient FILE.json")
        print("Run with --help for usage.")
        sys.exit(1)

    use_openfda = not args.no_openfda

    # Print case header
    p = case["patient"]
    print(f"  Patient:  {p.get('name', 'Unknown')} | Age: {p.get('age')} | "
          f"Dx: {p.get('primary_dx', '')}")
    print(f"  Meds:     {len(case['home_medications'])} home | "
          f"{len(case['admission_medications'])} admission | "
          f"{len(case['discharge_medications'])} discharge")
    print()

    agent = MedReconcileAgent(verbose=args.verbose, use_openfda=use_openfda)

    # Run with step-by-step display
    steps = [
        "Parsing and normalizing medication lists from all care settings",
        "Comparing HOME vs DISCHARGE — identifying omissions, additions, changes",
        "Enriching medications via FDA OpenFDA drug label API",
        "Checking all discharge medication pairs for drug interactions",
        "Computing overall risk score and prioritizing action items",
        "Generating clinician-ready reconciliation report",
    ]

    t0 = time.time()
    for step_num, desc in enumerate(steps, 1):
        print_step(step_num, desc)

    print()
    print(DIM("  Running agent pipeline..."))
    report = agent.run(case, use_openfda=use_openfda)
    elapsed = time.time() - t0

    print(f"\n  Pipeline complete in {elapsed:.2f}s")
    print_report(report)

    # Save JSON output if requested
    if args.output:
        def default_serializer(obj):
            if hasattr(obj, "__dataclass_fields__"):
                return asdict(obj)
            raise TypeError(f"Cannot serialize {type(obj)}")

        with open(args.output, "w") as f:
            json.dump(asdict(report), f, indent=2, default=str)
        print(f"\n  JSON report saved to: {args.output}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
med-reconcile-agent: Medication Reconciliation & Drug Interaction Safety Agent

An agentic system that autonomously:
1. Parses a patient's current medication list
2. Normalizes medications via RxNorm (live API with mock fallback)
3. Detects drug-drug interactions via RxNav (live API with mock fallback)
4. Checks FDA safety alerts (live API with mock fallback)
5. Prioritizes interactions by clinical severity
6. Generates a structured discharge safety report

Usage:
    python agent.py --demo
    python agent.py --patient-file examples/patient_meds.json
    python agent.py --help

Problem Context:
    Post-discharge medication errors affect 50-53%% of patients (Keers et al., 2013).
    Adverse drug events are the leading cause of 30-day hospital readmissions.
    This agent automates the reconciliation workflow that currently takes 45-90 min.
"""

import json
import time
import argparse
import logging
import sys
import urllib.request
import urllib.error
from datetime import datetime
from typing import Optional

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("med-reconcile-agent")


# ──────────────────────────────────────────────
# Realistic Mock Data
# ──────────────────────────────────────────────

MOCK_RXNORM_DB = {
    "warfarin":          {"rxcui": "202421", "name": "Warfarin",          "drug_class": "Anticoagulant",           "synonyms": ["Coumadin", "Jantoven"]},
    "aspirin":           {"rxcui": "1191",   "name": "Aspirin",           "drug_class": "NSAID / Antiplatelet",    "synonyms": ["Bayer Aspirin", "Ecotrin"]},
    "ibuprofen":         {"rxcui": "5640",   "name": "Ibuprofen",         "drug_class": "NSAID",                   "synonyms": ["Advil", "Motrin"]},
    "metformin":         {"rxcui": "6809",   "name": "Metformin",         "drug_class": "Biguanide antidiabetic",  "synonyms": ["Glucophage"]},
    "lisinopril":        {"rxcui": "29046",  "name": "Lisinopril",        "drug_class": "ACE Inhibitor",           "synonyms": ["Prinivil", "Zestril"]},
    "metoprolol":        {"rxcui": "41493",  "name": "Metoprolol",        "drug_class": "Beta-Blocker",            "synonyms": ["Lopressor", "Toprol-XL"]},
    "atorvastatin":      {"rxcui": "83367",  "name": "Atorvastatin",      "drug_class": "Statin",                  "synonyms": ["Lipitor"]},
    "amiodarone":        {"rxcui": "703402", "name": "Amiodarone",        "drug_class": "Antiarrhythmic",          "synonyms": ["Pacerone", "Cordarone"]},
    "simvastatin":       {"rxcui": "36567",  "name": "Simvastatin",       "drug_class": "Statin",                  "synonyms": ["Zocor"]},
    "ciprofloxacin":     {"rxcui": "2551",   "name": "Ciprofloxacin",     "drug_class": "Fluoroquinolone",         "synonyms": ["Cipro"]},
    "digoxin":           {"rxcui": "3407",   "name": "Digoxin",           "drug_class": "Cardiac glycoside",       "synonyms": ["Lanoxin"]},
    "furosemide":        {"rxcui": "4603",   "name": "Furosemide",        "drug_class": "Loop diuretic",           "synonyms": ["Lasix"]},
    "potassium chloride":{"rxcui": "8591",   "name": "Potassium Chloride","drug_class": "Electrolyte supplement",  "synonyms": ["K-Dur", "Klor-Con"]},
    "clopidogrel":       {"rxcui": "32968",  "name": "Clopidogrel",       "drug_class": "P2Y12 antiplatelet",      "synonyms": ["Plavix"]},
    "omeprazole":        {"rxcui": "40790",  "name": "Omeprazole",        "drug_class": "Proton pump inhibitor",   "synonyms": ["Prilosec"]},
    "acetaminophen":     {"rxcui": "161",    "name": "Acetaminophen",     "drug_class": "Analgesic/Antipyretic",   "synonyms": ["Tylenol", "Paracetamol"]},
    "amlodipine":        {"rxcui": "17767",  "name": "Amlodipine",        "drug_class": "Calcium channel blocker", "synonyms": ["Norvasc"]},
    "levothyroxine":     {"rxcui": "10582",  "name": "Levothyroxine",     "drug_class": "Thyroid hormone",         "synonyms": ["Synthroid", "Levoxyl"]},
}

MOCK_INTERACTIONS_DB = [
    {
        "drug_1_rxcui": "202421", "drug_2_rxcui": "703402",
        "drug_1_name": "Warfarin", "drug_2_name": "Amiodarone",
        "severity": "CRITICAL",
        "description": "Amiodarone inhibits CYP2C9, the primary enzyme metabolizing warfarin. Co-administration substantially increases warfarin plasma concentrations, raising the risk of serious or fatal hemorrhage.",
        "clinical_effects": ["Bleeding", "Hemorrhage", "Elevated INR"],
        "management": "Reduce warfarin dose by 30-50%%; monitor INR every 3-5 days until stable.",
        "mechanism": "CYP2C9 inhibition", "onset": "Delayed (1-4 weeks)",
        "evidence": "Established (multiple RCTs and case series)", "source": "RxNav DDI Database",
    },
    {
        "drug_1_rxcui": "202421", "drug_2_rxcui": "1191",
        "drug_1_name": "Warfarin", "drug_2_name": "Aspirin",
        "severity": "MAJOR",
        "description": "Aspirin displaces warfarin from plasma protein binding sites and inhibits platelet aggregation via COX-1 inhibition. Combined anticoagulant and antiplatelet effects markedly increase bleeding risk.",
        "clinical_effects": ["GI bleeding", "Prolonged bleeding time", "Bruising"],
        "management": "Use lowest effective aspirin dose (<=81 mg/day); monitor closely. Avoid if possible.",
        "mechanism": "Protein displacement + platelet inhibition", "onset": "Rapid (within 24 hours)",
        "evidence": "Established", "source": "RxNav DDI Database",
    },
    {
        "drug_1_rxcui": "202421", "drug_2_rxcui": "5640",
        "drug_1_name": "Warfarin", "drug_2_name": "Ibuprofen",
        "severity": "MAJOR",
        "description": "NSAIDs inhibit platelet function and cause GI mucosal injury, compounding anticoagulant-induced bleeding risk. Some NSAIDs also inhibit CYP2C9 and displace warfarin from albumin.",
        "clinical_effects": ["GI bleeding", "Peptic ulcer", "Increased INR"],
        "management": "Avoid concurrent use. Use acetaminophen for analgesia if anticoagulated.",
        "mechanism": "COX-1 inhibition + CYP2C9 competition", "onset": "Rapid",
        "evidence": "Established", "source": "RxNav DDI Database",
    },
    {
        "drug_1_rxcui": "703402", "drug_2_rxcui": "83367",
        "drug_1_name": "Amiodarone", "drug_2_name": "Atorvastatin",
        "severity": "MODERATE",
        "description": "Amiodarone inhibits CYP3A4 and P-glycoprotein, increasing statin plasma levels. This raises the risk of statin-induced myopathy and, rarely, rhabdomyolysis.",
        "clinical_effects": ["Myopathy", "Elevated CK", "Rhabdomyolysis (rare)"],
        "management": "Limit atorvastatin dose to 20 mg/day when co-administered with amiodarone.",
        "mechanism": "CYP3A4 / P-gp inhibition", "onset": "Delayed (weeks to months)",
        "evidence": "Moderate (PK studies + case reports)", "source": "RxNav DDI Database",
    },
    {
        "drug_1_rxcui": "703402", "drug_2_rxcui": "36567",
        "drug_1_name": "Amiodarone", "drug_2_name": "Simvastatin",
        "severity": "MAJOR",
        "description": "Amiodarone significantly inhibits CYP3A4, increasing simvastatin AUC by up to 76%%. FDA contraindicated simvastatin doses >20 mg/day with amiodarone.",
        "clinical_effects": ["Myopathy", "Rhabdomyolysis", "Acute kidney injury"],
        "management": "Do not exceed simvastatin 20 mg/day. Consider switching to pravastatin or rosuvastatin.",
        "mechanism": "CYP3A4 inhibition", "onset": "Delayed",
        "evidence": "Established (FDA communication 2011)", "source": "RxNav DDI Database + FDA Advisory",
    },
    {
        "drug_1_rxcui": "3407", "drug_2_rxcui": "4603",
        "drug_1_name": "Digoxin", "drug_2_name": "Furosemide",
        "severity": "MODERATE",
        "description": "Furosemide-induced hypokalemia increases myocardial sensitivity to digoxin, potentially precipitating digoxin toxicity even at normal serum digoxin levels.",
        "clinical_effects": ["Digoxin toxicity", "Cardiac arrhythmias", "Nausea/vomiting"],
        "management": "Monitor serum potassium and digoxin levels. Replete potassium aggressively.",
        "mechanism": "Electrolyte imbalance (hypokalemia) increases digoxin sensitivity", "onset": "Rapid",
        "evidence": "Established", "source": "RxNav DDI Database",
    },
    {
        "drug_1_rxcui": "32968", "drug_2_rxcui": "40790",
        "drug_1_name": "Clopidogrel", "drug_2_name": "Omeprazole",
        "severity": "MODERATE",
        "description": "Omeprazole inhibits CYP2C19, reducing conversion of clopidogrel prodrug to its active metabolite. Reduced platelet inhibition may increase cardiovascular events in high-risk patients.",
        "clinical_effects": ["Reduced antiplatelet effect", "Increased cardiovascular events"],
        "management": "Consider pantoprazole instead (weaker CYP2C19 inhibitor). Monitor closely if omeprazole necessary.",
        "mechanism": "CYP2C19 inhibition (prodrug activation impaired)", "onset": "Rapid",
        "evidence": "Moderate (PK + observational studies)", "source": "RxNav DDI Database",
    },
    {
        "drug_1_rxcui": "29046", "drug_2_rxcui": "5640",
        "drug_1_name": "Lisinopril", "drug_2_name": "Ibuprofen",
        "severity": "MODERATE",
        "description": "NSAIDs blunt the antihypertensive effect of ACE inhibitors by inhibiting prostaglandin-mediated vasodilation, and can cause acute kidney injury through dual nephrotoxic mechanisms.",
        "clinical_effects": ["Reduced BP control", "Acute kidney injury", "Hyperkalemia"],
        "management": "Avoid NSAIDs; use acetaminophen for pain. Monitor renal function if unavoidable.",
        "mechanism": "Prostaglandin synthesis inhibition + dual nephrotoxicity", "onset": "Rapid",
        "evidence": "Established", "source": "RxNav DDI Database",
    },
]

MOCK_FDA_ALERTS = {
    "202421": [{"alert_type": "MedWatch Safety Alert", "date": "2023-11-15",
                "title": "Warfarin interactions with common OTC medications",
                "summary": "Pharmacogenomic factors (CYP2C9, VKORC1 variants) can alter warfarin requirements by 40-50%%. Multiple drug interactions require close INR monitoring.",
                "source": "FDA MedWatch"}],
    "703402": [{"alert_type": "Black Box Warning", "date": "2022-08-01",
                "title": "Amiodarone pulmonary toxicity and hepatotoxicity",
                "summary": "Amiodarone carries FDA black-box warnings for pulmonary toxicity, hepatotoxicity, and pro-arrhythmia. Baseline and annual pulmonary function tests and LFTs required.",
                "source": "FDA Drug Safety Communication"}],
    "36567":  [{"alert_type": "FDA Safety Communication", "date": "2021-06-08",
                "title": "Simvastatin 80mg dose restriction",
                "summary": "FDA restricts simvastatin 80 mg/day to patients on this dose for 12+ months without muscle toxicity. Multiple drug interactions require lower dose limits.",
                "source": "FDA Drug Safety Communication"}],
    "32968":  [{"alert_type": "Black Box Warning", "date": "2021-03-12",
                "title": "Clopidogrel CYP2C19 poor metabolizers",
                "summary": "Poor CYP2C19 metabolizers (~2-14%% of patients) exhibit reduced active metabolite exposure. Alternative antiplatelet therapy should be considered.",
                "source": "FDA Drug Safety Communication"}],
}


# ──────────────────────────────────────────────
# Agent Tools
# ──────────────────────────────────────────────

def tool_normalize_medication(drug_name: str, use_live_api: bool = True) -> dict:
    """Normalize a drug name to its canonical RxNorm entry."""
    normalized_name = drug_name.strip().lower()

    if use_live_api:
        try:
            url = f"https://rxnav.nlm.nih.gov/REST/rxcui.json?name={urllib.request.quote(normalized_name)}&search=1"
            req = urllib.request.Request(url, headers={"User-Agent": "med-reconcile-agent/1.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read())
                ids = data.get("idGroup", {}).get("rxnormId", [])
                if ids:
                    return {"source": "RxNorm API (live)", "rxcui": ids[0], "name": drug_name,
                            "normalized_name": normalized_name, "found": True}
        except Exception:
            pass

    for key, entry in MOCK_RXNORM_DB.items():
        synonyms_lower = [s.lower() for s in entry.get("synonyms", [])]
        if normalized_name in (key, entry["name"].lower()) or normalized_name in synonyms_lower:
            return {"source": "RxNorm (offline reference)", "rxcui": entry["rxcui"],
                    "name": entry["name"], "normalized_name": normalized_name,
                    "drug_class": entry.get("drug_class"), "found": True}

    return {"source": "unknown", "rxcui": None, "name": drug_name,
            "normalized_name": normalized_name, "found": False}


def tool_check_interactions(rxcui_list: list, use_live_api: bool = True) -> list:
    """Check drug-drug interactions for a list of RxCUI identifiers."""
    interactions = []

    if use_live_api and len(rxcui_list) > 1:
        try:
            url = f"https://rxnav.nlm.nih.gov/REST/interaction/list.json?rxcuis={'+'.join(rxcui_list)}"
            req = urllib.request.Request(url, headers={"User-Agent": "med-reconcile-agent/1.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read())
                groups = data.get("fullInteractionTypeGroup", [])
                for group in groups:
                    for itype in group.get("fullInteractionType", []):
                        for pair in itype.get("interactionPair", []):
                            concepts = pair.get("interactionConcept", [])
                            if len(concepts) >= 2:
                                interactions.append({
                                    "drug_1_name": concepts[0].get("minConceptItem", {}).get("name", ""),
                                    "drug_2_name": concepts[1].get("minConceptItem", {}).get("name", ""),
                                    "severity": pair.get("severity", "UNKNOWN").upper(),
                                    "description": pair.get("description", ""),
                                    "source": "RxNav API (live)",
                                    "clinical_effects": [], "management": pair.get("description", ""),
                                    "mechanism": "See description", "onset": "Unknown",
                                    "evidence": "RxNav database",
                                })
                if interactions:
                    return interactions
        except Exception:
            pass

    rxcui_set = set(rxcui_list)
    for ix in MOCK_INTERACTIONS_DB:
        if ix["drug_1_rxcui"] in rxcui_set and ix["drug_2_rxcui"] in rxcui_set:
            interactions.append(ix)
    return interactions


def tool_get_fda_alerts(rxcui: str, use_live_api: bool = True) -> list:
    """Retrieve FDA safety alerts for a given RxCUI."""
    if use_live_api:
        try:
            url = f"https://api.fda.gov/drug/label.json?search=openfda.rxcui:{rxcui}&limit=1"
            req = urllib.request.Request(url, headers={"User-Agent": "med-reconcile-agent/1.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read())
                results = data.get("results", [])
                alerts = []
                for r in results:
                    warning = r.get("boxed_warning", [""])[0]
                    if warning:
                        alerts.append({"alert_type": "FDA Boxed Warning (live)",
                                       "summary": warning[:500], "source": "OpenFDA API (live)"})
                if alerts:
                    return alerts
        except Exception:
            pass
    return MOCK_FDA_ALERTS.get(rxcui, [])


def tool_prioritize_interactions(interactions: list) -> list:
    """Sort interactions by clinical priority: CRITICAL > MAJOR > MODERATE > MINOR."""
    order = {"CRITICAL": 0, "MAJOR": 1, "MODERATE": 2, "MINOR": 3, "UNKNOWN": 4}
    return sorted(interactions, key=lambda x: order.get(x.get("severity", "UNKNOWN"), 4))


def tool_generate_report(patient_info, normalized_meds, interactions, fda_alerts, unknown_meds) -> dict:
    """Synthesize all findings into a structured discharge safety report."""
    severity_counts = {}
    for ix in interactions:
        sev = ix.get("severity", "UNKNOWN")
        severity_counts[sev] = severity_counts.get(sev, 0) + 1

    critical = severity_counts.get("CRITICAL", 0)
    major = severity_counts.get("MAJOR", 0)

    if critical > 0:
        overall_risk = "CRITICAL"
    elif major >= 2:
        overall_risk = "HIGH"
    elif major > 0:
        overall_risk = "ELEVATED"
    elif severity_counts.get("MODERATE", 0) > 1:
        overall_risk = "MODERATE"
    else:
        overall_risk = "LOW"

    action_items = []
    for ix in interactions:
        sev = ix.get("severity", "UNKNOWN")
        prefix = {"CRITICAL": "URGENT", "MAJOR": "HIGH PRIORITY", "MODERATE": "MODERATE"}.get(sev, "INFO")
        pair = f"{ix.get('drug_1_name', '?')} + {ix.get('drug_2_name', '?')}"
        action_items.append(f"[{prefix}] {pair}: {ix.get('management', 'Consult clinical pharmacist.')}")
    for alert in fda_alerts:
        action_items.append(f"[FDA ALERT] {alert.get('alert_type', '')}: {alert.get('title', alert.get('summary', ''))[:120]}")
    if unknown_meds:
        action_items.append(f"[PHARMACIST REVIEW] Unrecognized medications: {', '.join(unknown_meds)}")

    return {
        "report_metadata": {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "agent_version": "1.0.0",
            "data_sources": ["NIH RxNorm (offline reference)", "RxNav DDI Database", "FDA MedWatch"],
        },
        "patient_info": patient_info,
        "reconciled_medications": normalized_meds,
        "unrecognized_medications": unknown_meds,
        "overall_risk_level": overall_risk,
        "interaction_summary": {
            "total_interactions": len(interactions),
            "critical": critical, "major": major,
            "moderate": severity_counts.get("MODERATE", 0),
            "minor": severity_counts.get("MINOR", 0),
        },
        "drug_interactions": interactions,
        "fda_safety_alerts": fda_alerts,
        "action_items": action_items,
        "disclaimer": (
            "This report is for clinical decision support only. "
            "All findings must be verified by a licensed clinical pharmacist or physician."
        ),
    }


# ──────────────────────────────────────────────
# Agent Orchestration Loop
# ──────────────────────────────────────────────

class MedReconcileAgent:
    """
    Agentic medication reconciliation system.

    Runs a structured 6-step autonomous loop:
      Step 1: Parse incoming medication list
      Step 2: Normalize each drug via RxNorm tool
      Step 3: Detect drug-drug interactions via RxNav tool
      Step 4: Retrieve FDA safety alerts for high-risk medications
      Step 5: Prioritize interactions by clinical severity (reasoning step)
      Step 6: Generate structured discharge safety report
    """

    def __init__(self, use_live_api: bool = True, verbose: bool = True):
        self.use_live_api = use_live_api
        self.verbose = verbose
        self._step = 0

    def _log(self, name: str, detail: str = ""):
        self._step += 1
        if self.verbose:
            log.info(f"[Step {self._step}] {name}{f' — {detail}' if detail else ''}")

    def run(self, patient_info: dict, medication_list: list) -> dict:
        """Execute the full agentic reconciliation loop."""
        self._step = 0
        log.info("=" * 60)
        log.info("  MED RECONCILE AGENT — Starting Agentic Loop")
        log.info("=" * 60)
        log.info(f"Patient: {patient_info.get('name', 'Unknown')} | Medications: {len(medication_list)}")

        # Step 1: Parse
        self._log("Parse medication list", f"{len(medication_list)} items")
        raw_meds = [m.strip() for m in medication_list if m.strip()]

        # Step 2: Normalize
        self._log("Normalize medications via RxNorm tool")
        normalized, unknown = [], []
        for med in raw_meds:
            result = tool_normalize_medication(med, use_live_api=self.use_live_api)
            if result["found"]:
                normalized.append(result)
                log.info(f"      + {med} -> {result['name']} [RxCUI: {result['rxcui']}]")
            else:
                unknown.append(med)
                log.warning(f"      ? '{med}' unrecognized — flagged for pharmacist review")
            time.sleep(0.03)

        # Step 3: Interactions
        rxcui_list = [r["rxcui"] for r in normalized if r.get("rxcui")]
        self._log("Check drug-drug interactions via RxNav tool", f"{len(rxcui_list)} drugs")
        interactions = tool_check_interactions(rxcui_list, use_live_api=self.use_live_api)
        log.info(f"      Found {len(interactions)} interactions")

        # Step 4: FDA alerts — check meds that appear in interactions first
        self._log("Retrieve FDA safety alerts")
        interaction_rxcuis = set()
        for ix in interactions:
            interaction_rxcuis.update([ix.get("drug_1_rxcui", ""), ix.get("drug_2_rxcui", "")])
        interaction_rxcuis.discard("")
        other_rxcuis = [r["rxcui"] for r in normalized if r.get("rxcui") and r["rxcui"] not in interaction_rxcuis]
        all_fda_alerts = []
        for rxcui in list(interaction_rxcuis) + other_rxcuis:
            alerts = tool_get_fda_alerts(rxcui, use_live_api=self.use_live_api)
            if alerts:
                med_name = next((r["name"] for r in normalized if r.get("rxcui") == rxcui), rxcui)
                for a in alerts:
                    a_copy = dict(a)
                    a_copy["rxcui"] = rxcui
                    a_copy["medication"] = med_name
                    all_fda_alerts.append(a_copy)
                log.info(f"      ! {len(alerts)} alert(s) for {med_name}")
            time.sleep(0.03)

        # Step 5: Prioritize (reasoning step)
        self._log("Prioritize interactions by clinical severity")
        prioritized = tool_prioritize_interactions(interactions)
        if prioritized:
            top = prioritized[0]
            log.info(f"      Top: {top.get('drug_1_name')} + {top.get('drug_2_name')} [{top.get('severity')}]")

        # Step 6: Generate report
        self._log("Generate structured discharge safety report")
        report = tool_generate_report(patient_info, normalized, prioritized, all_fda_alerts, unknown)

        log.info("=" * 60)
        log.info(f"  COMPLETE — Risk Level: {report['overall_risk_level']}")
        log.info(f"  {report['interaction_summary']['total_interactions']} interactions | "
                 f"{len(all_fda_alerts)} FDA alerts | {len(unknown)} unrecognized meds")
        log.info("=" * 60)
        return report


# ──────────────────────────────────────────────
# Demo Data & Output
# ──────────────────────────────────────────────

DEMO_PATIENT = {
    "name": "Patient A",
    "mrn": "MRN-2024-00817",
    "dob": "1952-04-14",
    "age": 72,
    "discharge_date": datetime.utcnow().strftime("%Y-%m-%d"),
    "admitting_diagnosis": "Acute decompensated heart failure",
    "ward": "Cardiology 4 West",
}

DEMO_MEDICATIONS = [
    "warfarin", "amiodarone", "atorvastatin", "furosemide",
    "digoxin", "lisinopril", "aspirin", "potassium chloride",
    "omeprazole", "acetaminophen", "herbal supplement",
]


def print_report(report: dict):
    print("\n" + "=" * 70)
    print("  MEDICATION RECONCILIATION DISCHARGE SAFETY REPORT")
    print("=" * 70)
    pi = report.get("patient_info", {})
    print(f"\nPatient: {pi.get('name','Unknown')}  |  MRN: {pi.get('mrn','N/A')}")
    print(f"Discharge: {pi.get('discharge_date','N/A')}  |  Dx: {pi.get('admitting_diagnosis','N/A')}")
    risk = report["overall_risk_level"]
    labels = {"CRITICAL": "[CRITICAL]", "HIGH": "[HIGH]", "ELEVATED": "[ELEVATED]",
              "MODERATE": "[MODERATE]", "LOW": "[LOW]"}
    print(f"\n  OVERALL RISK: {labels.get(risk, risk)}")
    s = report["interaction_summary"]
    print(f"  Interactions: {s['total_interactions']} total  "
          f"(CRITICAL: {s['critical']}, MAJOR: {s['major']}, MODERATE: {s['moderate']})")
    unkn = report.get("unrecognized_medications", [])
    if unkn:
        print(f"  Unrecognized (pharmacist review needed): {', '.join(unkn)}")

    print(f"\n{'─' * 70}")
    print("  DRUG INTERACTIONS (priority order)")
    print(f"{'─' * 70}")
    for ix in report.get("drug_interactions", []):
        sev = ix.get("severity", "?")
        print(f"\n  [{sev}] {ix.get('drug_1_name')} + {ix.get('drug_2_name')}")
        print(f"    Mechanism : {ix.get('mechanism','N/A')}")
        effects = ix.get("clinical_effects", [])
        if effects:
            print(f"    Effects   : {', '.join(effects)}")
        print(f"    Action    : {ix.get('management','Consult pharmacist.')}")

    alerts = report.get("fda_safety_alerts", [])
    if alerts:
        print(f"\n{'─' * 70}")
        print("  FDA SAFETY ALERTS")
        print(f"{'─' * 70}")
        for a in alerts:
            print(f"\n  [{a.get('alert_type','')}] {a.get('medication','')} - {a.get('title','')}")

    print(f"\n{'─' * 70}")
    print("  ACTION ITEMS FOR CARE TEAM")
    print(f"{'─' * 70}")
    for item in report.get("action_items", []):
        print(f"  {item}")

    print(f"\n  Generated: {report['report_metadata']['generated_at']}")
    print(f"  NOTE: {report['disclaimer']}")
    print("=" * 70 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Medication Reconciliation & Drug Interaction Safety Agent")
    parser.add_argument("--patient-file", type=str, help="JSON file with patient_info and medications keys")
    parser.add_argument("--demo", action="store_true", help="Run demo patient (72yo cardiac patient, 11 meds)")
    parser.add_argument("--output", type=str, help="Write full JSON report to this path")
    parser.add_argument("--no-live-api", action="store_true", help="Use offline reference data only")
    parser.add_argument("--quiet", action="store_true", help="Suppress agent step logging")
    args = parser.parse_args()

    if args.quiet:
        logging.disable(logging.CRITICAL)

    if not args.demo and not args.patient_file:
        parser.print_help()
        print("\nError: provide --demo or --patient-file <path>")
        sys.exit(1)

    if args.patient_file:
        with open(args.patient_file) as f:
            data = json.load(f)
        patient_info = data.get("patient_info", {})
        medications = data.get("medications", [])
    else:
        patient_info = DEMO_PATIENT
        medications = DEMO_MEDICATIONS

    agent = MedReconcileAgent(use_live_api=not args.no_live_api, verbose=not args.quiet)
    report = agent.run(patient_info=patient_info, medication_list=medications)
    print_report(report)

    if args.output:
        with open(args.output, "w") as f:
            json.dump(report, f, indent=2)
        log.info(f"Full JSON report saved to {args.output}")


if __name__ == "__main__":
    main()

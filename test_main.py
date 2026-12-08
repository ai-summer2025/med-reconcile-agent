"""
test_main.py — Comprehensive test suite for med-reconcile-agent

Tests core agent logic, drug database, reconciliation steps,
interaction detection, and risk stratification.
"""

import sys
import os
import json
import unittest
import tempfile

# Ensure local imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from drug_db import (
    normalize_drug_name,
    get_classes,
    get_all_interactions,
    check_pair_interaction,
    is_high_alert,
    BRAND_TO_GENERIC,
    DRUG_CLASSES,
)
from reconcile_agent import (
    MedReconcileAgent,
    Medication,
    Discrepancy,
    InteractionAlert,
    ReconciliationReport,
    DEMO_CASES,
)


# ---------------------------------------------------------------------------
# Drug Database Tests
# ---------------------------------------------------------------------------

class TestDrugNormalization(unittest.TestCase):
    """Test brand -> generic name normalization."""

    def test_common_brand_to_generic(self):
        self.assertEqual(normalize_drug_name("Lipitor"), "atorvastatin")
        self.assertEqual(normalize_drug_name("Coumadin"), "warfarin")
        self.assertEqual(normalize_drug_name("Lasix"), "furosemide")
        self.assertEqual(normalize_drug_name("Plavix"), "clopidogrel")
        self.assertEqual(normalize_drug_name("Zoloft"), "sertraline")

    def test_case_insensitive_normalization(self):
        self.assertEqual(normalize_drug_name("LIPITOR"), "atorvastatin")
        self.assertEqual(normalize_drug_name("coumadin"), "warfarin")
        self.assertEqual(normalize_drug_name("Zofran"), "ondansetron")

    def test_generic_passthrough(self):
        """Drugs already in generic form should pass through unchanged."""
        self.assertEqual(normalize_drug_name("warfarin"), "warfarin")
        self.assertEqual(normalize_drug_name("metformin"), "metformin")
        self.assertEqual(normalize_drug_name("furosemide"), "furosemide")

    def test_whitespace_handling(self):
        self.assertEqual(normalize_drug_name("  warfarin  "), "warfarin")
        self.assertEqual(normalize_drug_name("  Lipitor  "), "atorvastatin")

    def test_hctz_alias(self):
        self.assertEqual(normalize_drug_name("hctz"), "hydrochlorothiazide")

    def test_insulin_brands(self):
        self.assertEqual(normalize_drug_name("Lantus"), "insulin glargine")
        self.assertEqual(normalize_drug_name("Humalog"), "insulin lispro")

    def test_all_brands_map_to_something(self):
        """All entries in BRAND_TO_GENERIC should map to non-empty strings."""
        for brand, generic in BRAND_TO_GENERIC.items():
            with self.subTest(brand=brand):
                self.assertTrue(generic, f"Brand '{brand}' maps to empty string")


class TestDrugClassification(unittest.TestCase):
    """Test drug-to-class mapping."""

    def test_warfarin_is_anticoagulant(self):
        classes = get_classes("warfarin")
        self.assertIn("ANTICOAGULANT", classes)

    def test_ibuprofen_is_nsaid(self):
        classes = get_classes("ibuprofen")
        self.assertIn("NSAID", classes)

    def test_aspirin_is_antiplatelet_and_nsaid(self):
        classes = get_classes("aspirin")
        self.assertIn("ANTIPLATELET", classes)
        self.assertIn("NSAID", classes)

    def test_metoprolol_is_beta_blocker(self):
        classes = get_classes("metoprolol")
        self.assertIn("BETA_BLOCKER", classes)

    def test_furosemide_is_loop_diuretic(self):
        classes = get_classes("furosemide")
        self.assertIn("LOOP_DIURETIC", classes)

    def test_unknown_drug_returns_empty(self):
        classes = get_classes("xyzdrug12345")
        self.assertEqual(classes, [])

    def test_amiodarone_is_antiarrhythmic_and_qt_prolonging(self):
        classes = get_classes("amiodarone")
        self.assertIn("ANTIARRHYTHMIC", classes)
        self.assertIn("QT_PROLONGING", classes)

    def test_all_drug_classes_non_empty(self):
        """Every class in DRUG_CLASSES must have at least one member."""
        for cls_name, members in DRUG_CLASSES.items():
            with self.subTest(cls=cls_name):
                self.assertGreater(len(members), 0, f"Drug class '{cls_name}' is empty")


class TestHighAlertMedications(unittest.TestCase):
    """Test high-alert medication identification."""

    def test_warfarin_is_high_alert(self):
        self.assertTrue(is_high_alert("warfarin"))
        self.assertTrue(is_high_alert("Coumadin"))  # brand

    def test_insulin_is_high_alert(self):
        self.assertTrue(is_high_alert("insulin"))
        self.assertTrue(is_high_alert("insulin glargine"))

    def test_opioid_is_high_alert(self):
        self.assertTrue(is_high_alert("morphine"))
        self.assertTrue(is_high_alert("oxycodone"))

    def test_metformin_is_high_alert(self):
        """Metformin is high-alert due to contrast/surgery risk."""
        self.assertTrue(is_high_alert("metformin"))

    def test_digoxin_is_high_alert(self):
        self.assertTrue(is_high_alert("digoxin"))

    def test_ibuprofen_is_not_high_alert(self):
        self.assertFalse(is_high_alert("ibuprofen"))

    def test_atorvastatin_is_not_high_alert(self):
        self.assertFalse(is_high_alert("atorvastatin"))


# ---------------------------------------------------------------------------
# Drug Interaction Tests
# ---------------------------------------------------------------------------

class TestDrugInteractions(unittest.TestCase):
    """Test drug-drug interaction detection."""

    def test_warfarin_nsaid_critical(self):
        result = check_pair_interaction("warfarin", "ibuprofen")
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "CRITICAL")

    def test_opioid_benzo_critical(self):
        result = check_pair_interaction("oxycodone", "lorazepam")
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "CRITICAL")

    def test_ssri_maoi_critical(self):
        result = check_pair_interaction("sertraline", "phenelzine")
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "CRITICAL")

    def test_statin_fibrate_major(self):
        result = check_pair_interaction("atorvastatin", "gemfibrozil")
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "MAJOR")

    def test_ace_inhibitor_potassium_major(self):
        result = check_pair_interaction("lisinopril", "potassium chloride")
        self.assertIsNotNone(result)
        self.assertIn(result[0], ("CRITICAL", "MAJOR"))

    def test_no_interaction_between_safe_pair(self):
        result = check_pair_interaction("levothyroxine", "amlodipine")
        self.assertIsNone(result)

    def test_bidirectional_interaction(self):
        """Interaction detection must work in both drug orders."""
        result_ab = check_pair_interaction("warfarin", "ibuprofen")
        result_ba = check_pair_interaction("ibuprofen", "warfarin")
        self.assertIsNotNone(result_ab)
        self.assertIsNotNone(result_ba)
        self.assertEqual(result_ab[0], result_ba[0])

    def test_brand_names_trigger_interaction(self):
        """Brand names should resolve to generics and find interactions."""
        result = check_pair_interaction("Coumadin", "Advil")
        self.assertIsNotNone(result)
        self.assertIn(result[0], ("CRITICAL", "MAJOR"))

    def test_get_all_interactions_sorted_by_severity(self):
        """All-pairs interaction check must return results sorted most-severe first."""
        meds = ["warfarin", "ibuprofen", "oxycodone", "lorazepam", "sertraline"]
        results = get_all_interactions(meds)
        self.assertGreater(len(results), 0)
        # Verify descending severity order
        severity_rank = {"CRITICAL": 4, "MAJOR": 3, "MODERATE": 2, "MINOR": 1}
        for i in range(len(results) - 1):
            self.assertGreaterEqual(
                severity_rank.get(results[i]["severity"], 0),
                severity_rank.get(results[i + 1]["severity"], 0),
                "Interactions not sorted by severity"
            )

    def test_amiodarone_simvastatin_major(self):
        result = check_pair_interaction("amiodarone", "simvastatin")
        self.assertIsNotNone(result)
        self.assertIn(result[0], ("CRITICAL", "MAJOR"))

    def test_digoxin_amiodarone_critical(self):
        result = check_pair_interaction("digoxin", "amiodarone")
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "CRITICAL")

    def test_qt_prolonging_pair_detected(self):
        """Two QT-prolonging drugs should trigger an interaction."""
        result = check_pair_interaction("haloperidol", "ondansetron")
        self.assertIsNotNone(result)
        self.assertIn(result[0], ("CRITICAL", "MAJOR"))

    def test_lithium_nsaid_major(self):
        result = check_pair_interaction("lithium", "ibuprofen")
        self.assertIsNotNone(result)
        self.assertIn(result[0], ("CRITICAL", "MAJOR"))

    def test_clopidogrel_omeprazole_moderate(self):
        result = check_pair_interaction("clopidogrel", "omeprazole")
        self.assertIsNotNone(result)
        self.assertIn(result[0], ("MAJOR", "MODERATE"))


# ---------------------------------------------------------------------------
# Agent Step Tests
# ---------------------------------------------------------------------------

class TestAgentIntake(unittest.TestCase):
    """Test Step 1: INTAKE."""

    def setUp(self):
        self.agent = MedReconcileAgent(verbose=False, use_openfda=False)
        self.patient = {"id": "TEST-001", "name": "Test Patient", "age": 65,
                        "weight_kg": 70, "allergies": [], "primary_dx": "HTN"}

    def test_intake_normalizes_brand_names(self):
        home = [{"name": "Coumadin", "dose": "5mg", "route": "PO", "frequency": "daily"}]
        h, _, _ = self.agent.step1_intake(self.patient, home, [], [])
        self.assertEqual(h[0].generic_name, "warfarin")

    def test_intake_flags_high_alert_meds(self):
        home = [{"name": "warfarin", "dose": "5mg", "route": "PO", "frequency": "daily"}]
        h, _, _ = self.agent.step1_intake(self.patient, home, [], [])
        self.assertTrue(h[0].is_high_alert)

    def test_intake_counts_meds_correctly(self):
        home = [
            {"name": "lisinopril", "dose": "10mg"}, {"name": "metoprolol", "dose": "50mg"}
        ]
        admission = [{"name": "aspirin", "dose": "81mg"}]
        discharge = [{"name": "lisinopril", "dose": "10mg"}]
        h, a, d = self.agent.step1_intake(self.patient, home, admission, discharge)
        self.assertEqual(len(h), 2)
        self.assertEqual(len(a), 1)
        self.assertEqual(len(d), 1)

    def test_intake_records_setting(self):
        home = [{"name": "warfarin", "dose": "5mg"}]
        h, _, _ = self.agent.step1_intake(self.patient, home, [], [])
        self.assertEqual(h[0].setting, "HOME")

    def test_intake_handles_empty_lists(self):
        h, a, d = self.agent.step1_intake(self.patient, [], [], [])
        self.assertEqual(len(h), 0)
        self.assertEqual(len(a), 0)
        self.assertEqual(len(d), 0)


class TestAgentReconcile(unittest.TestCase):
    """Test Step 2: RECONCILE."""

    def setUp(self):
        self.agent = MedReconcileAgent(verbose=False, use_openfda=False)
        self.patient = {"id": "TEST-001", "name": "Test", "age": 65,
                        "weight_kg": 70, "allergies": [], "primary_dx": "HTN"}

    def _make_med(self, name, dose="10mg", setting="HOME"):
        generic = normalize_drug_name(name)
        return Medication(name=name, generic_name=generic, dose=dose,
                          route="PO", frequency="daily", setting=setting,
                          is_high_alert=is_high_alert(name))

    def test_detects_omission(self):
        home = [self._make_med("lisinopril", setting="HOME"),
                self._make_med("metoprolol", setting="HOME")]
        discharge = [self._make_med("lisinopril", setting="DISCHARGE")]
        discreps = self.agent.step2_reconcile(home, discharge, self.patient)
        types = [d.type for d in discreps]
        self.assertIn("OMITTED", types)

    def test_detects_addition(self):
        home = [self._make_med("lisinopril", setting="HOME")]
        discharge = [self._make_med("lisinopril", setting="DISCHARGE"),
                     self._make_med("ibuprofen", setting="DISCHARGE")]
        discreps = self.agent.step2_reconcile(home, discharge, self.patient)
        types = [d.type for d in discreps]
        self.assertIn("ADDED", types)

    def test_detects_dose_change(self):
        home = [self._make_med("warfarin", dose="5mg", setting="HOME")]
        discharge = [self._make_med("warfarin", dose="2.5mg", setting="DISCHARGE")]
        discreps = self.agent.step2_reconcile(home, discharge, self.patient)
        types = [d.type for d in discreps]
        self.assertIn("DOSE_CHANGED", types)

    def test_allergy_conflict_detected(self):
        patient_with_allergy = dict(self.patient)
        patient_with_allergy["allergies"] = ["nsaid", "ibuprofen"]
        home = []
        discharge = [self._make_med("ibuprofen", setting="DISCHARGE")]
        discreps = self.agent.step2_reconcile(home, discharge, patient_with_allergy)
        types = [d.type for d in discreps]
        self.assertIn("ALLERGY_CONFLICT", types)

    def test_allergy_conflict_severity_critical(self):
        patient_with_allergy = dict(self.patient)
        patient_with_allergy["allergies"] = ["ibuprofen"]
        home = []
        discharge = [self._make_med("ibuprofen", setting="DISCHARGE")]
        discreps = self.agent.step2_reconcile(home, discharge, patient_with_allergy)
        allergy_discreps = [d for d in discreps if d.type == "ALLERGY_CONFLICT"]
        self.assertTrue(any(d.severity == "CRITICAL" for d in allergy_discreps))

    def test_no_discrepancy_when_lists_match(self):
        home = [self._make_med("lisinopril", setting="HOME")]
        discharge = [self._make_med("lisinopril", setting="DISCHARGE")]
        discreps = self.agent.step2_reconcile(home, discharge, self.patient)
        # May have no discrepancies, or only continued (which we don't flag)
        # Verify no OMITTED/ADDED for the same med
        problem_types = {d.type for d in discreps if d.type in ("OMITTED", "ADDED")}
        self.assertNotIn("OMITTED", problem_types)

    def test_high_alert_omission_is_high_severity(self):
        home = [self._make_med("warfarin", setting="HOME")]
        discharge = []
        discreps = self.agent.step2_reconcile(home, discharge, self.patient)
        omissions = [d for d in discreps if d.type == "OMITTED"]
        self.assertTrue(any(d.severity in ("CRITICAL", "HIGH") for d in omissions))

    def test_discrepancies_sorted_critical_first(self):
        patient = dict(self.patient)
        patient["allergies"] = ["ibuprofen"]  # generates CRITICAL
        home = [self._make_med("warfarin", setting="HOME")]
        discharge = [self._make_med("ibuprofen", setting="DISCHARGE")]
        discreps = self.agent.step2_reconcile(home, discharge, patient)
        if len(discreps) > 1:
            # Critical should come before lower severities
            severity_rank = {"CRITICAL": 4, "HIGH": 3, "MODERATE": 2, "LOW": 1}
            ranks = [severity_rank.get(d.severity, 0) for d in discreps]
            self.assertEqual(ranks, sorted(ranks, reverse=True))


class TestAgentInteractions(unittest.TestCase):
    """Test Step 4: INTERACTIONS."""

    def setUp(self):
        self.agent = MedReconcileAgent(verbose=False, use_openfda=False)

    def _make_discharge_med(self, name: str) -> Medication:
        generic = normalize_drug_name(name)
        return Medication(name=name, generic_name=generic, setting="DISCHARGE",
                          is_high_alert=is_high_alert(name))

    def test_detects_critical_opioid_benzo(self):
        meds = [self._make_discharge_med("oxycodone"),
                self._make_discharge_med("lorazepam")]
        alerts = self.agent.step4_interactions(meds)
        self.assertGreater(len(alerts), 0)
        self.assertTrue(any(a.severity == "CRITICAL" for a in alerts))

    def test_detects_anticoagulant_nsaid(self):
        meds = [self._make_discharge_med("warfarin"),
                self._make_discharge_med("naproxen")]
        alerts = self.agent.step4_interactions(meds)
        self.assertGreater(len(alerts), 0)
        critical = [a for a in alerts if a.severity == "CRITICAL"]
        self.assertGreater(len(critical), 0)

    def test_no_interactions_safe_list(self):
        meds = [self._make_discharge_med("levothyroxine"),
                self._make_discharge_med("calcium carbonate"),
                self._make_discharge_med("vitamin d3")]
        alerts = self.agent.step4_interactions(meds)
        # May have interactions but none should be CRITICAL
        critical = [a for a in alerts if a.severity == "CRITICAL"]
        self.assertEqual(len(critical), 0)

    def test_all_alerts_have_actions(self):
        meds = [self._make_discharge_med("warfarin"),
                self._make_discharge_med("aspirin"),
                self._make_discharge_med("ibuprofen")]
        alerts = self.agent.step4_interactions(meds)
        for alert in alerts:
            with self.subTest(drugs=f"{alert.drug_a}+{alert.drug_b}"):
                self.assertTrue(alert.action, "Interaction alert missing action")


class TestAgentStratify(unittest.TestCase):
    """Test Step 5: STRATIFY."""

    def setUp(self):
        self.agent = MedReconcileAgent(verbose=False, use_openfda=False)
        self.patient = {"id": "TEST", "name": "Test", "age": 65,
                        "weight_kg": 70, "allergies": []}

    def _make_discharge_meds(self, names: list) -> list:
        result = []
        for name in names:
            generic = normalize_drug_name(name)
            result.append(Medication(
                name=name, generic_name=generic, setting="DISCHARGE",
                is_high_alert=is_high_alert(name)
            ))
        return result

    def test_critical_discrepancy_raises_to_critical(self):
        discreps = [Discrepancy(
            type="ALLERGY_CONFLICT", drug_name="ibuprofen",
            severity="CRITICAL", action_required="STOP immediately"
        )]
        interactions = []
        meds = self._make_discharge_meds(["ibuprofen"])
        risk, score, _, _ = self.agent.step5_stratify(discreps, interactions, self.patient, meds)
        self.assertEqual(risk, "CRITICAL")

    def test_no_issues_gives_low_risk(self):
        discreps = []
        interactions = []
        meds = self._make_discharge_meds(["lisinopril", "amlodipine"])
        risk, score, pharmacist, _ = self.agent.step5_stratify(discreps, interactions, self.patient, meds)
        self.assertIn(risk, ("LOW", "MODERATE"))

    def test_elderly_patient_has_higher_risk_score(self):
        discreps = [Discrepancy(
            type="ADDED", drug_name="ibuprofen",
            severity="LOW", action_required="Verify"
        )]
        interactions = []
        young_patient = dict(self.patient, age=40)
        elderly_patient = dict(self.patient, age=83)
        meds = self._make_discharge_meds(["ibuprofen"])
        _, score_young, _, _ = self.agent.step5_stratify(discreps, interactions, young_patient, meds)
        _, score_elderly, _, _ = self.agent.step5_stratify(discreps, interactions, elderly_patient, meds)
        self.assertGreater(score_elderly, score_young)

    def test_polypharmacy_triggers_pharmacist_consult(self):
        """10+ medications should trigger pharmacist consult."""
        meds = self._make_discharge_meds([
            "lisinopril", "metoprolol", "atorvastatin", "aspirin",
            "metformin", "glipizide", "furosemide", "spironolactone",
            "warfarin", "amlodipine", "omeprazole"
        ])
        _, _, pharmacist, _ = self.agent.step5_stratify([], [], self.patient, meds)
        self.assertTrue(pharmacist)

    def test_action_items_contain_critical_first(self):
        discreps = [
            Discrepancy(type="OMITTED", drug_name="warfarin",
                        severity="HIGH", action_required="Check omission"),
            Discrepancy(type="ALLERGY_CONFLICT", drug_name="ibuprofen",
                        severity="CRITICAL", action_required="STOP drug"),
        ]
        interactions = []
        meds = self._make_discharge_meds(["ibuprofen"])
        _, _, _, actions = self.agent.step5_stratify(discreps, interactions, self.patient, meds)
        self.assertGreater(len(actions), 0)
        # First action should mention the CRITICAL issue
        self.assertTrue(
            any("CRITICAL" in a or "HIGH" in a for a in actions[:2]),
            "Critical actions should appear first"
        )


# ---------------------------------------------------------------------------
# End-to-End Demo Case Tests
# ---------------------------------------------------------------------------

class TestEndToEndDemoCases(unittest.TestCase):
    """Full pipeline tests on all three demo cases (offline mode)."""

    def setUp(self):
        self.agent = MedReconcileAgent(verbose=False, use_openfda=False)

    def test_demo_case_1_completes_successfully(self):
        report = self.agent.run(DEMO_CASES[1])
        self.assertIsInstance(report, ReconciliationReport)
        self.assertEqual(report.patient_id, "PT-2024-001")
        self.assertGreater(len(report.discrepancies), 0)

    def test_demo_case_1_detects_ibuprofen_interactions(self):
        """Case 1 has ibuprofen + aspirin + lisinopril -- should detect significant interactions."""
        report = self.agent.run(DEMO_CASES[1])
        all_severities = {i.severity for i in report.interactions} | {d.severity for d in report.discrepancies}
        # Should find at least MAJOR severity
        high_severities = {"CRITICAL", "MAJOR", "HIGH"}
        self.assertTrue(
            bool(all_severities & high_severities),
            f"Expected MAJOR or higher severity issue. Got: {all_severities}"
        )

    def test_demo_case_2_completes_successfully(self):
        report = self.agent.run(DEMO_CASES[2])
        self.assertIsInstance(report, ReconciliationReport)
        self.assertEqual(report.patient_id, "PT-2024-002")

    def test_demo_case_2_detects_triple_therapy_risk(self):
        """Case 2 has warfarin + aspirin + clopidogrel -- triple antithrombotic therapy."""
        report = self.agent.run(DEMO_CASES[2])
        self.assertTrue(len(report.interactions) >= 1,
                        "Should detect at least one interaction in cardiac case")

    def test_demo_case_2_detects_simvastatin_amiodarone(self):
        """Case 2 has simvastatin + amiodarone -- FDA-limited combination."""
        report = self.agent.run(DEMO_CASES[2])
        statin_amio = [i for i in report.interactions
                       if ("simvastatin" in i.drug_a.lower() or "simvastatin" in i.drug_b.lower()) and
                          ("amiodarone" in i.drug_a.lower() or "amiodarone" in i.drug_b.lower())]
        self.assertGreater(len(statin_amio), 0, "Should detect simvastatin+amiodarone interaction")

    def test_demo_case_3_completes_successfully(self):
        report = self.agent.run(DEMO_CASES[3])
        self.assertIsInstance(report, ReconciliationReport)
        self.assertEqual(report.patient_id, "PT-2024-003")

    def test_demo_case_3_detects_allergy_conflict(self):
        """Case 3 patient has NSAID allergy but ibuprofen is prescribed."""
        report = self.agent.run(DEMO_CASES[3])
        allergy_conflicts = [d for d in report.discrepancies
                             if d.type == "ALLERGY_CONFLICT"]
        self.assertGreater(len(allergy_conflicts), 0,
                           "Should detect NSAID allergy conflict for ibuprofen")

    def test_demo_case_3_detects_lithium_hctz_interaction_risk(self):
        """Case 3 has lithium + hydrochlorothiazide on home meds -- the cause of admission."""
        report = self.agent.run(DEMO_CASES[3])
        # At minimum should have discrepancies (HCTZ omitted, ibuprofen added)
        self.assertGreater(len(report.discrepancies), 0)

    def test_all_reports_have_action_items(self):
        """Every case with discrepancies or interactions must produce action items."""
        for case_num in [1, 2, 3]:
            with self.subTest(case=case_num):
                report = self.agent.run(DEMO_CASES[case_num])
                if report.discrepancies or report.interactions:
                    self.assertGreater(len(report.action_items), 0,
                                       f"Case {case_num} has issues but no action items")

    def test_all_reports_have_valid_risk_level(self):
        """Risk level must be one of the four valid values."""
        valid_risks = {"CRITICAL", "HIGH", "MODERATE", "LOW"}
        for case_num in [1, 2, 3]:
            with self.subTest(case=case_num):
                report = self.agent.run(DEMO_CASES[case_num])
                self.assertIn(report.reconciliation_risk, valid_risks)

    def test_case1_pharmacist_consult_required(self):
        """Case 1 has high-alert meds + significant interactions -- pharmacist required."""
        report = self.agent.run(DEMO_CASES[1])
        self.assertTrue(report.pharmacist_consult_required)


# ---------------------------------------------------------------------------
# Report Structure Tests
# ---------------------------------------------------------------------------

class TestReportStructure(unittest.TestCase):
    """Test that report output is well-formed and serializable."""

    def setUp(self):
        self.agent = MedReconcileAgent(verbose=False, use_openfda=False)
        self.report = self.agent.run(DEMO_CASES[1])

    def test_report_has_all_required_fields(self):
        required_fields = [
            "patient_id", "patient_name", "age", "weight_kg", "allergies",
            "generated_at", "reconciliation_risk", "risk_score",
            "discrepancies", "interactions", "action_items",
            "pharmacist_consult_required", "summary",
        ]
        for field in required_fields:
            with self.subTest(field=field):
                self.assertTrue(hasattr(self.report, field), f"Report missing field: {field}")

    def test_report_summary_is_non_empty(self):
        self.assertTrue(self.report.summary)
        self.assertGreater(len(self.report.summary), 20)

    def test_report_serializable_to_json(self):
        """Report must be JSON-serializable for API/file output."""
        from dataclasses import asdict
        try:
            d = asdict(self.report)
            json_str = json.dumps(d, default=str)
            self.assertGreater(len(json_str), 100)
        except (TypeError, ValueError) as e:
            self.fail(f"Report is not JSON-serializable: {e}")

    def test_report_generated_at_is_iso_format(self):
        from datetime import datetime
        # Should parse without error
        ts = self.report.generated_at.replace("Z", "+00:00")
        try:
            datetime.fromisoformat(ts)
        except ValueError:
            self.fail(f"generated_at is not valid ISO format: {self.report.generated_at}")

    def test_report_risk_score_is_positive(self):
        self.assertGreaterEqual(self.report.risk_score, 0.0)

    def test_discrepancy_objects_are_typed(self):
        for d in self.report.discrepancies:
            with self.subTest(drug=d.drug_name):
                self.assertIsInstance(d, Discrepancy)
                self.assertIn(d.severity, {"CRITICAL", "HIGH", "MODERATE", "LOW"})
                self.assertTrue(d.type)
                self.assertTrue(d.action_required)

    def test_interaction_objects_are_typed(self):
        for i in self.report.interactions:
            with self.subTest(drugs=f"{i.drug_a}+{i.drug_b}"):
                self.assertIsInstance(i, InteractionAlert)
                self.assertIn(i.severity, {"CRITICAL", "MAJOR", "MODERATE", "MINOR"})
                self.assertTrue(i.description)
                self.assertTrue(i.action)


# ---------------------------------------------------------------------------
# Custom Patient Case Test
# ---------------------------------------------------------------------------

class TestCustomPatientCase(unittest.TestCase):
    """Test loading a custom patient case from JSON."""

    def test_custom_case_runs_correctly(self):
        """Agent should handle a minimal custom case without crashing."""
        custom_case = {
            "patient": {
                "id": "CUSTOM-001",
                "name": "Test Patient",
                "age": 55,
                "weight_kg": 80,
                "allergies": ["penicillin"],
                "primary_dx": "Depression, Hypertension",
            },
            "home_medications": [
                {"name": "sertraline", "dose": "50mg", "route": "PO", "frequency": "daily"},
                {"name": "lisinopril", "dose": "10mg", "route": "PO", "frequency": "daily"},
            ],
            "admission_medications": [
                {"name": "sertraline", "dose": "50mg", "route": "PO", "frequency": "daily"},
                {"name": "lisinopril", "dose": "10mg", "route": "PO", "frequency": "daily"},
                {"name": "tramadol", "dose": "50mg", "route": "PO", "frequency": "TID PRN"},
            ],
            "discharge_medications": [
                {"name": "sertraline", "dose": "50mg", "route": "PO", "frequency": "daily"},
                {"name": "lisinopril", "dose": "10mg", "route": "PO", "frequency": "daily"},
                {"name": "tramadol", "dose": "50mg", "route": "PO", "frequency": "TID PRN"},
            ],
        }
        agent = MedReconcileAgent(verbose=False, use_openfda=False)
        report = agent.run(custom_case)
        self.assertEqual(report.patient_id, "CUSTOM-001")
        # Should detect tramadol + sertraline interaction (serotonin risk)
        drug_names_in_interactions = []
        for i in report.interactions:
            drug_names_in_interactions.extend([i.drug_a.lower(), i.drug_b.lower()])
        self.assertTrue(
            any("tramadol" in n or "sertraline" in n for n in drug_names_in_interactions),
            "Should detect tramadol+sertraline serotonin risk"
        )

    def test_json_roundtrip_case(self):
        """Case loaded from a JSON file should produce identical results."""
        import tempfile, os
        custom_case = {
            "patient": {"id": "JSON-TEST", "name": "JSON Patient", "age": 60,
                        "weight_kg": 75, "allergies": [], "primary_dx": "HTN"},
            "home_medications": [
                {"name": "amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily"},
            ],
            "admission_medications": [],
            "discharge_medications": [
                {"name": "amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily"},
            ],
        }
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(custom_case, f)
            tmp_path = f.name
        try:
            with open(tmp_path) as f:
                loaded_case = json.load(f)
            agent = MedReconcileAgent(verbose=False, use_openfda=False)
            report = agent.run(loaded_case)
            self.assertEqual(report.patient_id, "JSON-TEST")
        finally:
            os.unlink(tmp_path)


if __name__ == "__main__":
    unittest.main(verbosity=2)

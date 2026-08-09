"""
Tests for med-reconcile-agent

Run with: python -m pytest test_agent.py -v
"""
import json
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from agent import (
    tool_normalize_medication,
    tool_check_interactions,
    tool_get_fda_alerts,
    tool_prioritize_interactions,
    tool_generate_report,
    MedReconcileAgent,
    MOCK_RXNORM_DB,
    MOCK_INTERACTIONS_DB,
)


# ──────────────────────────────────────────────
# Tool: normalize_medication
# ──────────────────────────────────────────────

class TestNormalizeMedication:
    def test_generic_name_found(self):
        result = tool_normalize_medication("warfarin", use_live_api=False)
        assert result["found"] is True
        assert result["rxcui"] == "202421"
        assert result["name"] == "Warfarin"

    def test_brand_name_resolved(self):
        """Lipitor should resolve to Atorvastatin."""
        result = tool_normalize_medication("Lipitor", use_live_api=False)
        assert result["found"] is True
        assert result["name"] == "Atorvastatin"
        assert result["rxcui"] == "83367"

    def test_case_insensitive(self):
        result = tool_normalize_medication("FUROSEMIDE", use_live_api=False)
        assert result["found"] is True
        assert result["rxcui"] == "4603"

    def test_unknown_drug_not_found(self):
        result = tool_normalize_medication("herbal supplement", use_live_api=False)
        assert result["found"] is False
        assert result["rxcui"] is None

    def test_returns_drug_class(self):
        result = tool_normalize_medication("metformin", use_live_api=False)
        assert result["found"] is True
        assert "Biguanide" in result.get("drug_class", "")

    def test_synonym_coumadin(self):
        result = tool_normalize_medication("Coumadin", use_live_api=False)
        assert result["found"] is True
        assert result["rxcui"] == "202421"


# ──────────────────────────────────────────────
# Tool: check_interactions
# ──────────────────────────────────────────────

class TestCheckInteractions:
    def test_known_critical_interaction(self):
        """Warfarin + Amiodarone should be CRITICAL."""
        result = tool_check_interactions(["202421", "703402"], use_live_api=False)
        assert len(result) >= 1
        severities = [ix["severity"] for ix in result]
        assert "CRITICAL" in severities

    def test_no_interactions_for_benign_pair(self):
        result = tool_check_interactions(["6809", "10582"], use_live_api=False)  # metformin + levothyroxine
        assert isinstance(result, list)
        # Should be 0 — they're not in our mock DDI DB
        assert len(result) == 0

    def test_multiple_interactions_detected(self):
        """Warfarin + Amiodarone + Aspirin — expect at least 2 interactions."""
        rxcuis = ["202421", "703402", "1191"]  # warfarin, amiodarone, aspirin
        result = tool_check_interactions(rxcuis, use_live_api=False)
        assert len(result) >= 2

    def test_interaction_has_required_fields(self):
        result = tool_check_interactions(["202421", "703402"], use_live_api=False)
        assert len(result) > 0
        ix = result[0]
        for field in ["severity", "drug_1_name", "drug_2_name", "management"]:
            assert field in ix, f"Missing field: {field}"

    def test_digoxin_furosemide_interaction(self):
        result = tool_check_interactions(["3407", "4603"], use_live_api=False)
        assert any(
            ix.get("drug_1_name") == "Digoxin" or ix.get("drug_2_name") == "Digoxin"
            for ix in result
        )


# ──────────────────────────────────────────────
# Tool: get_fda_alerts
# ──────────────────────────────────────────────

class TestGetFdaAlerts:
    def test_warfarin_has_alerts(self):
        alerts = tool_get_fda_alerts("202421", use_live_api=False)
        assert len(alerts) >= 1

    def test_amiodarone_black_box(self):
        alerts = tool_get_fda_alerts("703402", use_live_api=False)
        assert any("Black Box" in a.get("alert_type", "") for a in alerts)

    def test_unknown_rxcui_returns_empty(self):
        alerts = tool_get_fda_alerts("99999999", use_live_api=False)
        assert alerts == []

    def test_alert_has_summary_field(self):
        alerts = tool_get_fda_alerts("202421", use_live_api=False)
        assert all("summary" in a or "title" in a for a in alerts)


# ──────────────────────────────────────────────
# Tool: prioritize_interactions
# ──────────────────────────────────────────────

class TestPrioritizeInteractions:
    def test_critical_comes_first(self):
        interactions = [
            {"severity": "MODERATE", "drug_1_name": "A", "drug_2_name": "B"},
            {"severity": "CRITICAL", "drug_1_name": "C", "drug_2_name": "D"},
            {"severity": "MAJOR",    "drug_1_name": "E", "drug_2_name": "F"},
        ]
        result = tool_prioritize_interactions(interactions)
        assert result[0]["severity"] == "CRITICAL"
        assert result[1]["severity"] == "MAJOR"
        assert result[2]["severity"] == "MODERATE"

    def test_empty_list(self):
        assert tool_prioritize_interactions([]) == []

    def test_order_preserves_same_severity(self):
        interactions = [
            {"severity": "MAJOR", "drug_1_name": "A", "drug_2_name": "B"},
            {"severity": "MAJOR", "drug_1_name": "C", "drug_2_name": "D"},
        ]
        result = tool_prioritize_interactions(interactions)
        assert len(result) == 2
        assert all(r["severity"] == "MAJOR" for r in result)


# ──────────────────────────────────────────────
# Tool: generate_report
# ──────────────────────────────────────────────

class TestGenerateReport:
    def _sample_report(self):
        patient = {"name": "Patient A", "mrn": "TEST-001"}
        meds = [
            {"name": "Warfarin", "rxcui": "202421", "found": True},
            {"name": "Amiodarone", "rxcui": "703402", "found": True},
        ]
        interactions = [
            {"severity": "CRITICAL", "drug_1_rxcui": "202421", "drug_2_rxcui": "703402",
             "drug_1_name": "Warfarin", "drug_2_name": "Amiodarone",
             "management": "Reduce warfarin dose.", "clinical_effects": ["Bleeding"]},
        ]
        fda_alerts = [{"alert_type": "MedWatch", "title": "Warfarin test alert", "medication": "Warfarin"}]
        unknown = ["herbal supplement"]
        return tool_generate_report(patient, meds, interactions, fda_alerts, unknown)

    def test_report_structure(self):
        report = self._sample_report()
        for key in ["patient_info", "drug_interactions", "overall_risk_level",
                    "interaction_summary", "action_items", "fda_safety_alerts"]:
            assert key in report, f"Missing key: {key}"

    def test_critical_interaction_yields_critical_risk(self):
        report = self._sample_report()
        assert report["overall_risk_level"] == "CRITICAL"

    def test_action_items_not_empty(self):
        report = self._sample_report()
        assert len(report["action_items"]) >= 1

    def test_unrecognized_meds_in_report(self):
        report = self._sample_report()
        assert "herbal supplement" in report.get("unrecognized_medications", [])

    def test_low_risk_with_no_interactions(self):
        report = tool_generate_report({"name": "X"}, [], [], [], [])
        assert report["overall_risk_level"] == "LOW"

    def test_interaction_count_matches(self):
        report = self._sample_report()
        assert report["interaction_summary"]["total_interactions"] == 1
        assert report["interaction_summary"]["critical"] == 1


# ──────────────────────────────────────────────
# Agent: Full End-to-End
# ──────────────────────────────────────────────

class TestMedReconcileAgentEndToEnd:
    def test_demo_run_completes(self):
        from agent import DEMO_PATIENT, DEMO_MEDICATIONS
        agent = MedReconcileAgent(use_live_api=False, verbose=False)
        report = agent.run(patient_info=DEMO_PATIENT, medication_list=DEMO_MEDICATIONS)
        assert "overall_risk_level" in report
        assert "drug_interactions" in report

    def test_demo_detects_critical_interaction(self):
        """warfarin + amiodarone is a CRITICAL interaction."""
        from agent import DEMO_PATIENT, DEMO_MEDICATIONS
        agent = MedReconcileAgent(use_live_api=False, verbose=False)
        report = agent.run(patient_info=DEMO_PATIENT, medication_list=DEMO_MEDICATIONS)
        severities = [ix["severity"] for ix in report["drug_interactions"]]
        assert "CRITICAL" in severities, f"Expected CRITICAL in {severities}"

    def test_demo_overall_risk_critical(self):
        from agent import DEMO_PATIENT, DEMO_MEDICATIONS
        agent = MedReconcileAgent(use_live_api=False, verbose=False)
        report = agent.run(patient_info=DEMO_PATIENT, medication_list=DEMO_MEDICATIONS)
        assert report["overall_risk_level"] == "CRITICAL"

    def test_unrecognized_meds_flagged(self):
        from agent import DEMO_PATIENT
        agent = MedReconcileAgent(use_live_api=False, verbose=False)
        report = agent.run(
            patient_info=DEMO_PATIENT,
            medication_list=["warfarin", "herbal supplement", "mystery pill"],
        )
        assert "herbal supplement" in report["unrecognized_medications"]
        assert "mystery pill" in report["unrecognized_medications"]

    def test_single_medication_no_interactions(self):
        agent = MedReconcileAgent(use_live_api=False, verbose=False)
        report = agent.run({"name": "Patient B"}, ["metformin"])
        assert report["interaction_summary"]["total_interactions"] == 0
        assert report["overall_risk_level"] in ("LOW", "MODERATE")

    def test_report_has_metadata(self):
        from agent import DEMO_PATIENT, DEMO_MEDICATIONS
        agent = MedReconcileAgent(use_live_api=False, verbose=False)
        report = agent.run(patient_info=DEMO_PATIENT, medication_list=DEMO_MEDICATIONS)
        meta = report.get("report_metadata", {})
        assert "generated_at" in meta
        assert "agent_version" in meta

    def test_empty_medication_list(self):
        agent = MedReconcileAgent(use_live_api=False, verbose=False)
        report = agent.run({"name": "Patient C"}, [])
        assert report["interaction_summary"]["total_interactions"] == 0
        assert report["overall_risk_level"] == "LOW"

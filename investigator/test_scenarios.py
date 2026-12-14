import json
import unittest
from pathlib import Path

from app.services.hypothesis_engine import generate_hypotheses


SCENARIOS = {
    "inventory_http_500": {
        "expected_status": "suspected",
        "evidence": [{"type": "failed_server_span", "service": "inventory-service", "operation": "POST /inventory/check", "finding": "HTTP 500 response", "trace_id": "trace-1"}],
    },
    "database_acquisition_timeout": {
        "expected_status": "strongly_supported",
        "evidence": [{"type": "application_exception", "service": "inventory-service", "operation": "POST /inventory/check", "error_type": "TimeoutError", "error_message": "Database connection acquisition timed out", "finding": "TimeoutError: Database connection acquisition timed out"}],
    },
    "database_pool_exhaustion": {
        "expected_status": "strongly_supported",
        "evidence": [{"type": "database_pool_metric", "service": "inventory-service", "finding": "Database pool waiting=18, active=20, limit=20"}],
    },
    "database_unavailable": {
        "expected_status": "suspected",
        "evidence": [{"type": "application_exception", "service": "inventory-service", "error_type": "ConnectionRefusedError", "error_message": "Database unavailable: connection refused", "finding": "Database unavailable: connection refused"}],
    },
    "payment_http_500": {
        "expected_status": "suspected",
        "evidence": [{"type": "failed_server_span", "service": "payment-service", "operation": "POST /payments", "finding": "HTTP 500 response", "trace_id": "trace-4"}],
    },
    "missing_traces": {
        "expected_status": "undetermined",
        "evidence": [],
    },
    "healthy": {
        "expected_status": "undetermined",
        "evidence": [],
    },
    "no_traffic": {
        "expected_status": "undetermined",
        "evidence": [],
    },
    "simultaneous_failures": {
        "expected_status": "suspected",
        "evidence": [
            {"type": "failed_server_span", "service": "inventory-service", "operation": "POST /inventory/check", "finding": "HTTP 500 response", "trace_id": "trace-5"},
            {"type": "failed_server_span", "service": "payment-service", "operation": "POST /payments", "finding": "HTTP 500 response", "trace_id": "trace-6"},
        ],
    },
}


def classify_scenario(scenario):
    hypotheses = generate_hypotheses(scenario["evidence"])
    kinds = {hypothesis["kind"] for hypothesis in hypotheses}
    if "insufficient_evidence" in kinds:
        return "undetermined"
    if "database_pool_exhaustion" in kinds:
        return "strongly_supported"
    if "database_connection_timeout" in kinds:
        return "strongly_supported"
    if "database_unavailable" in kinds:
        return "suspected"
    if "failed_server_span" in kinds or "direct_service_failure" in kinds:
        return "suspected"
    if "service_errors" in kinds:
        return "suspected"
    return "undetermined"


class RCARegressionTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        report = {"scenarios": []}
        for name, scenario in SCENARIOS.items():
            actual = classify_scenario(scenario)
            report["scenarios"].append({
                "scenario": name,
                "expected": scenario["expected_status"],
                "actual": actual,
                "passed": actual == scenario["expected_status"],
            })
        output = Path(__file__).with_name("rca_scenario_report.json")
        output.write_text(json.dumps(report, indent=2), encoding="utf-8")

    def test_all_scenario_classifications(self):
        failures = []
        for name, scenario in SCENARIOS.items():
            actual = classify_scenario(scenario)
            if actual != scenario["expected_status"]:
                failures.append((name, scenario["expected_status"], actual))
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()

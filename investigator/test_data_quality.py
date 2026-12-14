import unittest

from app.services.trace_analyzer import analyze_trace, is_failed_span
from app.services.hypothesis_engine import generate_hypotheses
from app.services.confidence import score_hypotheses


class RCADataQualityTests(unittest.TestCase):
    def test_http_status_attribute_is_recognized_as_failed(self):
        span = {
            "span_id": "1",
            "parent_span_id": None,
            "trace_id": "trace-1",
            "service": "inventory-service",
            "name": "POST /inventory/check",
            "kind": "SPAN_KIND_SERVER",
            "duration_ms": 23,
            "http_status_code": 500,
            "span_status": "STATUS_CODE_ERROR",
        }
        self.assertTrue(is_failed_span(span))
        analysis = analyze_trace([span])
        self.assertEqual(analysis["failed_traces"], 1)
        self.assertEqual(len(analysis["failed_spans"]), 1)

    def test_missing_duration_is_unavailable_not_zero(self):
        span = {
            "span_id": "1",
            "parent_span_id": None,
            "trace_id": "trace-1",
            "service": "inventory-service",
            "name": "POST /inventory/check",
            "kind": "SPAN_KIND_SERVER",
            "duration_ms": None,
            "http_status_code": None,
            "span_status": None,
        }
        analysis = analyze_trace([span])
        self.assertIsNone(analysis["longest_trace_duration_ms"])

    def test_timeout_hypothesis_is_not_pool_exhaustion(self):
        evidence = [{
            "type": "application_exception",
            "service": "inventory-service",
            "operation": "POST /inventory/check",
            "error_type": "TimeoutError",
            "error_message": "Database connection acquisition timed out",
            "finding": "TimeoutError: Database connection acquisition timed out",
        }]
        hypotheses = generate_hypotheses(evidence)
        timeout = [item for item in hypotheses if item["kind"] == "database_connection_timeout"]
        pool = [item for item in hypotheses if item["kind"] == "database_pool_exhaustion"]
        self.assertEqual(len(timeout), 1)
        self.assertEqual(pool, [])
        self.assertIn("Database pool", " ".join(timeout[0]["missing_evidence"]))

    def test_duplicate_direct_failure_hypotheses_are_consolidated(self):
        evidence = [
            {
                "type": "failed_server_span",
                "service": "payment-service",
                "operation": "POST /payments",
                "finding": "HTTP 500 response",
                "trace_id": "trace-1",
            },
            {
                "type": "failed_server_span",
                "service": "payment-service",
                "operation": "POST /payments",
                "finding": "HTTP 500 response",
                "trace_id": "trace-2",
            },
        ]
        hypotheses = generate_hypotheses(evidence)
        direct = [item for item in hypotheses if item["kind"] == "direct_service_failure"]
        self.assertEqual(len(direct), 1)
        self.assertEqual(len(direct[0]["supporting_evidence"]), 2)

    def test_confidence_uses_hypothesis_specific_evidence(self):
        timeout_hypothesis = {
            "service": "inventory-service",
            "kind": "database_connection_timeout",
            "supporting_evidence": [{
                "type": "application_exception",
            }],
            "contradicting_evidence": [],
            "evidence": [{"type": "application_exception"}],
        }
        scored = score_hypotheses([timeout_hypothesis], {})
        self.assertEqual(scored[0]["confidence"]["score"], 40)


if __name__ == "__main__":
    unittest.main()

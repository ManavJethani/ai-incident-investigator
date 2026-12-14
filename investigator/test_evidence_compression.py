import unittest

from app.services.evidence_compressor import compress_evidence


class EvidenceCompressionTests(unittest.TestCase):
    def test_compresses_repetitive_logs_and_traces(self):
        investigation = {
            "service": "payment-service",
            "window_minutes": 5,
            "metrics": {
                "request_count": 124,
                "http_5xx_count": 21,
                "application_error_count": 21,
                "error_rate": 0.1693548387,
                "p95_latency_seconds": 0.027,
            },
            "logs": {
                "total_errors": 30,
                "entries": [
                    {"message": "Payment gateway timeout", "trace_id": f"trace-{i}"}
                    for i in range(30)
                ],
            },
            "log_analysis": {
                "total_error_logs": 30,
                "dominant_error_type": "TimeoutError",
                "dominant_error_message": "Payment gateway timeout",
                "dominant_operation": "POST /payments",
                "messages": {"Payment gateway timeout": 30},
            },
            "trace_summary": {
                "total_traces": 72,
                "failed_traces": 23,
                "slow_traces": 2,
            },
            "dependency_map": {
                "failed_spans": [
                    {"service": "payment-service", "name": "POST /payments", "http_status_code": 500}
                    for _ in range(72)
                ],
            },
            "correlation": {"correlation_coverage": 0.933},
            "rca": {
                "root_cause_status": "suspected",
                "suspected_root_cause_service": "payment-service",
                "technical_root_cause": {"description": "Payment gateway timeout", "status": "suspected"},
                "service_attribution_confidence": {"score": 75, "level": "high"},
                "technical_root_cause_confidence": {"score": 50, "level": "medium"},
                "limitations": ["Gateway availability unavailable"],
                "impact": {"affected_services": ["api-gateway", "payment-service"]},
            },
            "ranked_hypotheses": [{
                "kind": "payment_gateway_timeout",
                "confidence": {"level": "medium"},
                "supporting_evidence": [{"finding": "TimeoutError"}, {"finding": "HTTP 500"}],
            }],
        }

        compact = compress_evidence(investigation)

        self.assertEqual(compact["metrics"]["requests"], 124)
        self.assertEqual(compact["metrics"]["http_5xx"], 21)
        self.assertEqual(compact["errors"]["count"], 30)
        self.assertLessEqual(len(compact["errors"]["representative_samples"]), 3)
        self.assertEqual(compact["traces"]["total"], 72)
        self.assertEqual(compact["traces"]["failed"], 23)
        self.assertLessEqual(len(compact["traces"]["relevant_failures"]), 3)
        self.assertLessEqual(len(compact["hypotheses"]), 2)
        self.assertNotIn("entries", compact)
        self.assertNotIn("trace_analysis", compact)


if __name__ == "__main__":
    unittest.main()

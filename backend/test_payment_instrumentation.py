import os
import unittest
from fastapi.testclient import TestClient

os.environ.setdefault("SERVICE_NAME", "payment-service")
os.environ.setdefault("PORT", "8002")

import service


class PaymentInstrumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(service.app)

    def setUp(self):
        service.reset_fault()

    def tearDown(self):
        service.reset_fault()

    def test_payment_http_500_has_structured_context(self):
        service.fault_config["error_rate"] = 1
        with service.tracer.start_as_current_span("test-payment-request"):
            response = self.client.post("/payments", json={"order_id": "test-order"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"], "Payment gateway timeout")


if __name__ == "__main__":
    unittest.main()

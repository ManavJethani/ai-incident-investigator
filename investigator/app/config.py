"""Application configuration."""
import os

PROMETHEUS_URL = os.getenv(
    "PROMETHEUS_URL",
    "http://prometheus:9090"
)

LOKI_URL = os.getenv(
    "LOKI_URL",
    "http://loki:3100"
)

TEMPO_URL = os.getenv(
    "TEMPO_URL",
    "http://tempo:3200"
)

TEST_MODE = os.getenv("INVESTIGATION_TEST_MODE", "false").lower() == "true"
TEST_DEFAULT_WINDOW_MINUTES = max(
    1,
    min(int(os.getenv("INVESTIGATION_TEST_WINDOW_MINUTES", "2") or "2"), 60),
)

ALLOWED_SERVICES = {
    "api-gateway",
    "order-service",
    "payment-service",
    "inventory-service",
}
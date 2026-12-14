import os

SERVICES = [
    "api-gateway",
    "order-service",
    "inventory-service",
    "payment-service",
]

SERVICE_DEPENDENCIES = {
    "api-gateway": ["order-service"],
    "order-service": ["inventory-service", "payment-service"],
    "inventory-service": [],
    "payment-service": [],
}

PROMETHEUS_URL = os.getenv(
    "PROMETHEUS_URL",
    "http://localhost:9090"
)

ERROR_RATE_THRESHOLD = 0.05  # 5%
P95_LATENCY_THRESHOLD_SECONDS = 1.0
DETECTION_WINDOW = "2m"
DETECTION_INTERVAL_SECONDS = int(os.getenv("DETECTION_INTERVAL_SECONDS", "15"))
INVESTIGATION_COOLDOWN_SECONDS = int(
    os.getenv("INVESTIGATION_COOLDOWN_SECONDS", "300")
)
INVESTIGATION_RETRY_MAX_SECONDS = int(
    os.getenv("INVESTIGATION_RETRY_MAX_SECONDS", "3600")
)
INCIDENT_DB_PATH = os.getenv("INCIDENT_DB_PATH", "/data/incidents.db")
AGENT_URL = os.getenv("AGENT_URL", "http://agent:8011")

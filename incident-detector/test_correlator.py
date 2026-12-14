
from app.correlator import IncidentCorrelator

detector_output = {
    "services": [
        {"service": "api-gateway", "status": "unhealthy"},
        {"service": "order-service", "status": "unhealthy"},
        {"service": "inventory-service", "status": "unhealthy"},
        {"service": "payment-service", "status": "healthy"},
    ]
}

correlator = IncidentCorrelator()
result = correlator.correlate(detector_output)

print(result)

assert result["incident_count"] == 1
assert result["incidents"][0]["suspected_root_cause"] == "inventory-service"
assert set(result["incidents"][0]["affected_services"]) == {
    "api-gateway",
    "order-service",
}

print("All correlation tests passed!")

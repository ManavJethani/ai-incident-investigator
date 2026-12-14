
import math
import requests

from app.rules import (
    SERVICES,
    PROMETHEUS_URL,
    ERROR_RATE_THRESHOLD,
    P95_LATENCY_THRESHOLD_SECONDS,
    DETECTION_WINDOW,
)


class IncidentDetector:

    def __init__(self):
        self.session = requests.Session()

    def query_prometheus(self, query):
        response = self.session.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": query},
            timeout=10,
        )
        response.raise_for_status()

        payload = response.json()

        if payload.get("status") != "success":
            raise RuntimeError("Prometheus query was unsuccessful")

        return payload["data"]["result"]

    @staticmethod
    def parse_value(raw_value):
        value = float(raw_value)
        return value if math.isfinite(value) else None

    def vector_by_service(self, query):
        results = self.query_prometheus(query)

        return {
            item["metric"].get("service"): self.parse_value(
                item["value"][1]
            )
            for item in results
            if item["metric"].get("service")
        }

    def detect(self):

        service_regex = "|".join(SERVICES)

        # Prometheus scrape availability
        availability = {
            item["metric"]["job"]: self.parse_value(item["value"][1])
            for item in self.query_prometheus("up")
            if item["metric"].get("job") in SERVICES
        }

        # Total HTTP requests during the detection window.
        request_query = (
            f'sum by (service) '
            f'(increase(http_requests_total{{'
            f'service=~"{service_regex}",'
            f'endpoint!="/metrics"'
            f'}}[{DETECTION_WINDOW}]))'
        )

        request_counts = self.vector_by_service(request_query)

        # HTTP 5xx responses during the detection window.
        error_query = (
            f'sum by (service) '
            f'(increase(http_requests_total{{'
            f'service=~"{service_regex}",'
            f'status=~"5..",'
            f'endpoint!="/metrics"'
            f'}}[{DETECTION_WINDOW}]))'
        )

        error_counts = self.vector_by_service(error_query)

        # P95 latency
        latency_query = (
            f'histogram_quantile(0.95, '
            f'sum by (service, le) '
            f'(rate(http_request_duration_seconds_bucket{{'
            f'service=~"{service_regex}",'
            f'endpoint!="/metrics"'
            f'}}[{DETECTION_WINDOW}])))'
        )

        latencies = self.vector_by_service(latency_query)

        incidents = []
        service_status = []

        for service in SERVICES:

            is_available = availability.get(service)
            request_count = request_counts.get(service)
            error_count = error_counts.get(service, 0.0)
            p95 = latencies.get(service)

            reasons = []
            telemetry_gaps = []

            # Availability
            if is_available is None:
                reasons.append("Prometheus target missing")
            elif is_available == 0:
                reasons.append("Prometheus scrape unavailable")

            # Request count and error ratio
            if request_count is None:
                telemetry_gaps.append("Request count unavailable")

            if (
                request_count is not None
                and request_count > 0
                and error_count is not None
            ):
                error_ratio = error_count / request_count
            else:
                error_ratio = None

            if (
                error_ratio is not None
                and error_ratio > ERROR_RATE_THRESHOLD
            ):
                reasons.append(
                    f"HTTP 5xx error ratio is {error_ratio:.1%}"
                )

            # Latency
            if p95 is None:
                telemetry_gaps.append("P95 latency unavailable")
            elif p95 > P95_LATENCY_THRESHOLD_SECONDS:
                reasons.append(f"P95 latency is {p95:.2f}s")

            # Determine status
            if reasons:
                status = "unhealthy"
            elif request_count is None:
                status = "unknown"
            elif request_count == 0:
                status = "unknown"
                telemetry_gaps.append("No business traffic observed")
            elif telemetry_gaps:
                status = "unknown"
            else:
                status = "healthy"

            result = {
                "service": service,
                "status": status,
                "request_count": (
                    round(request_count, 2)
                    if request_count is not None else None
                ),
                "error_count": (
                    round(error_count, 2)
                    if error_count is not None else None
                ),
                "error_ratio": (
                    round(error_ratio, 4)
                    if error_ratio is not None else None
                ),
                "p95_latency_seconds": (
                    round(p95, 4) if p95 is not None else None
                ),
                "reasons": reasons,
                "telemetry_gaps": telemetry_gaps,
            }

            service_status.append(result)

            if status == "unhealthy":
                incidents.append(result)

        return {
            "detected": len(incidents) > 0,
            "incident_count": len(incidents),
            "incidents": incidents,
            "services": service_status,
        }

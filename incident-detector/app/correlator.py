
from app.rules import SERVICE_DEPENDENCIES


class IncidentCorrelator:

    def __init__(self):
        self.dependencies = SERVICE_DEPENDENCIES

    def correlate(self, detection_result):
        services = detection_result.get("services", [])

        unhealthy_services = {
            item["service"]: item
            for item in services
            if item["status"] == "unhealthy"
        }

        # A service is a candidate root cause if it is unhealthy
        # and has no unhealthy downstream dependency.
        root_cause_candidates = []

        for service in unhealthy_services:
            unhealthy_downstream = [
                dependency
                for dependency in self.dependencies.get(service, [])
                if dependency in unhealthy_services
            ]

            if not unhealthy_downstream:
                root_cause_candidates.append(service)

        # Find upstream services affected by each candidate.
        incidents = []

        for root_cause in root_cause_candidates:
            affected_services = []

            for service in unhealthy_services:
                if service == root_cause:
                    continue

                if self._depends_on(service, root_cause):
                    affected_services.append(service)

            incidents.append({
                "suspected_root_cause": root_cause,
                "root_cause_confidence": "candidate",
                "affected_services": affected_services,
                "evidence": unhealthy_services[root_cause],
            })

        return {
            "incident_count": len(incidents),
            "incidents": incidents,
            "unclassified_unhealthy_services": [
                service
                for service in unhealthy_services
                if not any(
                    service == incident["suspected_root_cause"]
                    or service in incident["affected_services"]
                    for incident in incidents
                )
            ],
        }

    def _depends_on(self, service, target, visited=None):
        if visited is None:
            visited = set()

        if service in visited:
            return False

        visited.add(service)

        for dependency in self.dependencies.get(service, []):
            if dependency == target:
                return True

            if self._depends_on(dependency, target, visited):
                return True

        return False

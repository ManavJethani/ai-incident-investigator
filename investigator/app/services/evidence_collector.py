"""Collect normalized telemetry evidence without drawing conclusions."""

import asyncio
from datetime import datetime, timezone

from app.clients.loki import search_logs
from app.clients.prometheus import get_service_metrics
from app.clients.tempo import search_traces


SOURCE_NAMES = ("metrics", "logs", "traces")


class EvidenceCollector:
    """Retrieve telemetry concurrently and preserve source availability."""

    async def collect(self, service: str, window_minutes: int) -> dict:
        results = await asyncio.gather(
            get_service_metrics(service, window_minutes),
            search_logs(service, window_minutes),
            search_traces(service, window_minutes),
            return_exceptions=True,
        )

        sources = {}
        errors = {}

        for source_name, result in zip(SOURCE_NAMES, results):
            if isinstance(result, Exception):
                message = str(result)
                sources[source_name] = {
                    "available": False,
                    "data": None,
                    "error": message,
                }
                errors[source_name] = message
            else:
                if result is None:
                    sources[source_name] = {
                        "available": False,
                        "data": None,
                        "error": "Source returned no data",
                    }
                    errors[source_name] = "Source returned no data"
                else:
                    sources[source_name] = {
                        "available": True,
                        "data": result,
                        "error": None,
                    }

        return {
            "service": service,
            "window_minutes": window_minutes,
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "sources": sources,
            "source_errors": errors,
        }

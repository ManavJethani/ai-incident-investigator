"""Tempo API client."""
from datetime import datetime, timezone, timedelta

import httpx

from app.config import TEMPO_URL


def get_attribute(attributes, key):
    """Extract an OpenTelemetry attribute value."""

    for attribute in attributes or []:
        if attribute.get("key") == key:
            value = attribute.get("value", {})

            for value_type in (
                "stringValue",
                "intValue",
                "doubleValue",
                "boolValue",
            ):
                if value_type in value:
                    return value[value_type]

    return None


def normalize_trace(trace_data):
    """
    Convert Tempo's OTLP trace response into
    a flat list of normalized spans.
    """

    normalized_spans = []

    for batch in trace_data.get("batches", []):
        resource_attributes = batch.get(
            "resource", {}
        ).get("attributes", [])

        service = get_attribute(
            resource_attributes,
            "service.name"
        ) or "unknown"

        for scope in batch.get("scopeSpans", []):
            for span in scope.get("spans", []):
                start = int(span["startTimeUnixNano"])
                end = int(span["endTimeUnixNano"])
                duration_ms = (end - start) / 1_000_000

                normalized_spans.append({
                    "service": service,
                    "name": span.get("name"),
                    "span_id": span.get("spanId"),
                    "parent_span_id": span.get("parentSpanId"),
                    "trace_id": span.get("traceId"),
                    "kind": span.get("kind"),
                    "duration_ms": round(duration_ms, 2),
                    "start_time_ns": start,
                    "end_time_ns": end,
                    "http_route": get_attribute(
                        span.get("attributes"),
                        "http.route"
                    ),
                    "http_status_code": (
                        get_attribute(span.get("attributes"), "http.status_code")
                        or get_attribute(span.get("attributes"), "http.response.status_code")
                        or get_attribute(span.get("attributes"), "status_code")
                    ),
                    "span_status": span.get("status", {}).get("code"),
                    "error": get_attribute(
                        span.get("attributes"),
                        "error"
                    ),
                    "error_type": (
                        get_attribute(span.get("attributes"), "error.type")
                        or get_attribute(span.get("attributes"), "exception.type")
                    ),
                    "error_message": (
                        get_attribute(span.get("attributes"), "exception.message")
                        or get_attribute(span.get("attributes"), "error.message")
                    ),
                })

    return normalized_spans


async def get_trace_details(trace_id: str):
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{TEMPO_URL}/api/traces/{trace_id}"
        )
        response.raise_for_status()
        trace_data = response.json()

    return normalize_trace(trace_data)


async def search_traces(
    service: str,
    window_minutes: int
):

    end = datetime.now(timezone.utc)

    start = end - timedelta(
        minutes=window_minutes
    )

    params = {
        "tags": f"service.name={service}",
        "start": int(start.timestamp()),
        "end": int(end.timestamp()),
        "limit": 100,
    }

    async with httpx.AsyncClient(timeout=20) as client:

        response = await client.get(
            f"{TEMPO_URL}/api/search",
            params=params
        )

        response.raise_for_status()

        data = response.json()

    traces = []

    for trace in data.get("traces", []):

        duration_ms = float(
            trace.get("durationMs", 0)
        )

        traces.append({
            "trace_id": trace.get("traceID"),
            "root_service": trace.get("rootServiceName"),
            "root_operation": trace.get("rootTraceName"),
            "duration_ms": duration_ms,
        })

    slow_traces = [
        trace for trace in traces
        if trace["duration_ms"] >= 1000
    ]

    return {
        "total_traces": len(traces),
        "slow_traces": len(slow_traces),
        "traces": traces,
    }

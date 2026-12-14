import os
import time
from datetime import datetime, timedelta, timezone

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
LOKI_URL = os.getenv("LOKI_URL", "http://loki:3100")
TEMPO_URL = os.getenv("TEMPO_URL", "http://tempo:3200")
INVESTIGATOR_URL = os.getenv(
    "INVESTIGATOR_URL",
    "http://investigator:8010",
)

# Adapt these expressions to the exact metric names and labels
# already used by investigator/app/clients/prometheus.py.
REQUEST_COUNT_QUERY = os.getenv(
    "REQUEST_COUNT_QUERY",
    'sum(increase(http_requests_total{{service="{service}"}}[{window_minutes}m]))',
)

REQUEST_RATE_QUERY = os.getenv(
    "REQUEST_RATE_QUERY",
    'sum(rate(http_requests_total{{service="{service}"}}[{window_minutes}m]))',
)

HTTP_5XX_COUNT_QUERY = os.getenv(
    "HTTP_5XX_COUNT_QUERY",
    'sum(increase(http_requests_total{{service="{service}",status=~"5.."}}[{window_minutes}m]))',
)

APPLICATION_ERROR_COUNT_QUERY = os.getenv(
    "APPLICATION_ERROR_COUNT_QUERY",
    'sum(increase(application_errors_total{{service="{service}"}}[{window_minutes}m]))',
)

ERROR_COUNT_QUERY = HTTP_5XX_COUNT_QUERY

P50_QUERY = os.getenv(
    "P50_QUERY",
    'histogram_quantile(0.50, sum by (le) '
    '(rate(http_request_duration_seconds_bucket{{service="{service}"}}[{window_minutes}m])))',
)

P95_QUERY = os.getenv(
    "P95_QUERY",
    'histogram_quantile(0.95, sum by (le) '
    '(rate(http_request_duration_seconds_bucket{{service="{service}"}}[{window_minutes}m])))',
)

DB_POOL_ACTIVE_QUERY = os.getenv("DB_POOL_ACTIVE_QUERY", 'sum(database_pool_active_connections{{service="{service}"}})')
DB_POOL_IDLE_QUERY = os.getenv("DB_POOL_IDLE_QUERY", 'sum(database_pool_idle_connections{{service="{service}"}})')
DB_POOL_MAX_QUERY = os.getenv("DB_POOL_MAX_QUERY", 'sum(database_pool_max_connections{{service="{service}"}})')
DB_POOL_PENDING_QUERY = os.getenv("DB_POOL_PENDING_QUERY", 'sum(database_pool_pending_requests{{service="{service}"}})')
DB_ACQUISITION_TIMEOUT_QUERY = os.getenv("DB_ACQUISITION_TIMEOUT_QUERY", 'sum(increase(database_connection_acquisition_timeout_total{{service="{service}"}}[{window_minutes}m]))')
DB_AVAILABLE_QUERY = os.getenv("DB_AVAILABLE_QUERY", 'max(database_available{{service="{service}"}})')

P99_QUERY = os.getenv(
    "P99_QUERY",
    'histogram_quantile(0.99, sum by (le) '
    '(rate(http_request_duration_seconds_bucket{{service="{service}"}}[{window_minutes}m])))',
)

mcp = FastMCP(
    "incident-telemetry",
    host=os.getenv("FASTMCP_HOST", "0.0.0.0"),
    port=int(os.getenv("FASTMCP_PORT", "8000")),
    transport_security=TransportSecuritySettings(
        allowed_hosts=[
            "mcp-server:8000",
            "localhost:8020",
            "127.0.0.1:8020",
        ],
    ),
)


async def prometheus_query(client: httpx.AsyncClient, query: str):
    response = await client.get(
        f"{PROMETHEUS_URL}/api/v1/query",
        params={"query": query},
    )
    response.raise_for_status()
    payload = response.json()

    if payload.get("status") != "success":
        raise RuntimeError(f"Prometheus query failed: {payload}")

    return payload.get("data", {}).get("result", [])


@mcp.tool()
async def get_service_metrics(service: str, window_minutes: int = 15) -> dict:
    """Get request rate, error count and p95 latency for a service.

    Use this tool to inspect service-level metrics during an incident.
    """
    if not service or not service.strip():
        raise ValueError("service is required")
    if not 1 <= window_minutes <= 60:
        raise ValueError("window_minutes must be between 1 and 60")

    queries = {
        "request_count": REQUEST_COUNT_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "request_rate": REQUEST_RATE_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "http_5xx_count": HTTP_5XX_COUNT_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "application_error_count": APPLICATION_ERROR_COUNT_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "error_count": ERROR_COUNT_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "p50_latency_seconds": P50_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "p95_latency_seconds": P95_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "p99_latency_seconds": P99_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "db_pool_active": DB_POOL_ACTIVE_QUERY.format(service=service),
        "db_pool_idle": DB_POOL_IDLE_QUERY.format(service=service),
        "db_pool_max": DB_POOL_MAX_QUERY.format(service=service),
        "db_pool_pending": DB_POOL_PENDING_QUERY.format(service=service),
        "db_acquisition_timeout_count": DB_ACQUISITION_TIMEOUT_QUERY.format(
            service=service,
            window_minutes=window_minutes,
        ),
        "database_available": DB_AVAILABLE_QUERY.format(service=service),
    }

    async with httpx.AsyncClient(timeout=15) as client:
        results = await __import__("asyncio").gather(
            *[
                prometheus_query(client, query)
                for query in queries.values()
            ],
            return_exceptions=True,
        )

    output = {}
    for name, result in zip(queries.keys(), results):
        if isinstance(result, Exception):
            output[name] = {
                "value": None,
                "error": str(result),
            }
            continue

        if not result:
            output[name] = {"value": None, "note": "No data returned"}
            continue

        raw_value = result[0].get("value", [None, None])[1]
        try:
            value = float(raw_value)
            if value != value or value in (float("inf"), float("-inf")):
                value = None
        except (TypeError, ValueError):
            value = None

        output[name] = {"value": value}

    request_count = (
        output["request_count"].get("value")
        if "request_count" in output
        else None
    )
    error_count = (
        output["error_count"].get("value")
        if "error_count" in output
        else None
    )
    error_rate = (
        error_count / request_count
        if request_count is not None
        and request_count > 0
        and error_count is not None
        else None
    )

    return {
        "service": service,
        "window_minutes": window_minutes,
        "metrics": output,
        "derived": {
            "error_rate": error_rate,
        },
    }


@mcp.tool()
async def search_service_logs(
    service: str,
    window_minutes: int = 15,
    limit: int = 100,
) -> dict:
    """Search recent application error logs for a service in Loki."""
    if not service or not service.strip():
        raise ValueError("service is required")
    if not 1 <= window_minutes <= 60:
        raise ValueError("window_minutes must be between 1 and 60")
    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    end_ns = time.time_ns()
    start_ns = end_ns - window_minutes * 60 * 1_000_000_000

    # Matches the Docker/Loki label and JSON fields used in this project.
    log_query = f'{{job="docker"}} | json | service="{service}" | level="ERROR"'

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{LOKI_URL}/loki/api/v1/query_range",
            params={
                "query": log_query,
                "start": str(start_ns),
                "end": str(end_ns),
                "limit": str(limit),
                "direction": "backward",
            },
        )
        response.raise_for_status()
        payload = response.json()

    streams = payload.get("data", {}).get("result", [])
    entries = []

    for stream in streams:
        labels = stream.get("stream", {})
        for timestamp, line in stream.get("values", []):
            entries.append({
                "timestamp": timestamp,
                "line": line,
                "labels": labels,
            })

    return {
        "service": service,
        "window_minutes": window_minutes,
        "total_errors": len(entries),
        "entries": entries,
    }


@mcp.tool()
async def search_service_traces(
    service: str,
    window_minutes: int = 15,
    limit: int = 20,
) -> dict:
    """Search Tempo for distributed traces involving a service."""
    if not service or not service.strip():
        raise ValueError("service is required")
    if not 1 <= window_minutes <= 60:
        raise ValueError("window_minutes must be between 1 and 60")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")

    end = int(time.time())
    start = end - window_minutes * 60

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{TEMPO_URL}/api/search",
            params={
                "tags": f"service.name={service}",
                "start": start,
                "end": end,
                "limit": limit,
            },
        )
        response.raise_for_status()
        payload = response.json()

    traces = []
    for trace in payload.get("traces", []):
        root_name = trace.get("rootTraceName", "")

        # Ignore monitoring and health-check traces.
        if any(
            endpoint in root_name.lower()
            for endpoint in ("/metrics", "/health")
        ):
            continue

        traces.append({
            "trace_id": trace.get("traceID"),
            "root_service_name": trace.get("rootServiceName"),
            "root_trace_name": root_name,
            "duration_ms": trace.get("durationMs"),
            "start_time": trace.get("startTime"),
        })

    return {
        "service": service,
        "window_minutes": window_minutes,
        "total_traces": len(traces),
        "traces": traces,
    }


@mcp.tool()
async def run_deterministic_investigation(
    service: str,
    window_minutes: int = 15,
) -> dict:
    """Run deterministic incident investigation using metrics, logs, traces, and trace correlation."""
    if not service or not service.strip():
        raise ValueError("service is required")
    if not 1 <= window_minutes <= 60:
        raise ValueError("window_minutes must be between 1 and 60")

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{INVESTIGATOR_URL}/investigate",
            json={
                "service": service,
                "window_minutes": window_minutes,
            },
        )
        response.raise_for_status()
        payload = response.json()

    rca = payload.get("rca") or {}
    compact_rca = {
        "root_cause_status": rca.get("root_cause_status"),
        "suspected_root_cause_service": rca.get("suspected_root_cause_service"),
        "failure": rca.get("failure"),
        "technical_root_cause": rca.get("technical_root_cause"),
        "service_attribution_confidence": rca.get("service_attribution_confidence"),
        "technical_root_cause_confidence": rca.get("technical_root_cause_confidence"),
        "limitations": rca.get("limitations") or [],
        "impact": rca.get("impact") or {},
        "recommendations": rca.get("recommendations") or [],
    }

    ranked_hypotheses = payload.get("ranked_hypotheses") or []
    hypotheses = []
    for hypothesis in ranked_hypotheses[:2]:
        supporting = []
        for evidence in hypothesis.get("evidence") or []:
            finding = evidence.get("finding") or evidence.get("summary")
            if finding and finding not in supporting:
                supporting.append(finding)
            if len(supporting) >= 3:
                break
        confidence = hypothesis.get("confidence")
        hypotheses.append({
            "name": hypothesis.get("kind"),
            "evidence": supporting,
            "confidence": confidence.get("level") if isinstance(confidence, dict) else confidence,
        })

    llm_evidence = payload.get("llm_evidence") or {}
    llm_evidence["hypotheses"] = hypotheses

    return {
        "incident_id": payload.get("incident_id"),
        "service": payload.get("service"),
        "status": payload.get("status"),
        "window_minutes": payload.get("window_minutes"),
        "llm_evidence": llm_evidence,
        "rca": compact_rca,
    }


if __name__ == "__main__":
    mcp.run(transport="streamable-http")


"""Prometheus API client."""

import asyncio
import math
import httpx

from app.config import PROMETHEUS_URL


def safe_number(value):
    if value is None:
        return None

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(number):
        return None

    return number


async def query_prometheus(query: str):

    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": query}
        )

        response.raise_for_status()

        data = response.json()

        if data["status"] != "success":
            raise RuntimeError("Prometheus query failed")

        return data["data"]["result"]


def extract_value(result):

    if not result:
        return None

    return safe_number(result[0]["value"][1])


async def get_service_metrics(service: str, window_minutes: int = 5):

    window = f"{window_minutes}m"

    request_count_query = f"""
    sum(
        increase(http_requests_total{{service="{service}"}}[{window}])
    )
    """

    request_rate_query = f"""
    sum(
        rate(http_requests_total{{service="{service}"}}[{window}])
    )
    """

    http_5xx_count_query = f"""
    sum(
        increase(http_requests_total{{service="{service}",status=~"5.."}}[{window}])
    )
    """

    application_error_count_query = f"""
    sum(
        increase(application_errors_total{{service="{service}"}}[{window}])
    )
    """

    # Aggregate across all endpoints for this service.
    # This avoids assuming that the endpoint label exists.
    p50_query = f"""
    histogram_quantile(
        0.50,
        sum by (le) (
            rate(
                http_request_duration_seconds_bucket{{
                    service="{service}"
                }}[{window}]
            )
        )
    )
    """

    p95_query = f"""
    histogram_quantile(
        0.95,
        sum by (le) (
            rate(
                http_request_duration_seconds_bucket{{
                    service="{service}"
                }}[{window}]
            )
        )
    )
    """

    db_active_query = f"""
    sum(database_pool_active_connections{{service="{service}"}})
    """

    db_idle_query = f"""
    sum(database_pool_idle_connections{{service="{service}"}})
    """

    db_max_query = f"""
    sum(database_pool_max_connections{{service="{service}"}})
    """

    db_pending_query = f"""
    sum(database_pool_pending_requests{{service="{service}"}})
    """

    db_timeout_query = f"""
    sum(increase(database_connection_acquisition_timeout_total{{service="{service}"}}[{window}]))
    """

    db_available_query = f"""
    max(database_available{{service="{service}"}})
    """

    p99_query = f"""
    histogram_quantile(
        0.99,
        sum by (le) (
            rate(
                http_request_duration_seconds_bucket{{
                    service="{service}"
                }}[{window}]
            )
        )
    )
    """

    (
        request_count,
        request_rate,
        http_5xx_count,
        application_error_count,
        p50,
        p95,
        p99,
        db_active,
        db_idle,
        db_max,
        db_pending,
        db_timeout,
        db_available,
    ) = await asyncio.gather(
        query_prometheus(request_count_query),
        query_prometheus(request_rate_query),
        query_prometheus(http_5xx_count_query),
        query_prometheus(application_error_count_query),
        query_prometheus(p50_query),
        query_prometheus(p95_query),
        query_prometheus(p99_query),
        query_prometheus(db_active_query),
        query_prometheus(db_idle_query),
        query_prometheus(db_max_query),
        query_prometheus(db_pending_query),
        query_prometheus(db_timeout_query),
        query_prometheus(db_available_query),
    )

    raw_request_count = extract_value(request_count)
    raw_http_5xx_count = extract_value(http_5xx_count)
    raw_application_error_count = extract_value(application_error_count)
    raw_error_count = (
        raw_http_5xx_count
        if raw_http_5xx_count is not None
        else raw_application_error_count
    )
    error_rate = (
        raw_error_count / raw_request_count
        if raw_request_count is not None
        and raw_request_count > 0
        and raw_error_count is not None
        else None
    )

    return {
        "request_count": raw_request_count,
        "http_5xx_count": raw_http_5xx_count,
        "application_error_count": raw_application_error_count,
        "error_count": raw_error_count,
        "request_rate": extract_value(request_rate),
        "error_rate": error_rate,
        "p50_latency_seconds": extract_value(p50),
        "p95_latency_seconds": extract_value(p95),
        "p99_latency_seconds": extract_value(p99),
        "db_pool_active": extract_value(db_active),
        "db_pool_idle": extract_value(db_idle),
        "db_pool_max": extract_value(db_max),
        "db_pool_pending": extract_value(db_pending),
        "db_acquisition_timeout_count": extract_value(db_timeout),
        "database_available": extract_value(db_available),
        "window_minutes": window_minutes,
    }

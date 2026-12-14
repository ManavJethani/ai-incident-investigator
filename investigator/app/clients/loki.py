"""Loki API client."""
from datetime import datetime, timezone, timedelta

import httpx

from app.config import LOKI_URL


async def search_logs(
    service: str,
    window_minutes: int
):

    end = datetime.now(timezone.utc)

    start = end - timedelta(
        minutes=window_minutes
    )

    query = (
        '{job="docker"} '
        '| json '
        f'| service="{service}" '
        '| level="ERROR"'
    )

    params = {
        "query": query,
        "start": str(int(start.timestamp() * 1e9)),
        "end": str(int(end.timestamp() * 1e9)),
        "limit": 100,
        "direction": "backward",
    }

    async with httpx.AsyncClient(timeout=20) as client:

        response = await client.get(
            f"{LOKI_URL}/loki/api/v1/query_range",
            params=params
        )

        response.raise_for_status()

        data = response.json()

    entries = []

    for stream in data.get("data", {}).get("result", []):

        for timestamp, line in stream.get("values", []):

            import json

            try:
                parsed = json.loads(line)
            except (ValueError, TypeError):
                parsed = {"message": line}

            entries.append({
                "timestamp": timestamp,
                "service": parsed.get("service", service),
                "level": parsed.get("level"),
                "message": parsed.get("message"),
                "trace_id": parsed.get("trace_id"),
                "span_id": parsed.get("span_id"),
                "operation": parsed.get("operation"),
                "error_type": parsed.get("error_type"),
                "error_message": parsed.get("error_message") or parsed.get("error"),
                "stack_trace": parsed.get("stack_trace"),
            })

    return {
        "total_errors": len(entries),
        "entries": entries,
    }
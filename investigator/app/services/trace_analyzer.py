
SLOW_DEPENDENCY_THRESHOLD_MS = 1000.0


def summarize_span(span):
    return {
        "service": span.get("service"),
        "name": span.get("name"),
        "span_id": span.get("span_id"),
        "trace_id": span.get("trace_id"),
        "duration_ms": span.get("duration_ms"),
        "http_status_code": span.get("http_status_code"),
        "span_status": span.get("span_status"),
        "error_type": span.get("error_type"),
        "error_message": span.get("error_message"),
    }


def is_failed_span(span):
    try:
        http_status = int(span.get("http_status_code"))
    except (TypeError, ValueError):
        http_status = None

    span_status = str(span.get("span_status") or "").upper()
    return (
        (http_status is not None and http_status >= 500)
        or span_status in ("STATUS_CODE_ERROR", "ERROR", "2")
        or span.get("error") is True
        or str(span.get("error", "")).lower() == "true"
    )


def analyze_trace(spans):
    """
    Analyze one distributed trace.

    Input: normalized spans from Tempo.
    Output: structured trace findings.

    Durations of parent and child spans overlap,
    so they must never be added together.
    """

    if not spans:
        return {
            "status": "unavailable",
            "reason": "No spans available",
            "total_traces": 0,
            "failed_traces": 0,
            "slow_traces": 0,
            "longest_trace_duration_ms": None,
            "failed_spans": [],
        }

    span_map = {
        span["span_id"]: span
        for span in spans
        if span.get("span_id")
    }

    def is_server_span(span):
        kind = span.get("kind")
        name = span.get("name", "").lower()

        # Prefer the actual OpenTelemetry span kind.
        if kind in ("SPAN_KIND_SERVER", 2):
            return True

        # HTTP instrumentation creates internal send/receive spans whose
        # operation names resemble server requests but are not dependencies.
        if "http send" in name or "http receive" in name:
            return False

        # Fallback for normalized spans without a kind.
        return (
            name.startswith(("get ", "post ", "put ", "delete ", "patch "))
            and "/" in name
        )

    server_spans = [
        span for span in spans
        if is_server_span(span)
    ]

    root_span = next(
        (
            span for span in spans
            if not span.get("parent_span_id")
        ),
        None,
    )
    root_service = root_span.get("service") if root_span else None

    # Parent server spans include downstream work.  Compare only downstream
    # leaf server operations so an intermediate service is not blamed for a
    # slower operation that it called.
    dependency_spans = [
        span
        for span in server_spans
        if span.get("service") != root_service
        and not any(
            span.get("span_id") in get_ancestor_ids(span_map, candidate)
            for candidate in server_spans
            if candidate.get("span_id") != span.get("span_id")
        )
    ]
    slowest_dependency = (
        max(
            dependency_spans,
            key=lambda span: span.get("duration_ms") or 0,
        )
        if dependency_spans
        else None
    )
    slow_dependencies = sorted(
        (
            summarize_span(span)
            for span in dependency_spans
            if (span.get("duration_ms") or 0) > SLOW_DEPENDENCY_THRESHOLD_MS
        ),
        key=lambda span: span.get("duration_ms") or 0,
        reverse=True,
    )
    failed_server_spans = [
        span for span in server_spans if is_failed_span(span)
    ]
    # A failed parent that contains a failed server descendant propagated the
    # downstream failure. Only failed leaves are root-cause candidates.
    failed_leaf_spans = [
        span
        for span in failed_server_spans
        if not any(
            span.get("span_id") in get_ancestor_ids(span_map, candidate)
            for candidate in failed_server_spans
            if candidate.get("span_id") != span.get("span_id")
        )
    ]
    propagated_failure_spans = [
        span for span in failed_server_spans if span not in failed_leaf_spans
    ]

    failed_spans = [
        summarize_span(span) for span in failed_server_spans
    ]
    durations = [
        span.get("duration_ms")
        for span in spans
        if span.get("duration_ms") is not None
    ]
    longest_trace_duration_ms = max(durations) if durations else None
    root_duration_ms = (
        root_span.get("duration_ms")
        if root_span and root_span.get("duration_ms") is not None
        else longest_trace_duration_ms
    )
    slow_traces = 1 if root_duration_ms is not None and root_duration_ms >= 1000 else 0
    trace_id = (
        root_span.get("trace_id")
        if root_span
        else next((span.get("trace_id") for span in spans if span.get("trace_id")), None)
    )

    return {
        "status": "analyzed",
        "trace_id": trace_id,
        "root_service": root_service,
        "total_traces": 1,
        "failed_traces": 1 if failed_spans else 0,
        "slow_traces": slow_traces,
        "longest_trace_duration_ms": longest_trace_duration_ms,
        "failed_spans": failed_spans,
        "root_duration_ms": (
            root_span.get("duration_ms") if root_span else None
        ),
        "root_cause_spans": [
            summarize_span(span) for span in failed_leaf_spans
        ],
        "propagated_failure_spans": [
            summarize_span(span) for span in propagated_failure_spans
        ],
        "slow_dependencies": slow_dependencies,
        "server_spans": [
            summarize_span(span)
            for span in server_spans
        ],
        "slowest_dependency": slowest_dependency,
    }


def get_ancestor_ids(span_map, span):
    """Return all ancestor span IDs for a span."""
    ancestors = set()
    parent_id = span.get("parent_span_id")

    while parent_id and parent_id not in ancestors:
        ancestors.add(parent_id)
        parent = span_map.get(parent_id)

        if not parent:
            break

        parent_id = parent.get("parent_span_id")

    return ancestors


"""Deterministic correlation across metrics, logs, and traces."""

import base64
from collections import Counter


# Configure these according to your application's normal performance.
P95_LATENCY_THRESHOLD_SECONDS = 1.0
DEPENDENCY_LATENCY_THRESHOLD_MS = 1000.0


def normalize_trace_id(trace_id: str) -> str:
    """Normalize 16-byte trace IDs to hexadecimal."""
    if not trace_id:
        return ""

    try:
        decoded = bytes.fromhex(trace_id)
        if len(decoded) == 16:
            return decoded.hex()
    except ValueError:
        pass

    try:
        decoded = base64.b64decode(trace_id, validate=True)
        if len(decoded) == 16:
            return decoded.hex()
    except Exception:
        pass

    return trace_id.lower()


def correlate_evidence(
    metrics,
    logs,
    traces,
    trace_analysis=None,
):
    findings = []

    log_entries = logs.get("entries", [])
    trace_entries = traces.get("traces", [])
    trace_analysis = trace_analysis or []

    error_count = metrics.get("error_count")
    p95_latency = metrics.get("p95_latency_seconds")

    total_traces = traces.get("total_traces")
    if total_traces is None:
        total_traces = len(trace_entries) if trace_entries else None

    slow_trace_count = traces.get("slow_traces")

    # --------------------------------
    # Normalize numeric values
    # --------------------------------

    try:
        error_count = (
            float(error_count)
            if error_count is not None
            else None
        )
    except (TypeError, ValueError):
        error_count = None

    try:
        p95_latency = (
            float(p95_latency)
            if p95_latency is not None
            else None
        )
    except (TypeError, ValueError):
        p95_latency = None

    # --------------------------------
    # Log-to-trace correlation
    # --------------------------------

    log_trace_ids = {
        normalize_trace_id(entry.get("trace_id"))
        for entry in log_entries
        if entry.get("trace_id")
    }

    trace_ids = {
        normalize_trace_id(trace.get("trace_id"))
        for trace in trace_entries
        if trace.get("trace_id")
    }

    matching_trace_ids = log_trace_ids.intersection(trace_ids)

    total_error_logs = (
        logs.get("total_errors")
        if logs.get("total_errors") is not None
        else len(log_entries)
    )
    matched_trace_count = len(matching_trace_ids)
    matched_log_count = sum(
        1
        for entry in log_entries
        if normalize_trace_id(entry.get("trace_id")) in matching_trace_ids
    )
    unmatched_log_count = max(
        int(total_error_logs or 0) - matched_log_count,
        0,
    )
    correlation_coverage = (
        matched_log_count / int(total_error_logs)
        if total_error_logs
        else None
    )

    if matching_trace_ids:
        findings.append(
            f"{len(matching_trace_ids)} trace IDs "
            "matched between logs and distributed traces"
        )
    elif not log_entries:
        findings.append("No log entries available")
    elif not trace_entries:
        findings.append("No traces available for correlation")
    else:
        findings.append("No matching log and trace IDs found")

    # --------------------------------
    # Error analysis
    # --------------------------------

    has_errors = error_count is not None and error_count > 0

    if has_errors:
        findings.append(
            f"Prometheus reported {error_count:g} errors "
            "in its configured measurement window"
        )

    log_error_count = logs.get("total_errors")

    if log_error_count is None:
        log_error_count = len(log_entries)

    try:
        log_error_count = int(log_error_count)
    except (TypeError, ValueError):
        log_error_count = len(log_entries)

    if log_error_count > 0:
        findings.append(
            f"Loki returned {log_error_count} error log entries"
        )

    # --------------------------------
    # Latency analysis
    # --------------------------------

    latency_anomaly = (
        p95_latency is not None
        and p95_latency > P95_LATENCY_THRESHOLD_SECONDS
    )

    if latency_anomaly:
        findings.append(
            f"P95 latency is elevated: {p95_latency:.3f}s"
        )
    elif p95_latency is not None:
        findings.append(
            f"P95 latency is within the configured threshold: "
            f"{p95_latency:.3f}s"
        )
    else:
        findings.append("P95 latency is unavailable")

    if slow_trace_count is not None and slow_trace_count > 0:
        findings.append(
            f"{slow_trace_count} slow traces detected"
        )

    # --------------------------------
    # Dependency analysis
    # --------------------------------

    dependency_counts = Counter()
    dependency_durations = {}

    for analysis in trace_analysis:
        if analysis.get("status") != "analyzed":
            continue

        for dependency in analysis.get("slow_dependencies", []):
            service = dependency.get("service")
            duration = dependency.get("duration_ms")

            if not service or duration is None:
                continue

            try:
                duration = float(duration)
            except (TypeError, ValueError):
                continue

            dependency_counts[service] += 1
            dependency_durations.setdefault(service, []).append(duration)

    suspected_dependency = None
    dependency_latency_anomaly = False
    average_dependency_duration = None

    if dependency_counts:
        suspected_dependency = dependency_counts.most_common(1)[0][0]

        durations = dependency_durations[suspected_dependency]

        average_dependency_duration = (
            sum(durations) / len(durations)
        )

        findings.append(
            f"{suspected_dependency} was the slowest dependency "
            f"in {dependency_counts[suspected_dependency]} "
            "analyzed traces"
        )

        findings.append(
            f"Average dependency duration: "
            f"{average_dependency_duration:.2f} ms"
        )

        dependency_latency_anomaly = (
            average_dependency_duration
            > DEPENDENCY_LATENCY_THRESHOLD_MS
        )

    # --------------------------------
    # Service attribution
    # --------------------------------

    error_services = Counter()

    for entry in log_entries:
        if entry.get("level", "").upper() == "ERROR":
            service = entry.get("service")
            if service:
                error_services[service] += 1

    affected_service = None

    if error_services:
        affected_service = error_services.most_common(1)[0][0]

    elif has_errors:
        affected_service = metrics.get("service")

    if affected_service:
        findings.append(
            f"{affected_service} is associated with "
            "the observed application errors"
        )

    # --------------------------------
    # Incident classification
    # --------------------------------

    incident_detected = (
        has_errors
        or log_error_count > 0
        or latency_anomaly
        or (slow_trace_count is not None and slow_trace_count > 0)
    )

    if has_errors or log_error_count > 0:
        incident_type = "application_errors"
    elif latency_anomaly or (slow_trace_count is not None and slow_trace_count > 0):
        incident_type = "latency"
    else:
        incident_type = "none"

    # A slowest dependency is not automatically a root cause.
    if dependency_latency_anomaly and suspected_dependency:
        suspected_cause = (
            f"{suspected_dependency} shows elevated dependency "
            "latency and is a bottleneck candidate."
        )
    elif affected_service:
        suspected_cause = (
            f"{affected_service} is associated with application "
            "errors. The underlying technical failure mechanism "
            "has not yet been established."
        )
    elif latency_anomaly:
        suspected_cause = (
            "Elevated P95 latency detected. More trace evidence "
            "is needed to identify the responsible dependency."
        )
    elif incident_detected:
        suspected_cause = (
            "An anomaly was detected, but the available evidence "
            "does not establish a specific root cause."
        )
    else:
        suspected_cause = (
            "No significant anomaly detected in the available evidence."
        )

    # --------------------------------
    # Confidence assessment
    # --------------------------------

    matched_evidence = (
        len(matching_trace_ids) > 0
        and log_error_count > 0
        and total_traces is not None
        and total_traces > 0
    )

    if affected_service and matched_evidence:
        service_confidence = "high"
    elif affected_service and (has_errors or log_error_count > 0):
        service_confidence = "medium"
    elif latency_anomaly and slow_trace_count is not None and slow_trace_count > 0:
        service_confidence = "medium"
    else:
        service_confidence = "low"

    technical_cause_confidence = (
        "medium"
        if dependency_latency_anomaly
        else "low"
    )

    return {
        "incident_detected": incident_detected,
        "incident_type": incident_type,
        "affected_service": affected_service,
        "findings": findings,
        "matching_trace_ids": matched_trace_count,
        "matched_trace_count": matched_trace_count,
        "matched_log_count": matched_log_count,
        "total_error_logs": int(total_error_logs or 0),
        "unmatched_log_count": unmatched_log_count,
        "correlation_coverage": correlation_coverage,
        "matched_trace_ids": sorted(matching_trace_ids),
        "unmatched_trace_ids": sorted(log_trace_ids - matching_trace_ids),
        "total_traces": total_traces,
        "slow_traces": slow_trace_count,
        "suspected_dependency": suspected_dependency,
        "average_dependency_duration_ms": average_dependency_duration,
        "latency_anomaly": latency_anomaly,
        "dependency_latency_anomaly": dependency_latency_anomaly,
        "suspected_cause": suspected_cause,
        "confidence": {
            "service_attribution": service_confidence,
            "technical_cause": technical_cause_confidence,
        },
    }

"""Build an explainable structured RCA report without LLM inference."""


def build_rca_report(
    scored_hypotheses,
    correlation,
    ranked_evidence,
    unified_evidence=None,
    log_analysis=None,
    trace_summary=None,
    dependency_map=None,
    source_errors=None,
):
    primary = scored_hypotheses[0]
    service = primary.get("service")
    kind = primary["kind"]

    recommendations = {
        "direct_service_failure": [
            "Inspect the failed server operation and its exception logs.",
            "Verify the failing dependency and configuration for the affected service.",
        ],
        "dependency_latency": [
            "Inspect the identified slow operation and its downstream dependencies.",
            "Compare the observed duration with a normal baseline before remediation.",
        ],
        "service_errors": [
            "Inspect error logs and correlated trace IDs for the affected service.",
        ],
        "database_connection_timeout": [
            "Verify database connection acquisition limits and timeout configuration.",
            "Inspect database latency, availability, and connection usage metrics.",
        ],
        "database_pool_exhaustion": [
            "Inspect pool active, idle, waiting, and peak-usage metrics.",
            "Check whether application connection leaks or traffic spikes exhausted the pool.",
        ],
        "insufficient_evidence": [
            "Collect additional telemetry before assigning a technical root cause.",
        ],
    }[kind]

    attribution_confidence = primary["confidence"]
    service_attribution_score = attribution_confidence["score"]
    service_attribution_level = attribution_confidence["level"]

    log_analysis = log_analysis or {}
    trace_summary = trace_summary or {}
    dependency_map = dependency_map or {}
    failed_spans = dependency_map.get("failed_spans", [])
    dominant_error_type = log_analysis.get("dominant_error_type")
    dominant_error_message = log_analysis.get("dominant_error_message")
    dominant_operation = log_analysis.get("dominant_operation")

    source_errors = source_errors or {}
    trace_unavailable = "traces" in source_errors or trace_summary.get("total_traces") is None

    pool_supported = any(
        item.get("type") == "database_pool_metric"
        for item in ranked_evidence
    )

    if kind == "database_pool_exhaustion" and pool_supported:
        failure_status = "strongly_supported"
        technical_description = "Database connection pool exhaustion"
        technical_status = "strongly_supported"
        technical_confidence = {"score": 80, "level": "high"}
    elif trace_unavailable:
        failure_status = "undetermined"
        technical_description = "Technical cause cannot be established because trace telemetry is unavailable"
        technical_status = "undetermined"
        technical_confidence = {"score": 25, "level": "low"}
    elif kind == "database_connection_timeout" and dominant_error_message:
        failure_status = "strongly_supported"
        technical_description = dominant_error_message
        technical_status = "strongly_supported"
        technical_confidence = {"score": 70, "level": "high"}
    elif kind == "direct_service_failure" and failed_spans:
        failure_status = "suspected"
        technical_description = "HTTP server failure observed; underlying technical cause unknown"
        technical_status = "suspected"
        technical_confidence = {"score": 50, "level": "medium"}
    elif kind == "dependency_latency":
        failure_status = "undetermined"
        technical_description = "Latency anomaly observed; dependency root cause unknown"
        technical_status = "undetermined"
        technical_confidence = {"score": 25, "level": "low"}
    else:
        failure_status = "undetermined"
        technical_description = "Unknown"
        technical_status = "undetermined"
        technical_confidence = {"score": 25, "level": "low"}

    failure_operation = dominant_operation
    if not failure_operation and failed_spans:
        failure_operation = failed_spans[0].get("name")

    limitations = []
    if correlation.get("correlation_coverage") is None:
        limitations.append("No exact log-to-trace correlation coverage was available.")
    if trace_summary.get("total_traces", 0) == 0:
        limitations.append("No distributed trace data was available.")
    if not log_analysis.get("trace_ids"):
        limitations.append("No trace IDs were present in application logs.")

    affected_services = sorted(set(
        [correlation.get("affected_service")]
        + [item.get("service") for item in (unified_evidence or ranked_evidence)]
        + dependency_map.get("failed_services", [])
    ) - {None})

    return {
        "root_cause": {
            "service": service,
            "hypothesis": primary["statement"],
            "technical_cause_established": technical_status == "strongly_supported",
        },
        "suspected_root_cause_service": service,
        "failure": {
            "operation": failure_operation,
            "error_type": dominant_error_type,
            "error_message": dominant_error_message,
        },
        "technical_root_cause": {
            "description": technical_description,
            "status": technical_status,
            "confidence": technical_confidence["level"],
        },
        "root_cause_status": technical_status,
        "service_attribution_confidence": {
            "score": service_attribution_score,
            "level": service_attribution_level,
        },
        "technical_root_cause_confidence": technical_confidence,
        "evidence": unified_evidence or ranked_evidence,
        "ranked_evidence": ranked_evidence,
        "confidence": primary["confidence"],
        "impact": {
            "affected_service": correlation.get("affected_service"),
            "affected_services": affected_services,
            "incident_type": correlation.get("incident_type"),
            "slow_trace_count": trace_summary.get("slow_traces", correlation.get("slow_traces")),
            "failed_trace_count": trace_summary.get("failed_traces", 0),
            "propagated_services": sorted({
                item["service"]
                for item in ranked_evidence
                if item.get("type") == "propagated_failure"
                and item.get("service")
            }),
        },
        "competing_hypotheses": scored_hypotheses[1:],
        "recommendations": recommendations,
        "limitations": limitations,
        "trace_summary": trace_summary,
        "correlation": correlation,
    }

"""Score normalized evidence by directness and reliability."""


def rank_evidence(metrics, logs, trace_analyses, correlation):
    evidence = []

    for analysis in trace_analyses:
        for span in analysis.get("root_cause_spans", []):
            evidence.append({
                "type": "failed_server_span",
                "source": "distributed_trace",
                "provenance": "observed",
                "service": span.get("service"),
                "operation": span.get("name"),
                "finding": f"HTTP {span.get('http_status_code', 'status')} response",
                "summary": f"{span.get('name')} returned a server error",
                "severity": "critical",
                "supports": "service_attribution",
                "score": 0.95,
                "reliability": "high",
            })
        for span in analysis.get("propagated_failure_spans", []):
            evidence.append({
                "type": "propagated_failure",
                "source": "distributed_trace",
                "provenance": "observed",
                "service": span.get("service"),
                "operation": span.get("name"),
                "finding": "Propagated a downstream server failure",
                "summary": (
                    f"{span.get('name')} propagated a downstream "
                    "server failure"
                ),
                "severity": "high",
                "supports": "failure_propagation",
                "score": 0.45,
                "reliability": "high",
            })
        for dependency in analysis.get("slow_dependencies", []):
            evidence.append({
                "type": "slow_downstream_dependency",
                "source": "distributed_trace",
                "provenance": "observed",
                "service": dependency.get("service"),
                "operation": dependency.get("name"),
                "finding": f"Duration {dependency.get('duration_ms')} ms",
                "summary": (
                    f"{dependency.get('name')} took "
                    f"{dependency.get('duration_ms')} ms"
                ),
                "severity": "high",
                "supports": "latency_attribution",
                "score": 0.80,
                "reliability": "high",
            })

    for entry in logs.get("entries", []) if isinstance(logs, dict) else []:
        error_type = entry.get("error_type")
        error_message = entry.get("error_message") or entry.get("error")
        if error_type or error_message:
            evidence.append({
                "type": "application_exception",
                "source": "application_logs",
                "provenance": "observed",
                "service": entry.get("service") or correlation.get("affected_service"),
                "operation": entry.get("operation"),
                "trace_id": entry.get("trace_id"),
                "error_type": error_type,
                "error_message": error_message,
                "finding": f"{error_type or 'Application exception'}: {error_message or 'No message available'}",
                "summary": f"{error_type or 'Application exception'}: {error_message or 'No message available'}",
                "severity": "critical",
                "supports": "technical_cause",
                "score": 0.90,
                "reliability": "high",
            })

    if logs.get("total_errors", 0) > 0:
        evidence.append({
            "type": "error_logs",
            "source": "application_logs",
            "provenance": "observed",
            "service": correlation.get("affected_service"),
            "finding": f"{logs['total_errors']} error logs were collected",
            "summary": f"{logs['total_errors']} error logs were collected",
            "severity": "high",
            "supports": "service_attribution",
            "score": 0.70,
            "reliability": "medium",
        })

    pool_waiting = metrics.get("db_pool_pending")
    pool_active = metrics.get("db_pool_active")
    pool_limit = metrics.get("db_pool_max")
    if pool_waiting is not None or pool_active is not None or pool_limit is not None:
        evidence.append({
            "type": "database_pool_metric",
            "source": "prometheus",
            "provenance": "observed",
            "service": metrics.get("service"),
            "finding": (
                f"Database pool waiting={pool_waiting}, "
                f"active={pool_active}, limit={pool_limit}"
            ),
            "summary": "Database pool saturation metrics observed",
            "severity": "critical",
            "supports": "technical_cause",
            "score": 0.90,
            "reliability": "high",
        })

    if metrics.get("error_count") not in (None, 0, 0.0):
        error_rate = metrics.get("error_rate")
        finding = "Prometheus reported application errors"
        if error_rate is not None:
            finding = f"Calculated error rate: {error_rate:.1%}"
        evidence.append({
            "type": "error_metric",
            "source": "prometheus",
            "provenance": "derived" if error_rate is not None else "observed",
            "service": metrics.get("service"),
            "finding": finding,
            "summary": finding,
            "severity": "high",
            "supports": "service_attribution",
            "score": 0.65,
            "reliability": "medium",
        })

    if correlation.get("matching_trace_ids", 0) > 0:
        evidence.append({
            "type": "log_trace_correlation",
            "source": "log_trace_correlation",
            "provenance": "derived",
            "service": correlation.get("affected_service"),
            "finding": (
                f"{correlation.get('matched_log_count', correlation['matched_trace_count'])} of "
                f"{correlation['total_error_logs']} error logs matched traces "
                f"({correlation['correlation_coverage']:.1%} coverage)"
            ),
            "summary": (
                f"{correlation['matched_trace_count']} trace IDs match "
                "between logs and traces"
            ),
            "severity": "high",
            "supports": "service_attribution",
            "score": 0.85,
            "reliability": "high",
        })

    return sorted(evidence, key=lambda item: item["score"], reverse=True)

"""Build unified, provenance-labelled evidence for RCA."""


def build_evidence(metrics, log_analysis, correlation, trace_summary, dependency_map):
    evidence = []

    if metrics.get("request_count") is not None:
        evidence.append({
            "source": "prometheus",
            "provenance": "observed",
            "finding": f"{metrics['request_count']} requests observed",
            "supports": "incident",
            "severity": "medium",
        })

    if metrics.get("error_count") is not None:
        evidence.append({
            "source": "prometheus",
            "provenance": "observed",
            "finding": f"{metrics['error_count']} application or HTTP 5xx errors observed",
            "supports": "incident",
            "severity": "high",
        })

    if metrics.get("error_rate") is not None:
        evidence.append({
            "source": "prometheus",
            "provenance": "derived",
            "finding": f"Calculated error rate: {metrics['error_rate']:.1%}",
            "supports": "incident",
            "severity": "high",
        })

    if log_analysis.get("dominant_error_type"):
        evidence.append({
            "source": "logs",
            "provenance": "observed",
            "finding": (
                f"{log_analysis['dominant_error_type']}: "
                f"{log_analysis.get('dominant_error_message')}"
            ),
            "operation": log_analysis.get("dominant_operation"),
            "supports": "technical_cause",
            "severity": "critical",
        })

    coverage = correlation.get("correlation_coverage")
    if coverage is not None:
        evidence.append({
            "source": "correlation",
            "provenance": "derived",
            "finding": (
                f"{correlation.get('matched_log_count', correlation.get('matched_trace_count', 0))} of "
                f"{correlation.get('total_error_logs', 0)} error logs matched traces "
                f"({coverage:.1%} coverage)"
            ),
            "supports": "service_attribution",
            "severity": "high",
        })

    for span in dependency_map.get("failed_spans", []):
        evidence.append({
            "source": "traces",
            "provenance": "observed",
            "service": span.get("service"),
            "operation": span.get("name"),
            "finding": (
                f"Failed server span with HTTP status "
                f"{span.get('http_status_code')}"
            ),
            "trace_id": span.get("trace_id"),
            "supports": "service_attribution",
            "severity": "critical",
        })

    if trace_summary:
        evidence.append({
            "source": "traces",
            "provenance": "derived",
            "finding": (
                f"{trace_summary.get('failed_traces', 0)} failed traces and "
                f"{trace_summary.get('slow_traces', 0)} slow traces"
            ),
            "supports": "incident",
            "severity": "high",
        })

    severity_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    return sorted(
        evidence,
        key=lambda item: severity_rank.get(item.get("severity"), 0),
        reverse=True,
    )

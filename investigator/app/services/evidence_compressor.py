"""Compress L2 structured evidence into a bounded L3 prompt payload."""


def _compact_number(value, decimals=2):
    if value is None:
        return None
    try:
        return round(float(value), decimals)
    except (TypeError, ValueError):
        return None


def compress_evidence(investigation, max_logs=3, max_traces=3, max_hypotheses=2):
    """Create a small, evidence-budgeted payload for LLM consumption."""
    metrics = investigation.get("metrics") or {}
    log_analysis = investigation.get("log_analysis") or {}
    trace_summary = investigation.get("trace_summary") or {}
    dependency_map = investigation.get("dependency_map") or {}
    rca = investigation.get("rca") or {}

    errors = {
        "count": log_analysis.get("total_error_logs"),
        "dominant_type": log_analysis.get("dominant_error_type"),
        "dominant_message": log_analysis.get("dominant_error_message"),
        "operation": log_analysis.get("dominant_operation"),
        "representative_samples": [],
    }

    representative_messages = log_analysis.get("messages") or {}
    for message in list(representative_messages.keys())[:max_logs]:
        if message:
            errors["representative_samples"].append(message)

    logs = investigation.get("logs") or {}
    for entry in (logs.get("entries") or [])[:max_logs]:
        message = entry.get("error_message") or entry.get("message")
        if message and message not in errors["representative_samples"]:
            errors["representative_samples"].append(message)
        if len(errors["representative_samples"]) >= max_logs:
            break

    relevant_failures = []
    seen_failures = set()
    trace_refs = []
    for span in dependency_map.get("failed_spans") or []:
        failure = {
            "service": span.get("service"),
            "operation": span.get("name") or span.get("operation"),
            "http_status": span.get("http_status_code"),
        }
        fingerprint = tuple(failure.values())
        if fingerprint not in seen_failures:
            seen_failures.add(fingerprint)
            relevant_failures.append(failure)
            trace_id = span.get("trace_id")
            if trace_id:
                trace_refs.append(str(trace_id))
        if len(relevant_failures) >= max_traces:
            break

    traces = {
        "total": trace_summary.get("total_traces"),
        "failed": trace_summary.get("failed_traces"),
        "slow": trace_summary.get("slow_traces"),
        "log_trace_match": None,
        "relevant_failures": relevant_failures,
    }
    correlation = investigation.get("correlation") or {}
    coverage = correlation.get("correlation_coverage")
    if coverage is not None:
        traces["log_trace_match"] = f"{coverage:.1%}"

    hypotheses = []
    ranked = investigation.get("ranked_hypotheses") or rca.get("competing_hypotheses") or []
    for hypothesis in ranked[:max_hypotheses]:
        evidence_items = []
        for item in (hypothesis.get("supporting_evidence") or hypothesis.get("evidence") or []):
            finding = item.get("finding") or item.get("summary") or item
            if finding not in evidence_items:
                evidence_items.append(finding)
            if len(evidence_items) >= 3:
                break
        confidence = hypothesis.get("confidence")
        hypotheses.append({
            "name": hypothesis.get("kind") or "hypothesis",
            "evidence": evidence_items,
            "confidence": (
                confidence.get("level")
                if isinstance(confidence, dict)
                else confidence
            ),
        })

    log_refs = []
    for entry in (logs.get("entries") or [])[:max_logs]:
        trace_id = entry.get("trace_id")
        if trace_id:
            log_refs.append(str(trace_id))

    return {
        "service": investigation.get("service"),
        "window_minutes": investigation.get("window_minutes"),
        "metrics": {
            "requests": _compact_number(metrics.get("request_count"), 2),
            "http_5xx": _compact_number(metrics.get("http_5xx_count"), 2),
            "application_errors": _compact_number(metrics.get("application_error_count"), 2),
            "error_rate": (
                f"{metrics['error_rate']:.2%}"
                if metrics.get("error_rate") is not None
                else None
            ),
            "p95_ms": (
                _compact_number(metrics.get("p95_latency_seconds") * 1000, 2)
                if metrics.get("p95_latency_seconds") is not None
                else None
            ),
        },
        "errors": errors,
        "traces": traces,
        "hypotheses": hypotheses,
        "deterministic_status": rca.get("root_cause_status"),
        "suspected_service": rca.get("suspected_root_cause_service"),
        "technical_root_cause": rca.get("technical_root_cause"),
        "service_attribution_confidence": rca.get("service_attribution_confidence"),
        "technical_root_cause_confidence": rca.get("technical_root_cause_confidence"),
        "limitations": rca.get("limitations") or [],
        "impact": rca.get("impact") or {},
        "evidence_refs": {
            "logs": list(dict.fromkeys(log_refs))[:max_logs],
            "traces": list(dict.fromkeys(trace_refs))[:max_traces],
        },
    }

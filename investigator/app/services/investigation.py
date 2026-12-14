
"""Incident investigation orchestration."""

import uuid

from app.clients.tempo import get_trace_details

from app.services.confidence import score_hypotheses
from app.services.correlation import correlate_evidence
from app.services.evidence_collector import EvidenceCollector
from app.services.evidence_ranking import rank_evidence
from app.services.hypothesis_engine import generate_hypotheses
from app.services.rca_report import build_rca_report
from app.services.log_analyzer import analyze_logs
from app.services.dependency_analyzer import analyze_dependencies
from app.services.evidence_builder import build_evidence
from app.services.trace_analyzer import analyze_trace
from app.services.evidence_compressor import compress_evidence


async def investigate(service, window_minutes):

    # 1. Collect source data without interpreting or filling missing values.
    evidence = await EvidenceCollector().collect(service, window_minutes)
    sources = evidence["sources"]
    errors = dict(evidence["source_errors"])

    # 2. Use explicit unavailable defaults for downstream analysis.
    metrics = sources["metrics"]["data"] or {
        "request_count": None,
        "http_5xx_count": None,
        "application_error_count": None,
        "error_count": None,
        "request_rate": None,
        "error_rate": None,
        "p50_latency_seconds": None,
        "p95_latency_seconds": None,
        "p99_latency_seconds": None,
        "db_pool_active": None,
        "db_pool_idle": None,
        "db_pool_max": None,
        "db_pool_pending": None,
        "db_acquisition_timeout_count": None,
        "database_available": None,
        "window_minutes": window_minutes,
    }

    # Preserve service for attribution when metrics are available.
    metrics["service"] = service

    logs = sources["logs"]["data"] or {
        "total_errors": None,
        "entries": [],
    }

    traces = sources["traces"]["data"] or {
        "total_traces": None,
        "slow_traces": None,
        "traces": [],
        "available": False,
    }

    # 3. Fetch detailed spans for up to 20 traces, prioritizing failed traces
    # after analysis. This avoids omitting a short failed trace merely because
    # another trace was longer.

    trace_details = []

    trace_entries = traces.get("traces") or []
    unique_trace_entries = {}
    for trace in trace_entries:
        trace_id = trace.get("trace_id")
        if trace_id:
            unique_trace_entries[trace_id] = trace

    candidates = sorted(
        unique_trace_entries.values(),
        key=lambda item: item.get("duration_ms") or 0,
        reverse=True,
    )[:50]

    if sources["traces"]["available"] and candidates:

        import asyncio

        detail_results = await asyncio.gather(
            *[
                get_trace_details(trace["trace_id"])
                for trace in candidates
            ],
            return_exceptions=True,
        )

        for result in detail_results:
            if isinstance(result, Exception):
                errors.setdefault("tempo_details", []).append(str(result))
                continue

            trace_details.append(result)

    # 4. Analyze detailed traces

    trace_analyses = []

    for spans in trace_details:
        analysis = analyze_trace(spans)
        trace_analyses.append(analysis)

    trace_analyses.sort(
        key=lambda analysis: (
            bool(analysis.get("failed_spans")),
            analysis.get("longest_trace_duration_ms")
            if analysis.get("longest_trace_duration_ms") is not None
            else -1,
        ),
        reverse=True,
    )

    log_analysis = analyze_logs(logs)
    dependency_map = analyze_dependencies(trace_analyses)

    failed_trace_ids = {
        analysis.get("trace_id")
        for analysis in trace_analyses
        if analysis.get("failed_spans")
        and analysis.get("trace_id")
    }
    failed_trace_keys = set()
    for index, analysis in enumerate(trace_analyses):
        if analysis.get("failed_spans"):
            failed_trace_keys.add(
                analysis.get("trace_id")
                or f"anonymous-trace-{index}"
            )
    failed_trace_count = len(failed_trace_keys)
    longest_trace_duration_ms = max(
        (
            trace.get("duration_ms")
            for trace in traces.get("traces", [])
            if trace.get("duration_ms") is not None
        ),
        default=max(
            (
                analysis.get("longest_trace_duration_ms")
                for analysis in trace_analyses
                if analysis.get("longest_trace_duration_ms") is not None
            ),
            default=None,
        ),
    )
    trace_summary = {
        "total_traces": (
            traces.get("total_traces")
            if sources["traces"]["available"]
            else None
        ),
        "failed_traces": (
            failed_trace_count
            if sources["traces"]["available"]
            else None
        ),
        "slow_traces": (
            traces.get("slow_traces")
            if sources["traces"]["available"]
            else None
        ),
        "longest_trace_duration_ms": longest_trace_duration_ms,
        "failed_trace_ids": sorted(failed_trace_ids),
    }

    # 5. Correlate available evidence

    correlation = correlate_evidence(
        metrics,
        logs,
        traces,
        trace_analysis=trace_analyses,
    )

    # 6. Build deterministic RCA evidence before an LLM can explain it.
    unified_evidence = build_evidence(
        metrics,
        log_analysis,
        correlation,
        trace_summary,
        dependency_map,
    )
    ranked_evidence = rank_evidence(
        metrics,
        logs,
        trace_analyses,
        correlation,
    )
    hypotheses = generate_hypotheses(ranked_evidence)
    scored_hypotheses = score_hypotheses(hypotheses, errors)
    rca = build_rca_report(
        scored_hypotheses,
        correlation,
        ranked_evidence,
        unified_evidence=unified_evidence,
        log_analysis=log_analysis,
        trace_summary=trace_summary,
        dependency_map=dependency_map,
        source_errors=errors,
    )

    # 7. Return normalized investigation response

    unavailable_sources = sorted(
        source_name
        for source_name in ("metrics", "logs", "traces")
        if not sources[source_name]["available"]
    )
    incomplete_data = (
        all(
            metrics.get(field) is None
            for field in (
                "request_count",
                "error_count",
                "request_rate",
                "p95_latency_seconds",
            )
        )
        or logs.get("total_errors") is None
        or traces.get("total_traces") is None
    )
    incomplete = bool(errors) or bool(unavailable_sources) or incomplete_data

    if unavailable_sources:
        investigation_status = "unavailable"
    elif incomplete:
        investigation_status = "partial"
    else:
        investigation_status = "investigated"

    llm_evidence = compress_evidence({
        **locals(),
        "ranked_hypotheses": scored_hypotheses,
    })

    return {
        "incident_id": str(uuid.uuid4()),
        "service": service,
        "status": investigation_status,
        "window_minutes": window_minutes,
        "evidence": evidence,

        "metrics": metrics,
        "logs": logs,
        "traces": traces,

        "trace_analysis": trace_analyses,
        "trace_summary": trace_summary,
        "analyzed_trace_count": len(trace_analyses),
        "dependency_map": dependency_map,
        "log_analysis": log_analysis,

        "correlation": correlation,
        "unified_evidence": unified_evidence,
        "rca": rca,
        "ranked_hypotheses": scored_hypotheses,
        "llm_evidence": llm_evidence,
        "source_errors": errors,
    }

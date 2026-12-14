"""Deterministic confidence scoring for RCA hypotheses."""


WEIGHTS = {
    "failed_server_span": 35,
    "application_exception": 40,
    "database_pool_metric": 35,
    "log_trace_correlation": 20,
    "slow_downstream_dependency": 20,
    "error_logs": 10,
    "error_metric": 10,
}


def score_hypotheses(hypotheses, source_errors):
    scored = []
    for hypothesis in hypotheses:
        # Repeated items of the same evidence type strengthen recurrence but
        # count only once for deterministic confidence.
        seen_types = set()
        score = 0
        for item in hypothesis.get("supporting_evidence") or hypothesis.get("evidence", []):
            evidence_type = item.get("type")
            if evidence_type in seen_types:
                continue
            score += WEIGHTS.get(evidence_type, 0)
            seen_types.add(evidence_type)

        # Correlation confirms already-observed logs/traces; it does not add a
        # second 20 points when no independent source is present.
        independent_observation_types = seen_types - {"log_trace_correlation", "error_logs", "error_metric"}
        if "log_trace_correlation" in seen_types and not independent_observation_types:
            score -= WEIGHTS["log_trace_correlation"]

        contradictions = hypothesis.get("contradicting_evidence") or []
        score -= min(30, 10 * len(contradictions))

        if isinstance(source_errors, dict):
            relevant_source_errors = bool(source_errors)
        else:
            relevant_source_errors = bool(source_errors)
        if relevant_source_errors:
            score -= 10
        score = max(0, min(score, 95))

        if score >= 70:
            level = "high"
        elif score >= 40:
            level = "medium"
        else:
            level = "low"

        scored.append({
            **hypothesis,
            "confidence": {"score": score, "level": level},
        })

    return sorted(
        scored,
        key=lambda hypothesis: hypothesis["confidence"]["score"],
        reverse=True,
    )

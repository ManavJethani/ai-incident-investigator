"""Generate deterministic, competing RCA hypotheses from evidence."""


def generate_hypotheses(ranked_evidence):
    hypotheses = []

    def evidence_text(item):
        return " ".join(
            str(item.get(field) or "")
            for field in ("finding", "summary", "operation", "error_type", "error_message")
        ).lower()

    direct_failures = [
        item for item in ranked_evidence
        if item.get("type") == "failed_server_span"
    ]
    for span in direct_failures:
        service = span.get("service")
        if not service:
            continue
        hypotheses.append({
            "service": service,
            "kind": "direct_service_failure",
            "statement": f"{service} directly produced an observed HTTP server failure.",
            "supporting_evidence": [span],
            "contradicting_evidence": [],
            "missing_evidence": [
                "Application exception details",
                "Dependency configuration or database status",
            ],
            "evidence": [span],
        })

    timeout_evidence = [
        item for item in ranked_evidence
        if "timeout" in evidence_text(item)
        or "database connection" in evidence_text(item)
    ]
    if timeout_evidence:
        timeout_service = next(
            (item.get("service") for item in timeout_evidence if item.get("service")),
            next((item.get("service") for item in direct_failures if item.get("service")), None),
        )
        hypotheses.append({
            "service": timeout_service,
            "kind": "database_connection_timeout",
            "statement": "The database connection acquisition timed out during the affected operation.",
            "supporting_evidence": timeout_evidence,
            "contradicting_evidence": [],
            "missing_evidence": [
                "Database pool active/idle/waiting metrics",
                "Database server availability and latency",
            ],
            "evidence": timeout_evidence,
        })

    pool_evidence = [
        item for item in ranked_evidence
        if "pool" in evidence_text(item)
        or item.get("type") == "database_pool_metric"
    ]
    if pool_evidence:
        pool_service = next(
            (item.get("service") for item in pool_evidence if item.get("service")),
            next((item.get("service") for item in direct_failures if item.get("service")), None),
        )
        hypotheses.append({
            "service": pool_service,
            "kind": "database_pool_exhaustion",
            "statement": "Database connection pool exhaustion caused the connection acquisition timeout.",
            "supporting_evidence": pool_evidence,
            "contradicting_evidence": [],
            "missing_evidence": [
                "Pool wait duration and peak active connections",
                "Database instance health",
            ],
            "evidence": pool_evidence,
        })

    database_unavailable_evidence = [
        item for item in ranked_evidence
        if "database unavailable" in evidence_text(item)
        or "database unavailable" in str(item.get("finding") or item.get("summary") or "").lower()
        or "connection refused" in evidence_text(item)
    ]
    if database_unavailable_evidence:
        database_service = next(
            (item.get("service") for item in database_unavailable_evidence if item.get("service")),
            "inventory-service",
        )
        hypotheses.append({
            "service": database_service,
            "kind": "database_unavailable",
            "statement": "The database appears unavailable to the affected application operation.",
            "supporting_evidence": database_unavailable_evidence,
            "contradicting_evidence": [],
            "missing_evidence": ["Database health metrics", "Database connection errors"],
            "evidence": database_unavailable_evidence,
        })

    slow_dependencies = [
        item for item in ranked_evidence
        if item.get("type") == "slow_downstream_dependency"
    ]
    for dependency in slow_dependencies:
        service = dependency.get("service")
        hypotheses.append({
            "service": service,
            "kind": "dependency_latency",
            "statement": f"{service or 'The downstream dependency'} showed elevated latency.",
            "supporting_evidence": [dependency],
            "contradicting_evidence": [],
            "missing_evidence": ["Latency baseline", "Dependency saturation metrics"],
            "evidence": [dependency],
        })

    service_error_evidence = [
        item for item in ranked_evidence
        if item.get("type") in ("error_logs", "error_metric")
    ]
    if service_error_evidence:
        service = next(
            (item.get("service") for item in service_error_evidence if item.get("service")),
            None,
        )
        hypotheses.append({
            "service": service,
            "kind": "service_errors",
            "statement": f"{service or 'The affected service'} is associated with application errors.",
            "supporting_evidence": service_error_evidence,
            "contradicting_evidence": [],
            "missing_evidence": ["Application exception stack trace", "Root-cause mechanism"],
            "evidence": service_error_evidence,
        })

    if not hypotheses:
        hypotheses.append({
            "service": None,
            "kind": "insufficient_evidence",
            "statement": "Available telemetry does not establish a root-cause hypothesis.",
            "supporting_evidence": [],
            "contradicting_evidence": [],
            "missing_evidence": ["Metrics", "Application logs", "Distributed traces"],
            "evidence": [],
        })

    consolidated = {}
    for hypothesis in hypotheses:
        operation = next(
            (
                item.get("operation")
                for item in hypothesis.get("supporting_evidence") or []
                if item.get("operation")
            ),
            None,
        )
        key = (
            hypothesis.get("service"),
            hypothesis.get("kind"),
            operation,
        )
        if key not in consolidated:
            consolidated[key] = hypothesis
            continue

        existing = consolidated[key]

        def merge_unique(existing_items, new_items):
            merged = list(existing_items or [])
            fingerprints = {
                (
                    item.get("source"),
                    item.get("trace_id"),
                    item.get("finding"),
                    item.get("summary"),
                )
                if isinstance(item, dict)
                else (str(item),)
                for item in merged
            }
            for item in new_items or []:
                fingerprint = (
                    (
                        item.get("source"),
                        item.get("trace_id"),
                        item.get("finding"),
                        item.get("summary"),
                    )
                    if isinstance(item, dict)
                    else (str(item),)
                )
                if fingerprint not in fingerprints:
                    merged.append(item)
                    fingerprints.add(fingerprint)
            return merged

        existing["supporting_evidence"] = merge_unique(
            existing.get("supporting_evidence"),
            hypothesis.get("supporting_evidence"),
        )
        existing["contradicting_evidence"] = merge_unique(
            existing.get("contradicting_evidence"),
            hypothesis.get("contradicting_evidence"),
        )
        existing["evidence"] = merge_unique(
            existing.get("evidence"),
            hypothesis.get("evidence"),
        )

    return list(consolidated.values())

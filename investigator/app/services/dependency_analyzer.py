"""Build a dependency-level failure map from trace analyses."""


def analyze_dependencies(trace_analyses):
    failed_spans = []
    failed_services = set()
    slow_dependencies = []
    propagated_failures = []

    for analysis in trace_analyses:
        if analysis.get("status") != "analyzed":
            continue

        trace_id = analysis.get("trace_id")
        for span in analysis.get("failed_spans", []):
            item = {
                **span,
                "trace_id": trace_id,
            }
            failed_spans.append(item)
            if item.get("service"):
                failed_services.add(item["service"])

        for span in analysis.get("root_cause_spans", []):
            if span.get("service"):
                failed_services.add(span["service"])

        slow_dependencies.extend(analysis.get("slow_dependencies", []))
        propagated_failures.extend(analysis.get("propagated_failure_spans", []))

    unique_failed_spans = []
    seen = set()
    for span in failed_spans:
        key = (
            span.get("trace_id"),
            span.get("span_id"),
            span.get("service"),
            span.get("name"),
            span.get("http_status_code"),
        )
        if key not in seen:
            seen.add(key)
            unique_failed_spans.append(span)

    return {
        "failed_spans": unique_failed_spans,
        "failed_services": sorted(failed_services),
        "slow_dependencies": slow_dependencies,
        "propagated_failures": propagated_failures,
    }

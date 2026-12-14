"""Summarize structured application error logs."""


def analyze_logs(logs):
    entries = logs.get("entries", []) if isinstance(logs, dict) else []

    error_types = {}
    operations = {}
    messages = {}
    trace_ids = set()
    span_ids = set()

    for entry in entries:
        error_type = entry.get("error_type")
        if error_type:
            error_types[error_type] = error_types.get(error_type, 0) + 1

        operation = entry.get("operation")
        if operation:
            operations[operation] = operations.get(operation, 0) + 1

        message = entry.get("error_message") or entry.get("message")
        if message:
            messages[message] = messages.get(message, 0) + 1

        if entry.get("trace_id"):
            trace_ids.add(entry["trace_id"])
        if entry.get("span_id"):
            span_ids.add(entry["span_id"])

    dominant_error_type = (
        max(error_types, key=error_types.get) if error_types else None
    )
    dominant_operation = (
        max(operations, key=operations.get) if operations else None
    )
    dominant_message = (
        max(messages, key=messages.get) if messages else None
    )

    return {
        "total_error_logs": len(entries),
        "error_types": dict(sorted(error_types.items(), key=lambda item: item[1], reverse=True)),
        "operations": dict(sorted(operations.items(), key=lambda item: item[1], reverse=True)),
        "messages": dict(sorted(messages.items(), key=lambda item: item[1], reverse=True)),
        "dominant_error_type": dominant_error_type,
        "dominant_operation": dominant_operation,
        "dominant_error_message": dominant_message,
        "trace_ids": sorted(trace_ids),
        "span_ids": sorted(span_ids),
    }

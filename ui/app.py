import os
import json
import html
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
import gradio as gr


# ==================================================
# CONFIGURATION
# ==================================================

DETECTOR_URL = os.getenv("DETECTOR_URL", "http://incident-detector:8012").rstrip("/")
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://api-gateway:8000").rstrip("/")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory-service:8003").rstrip("/")
PAYMENT_URL = os.getenv("PAYMENT_URL", "http://payment-service:8002").rstrip("/")

IST = ZoneInfo("Asia/Kolkata")
ACTIVE_STATUSES = {"detected", "investigating", "investigated"}
INVESTIGABLE_STATUSES = {"detected", "investigated"}


# ==================================================
# DARK DASHBOARD THEME
# ==================================================

CUSTOM_CSS = """
/* ==================================================
   DESIGN TOKENS
   ================================================== */

:root {
    --app-bg: #0b1120;
    --surface: #111c2e;
    --surface-raised: #17243a;
    --surface-hover: #1e2d45;

    --border: #293950;
    --border-hover: #405570;

    --text-primary: #f1f5f9;
    --text-secondary: #cbd5e1;
    --text-muted: #94a3b8;

    --accent: #3b82f6;
    --accent-hover: #2563eb;
    --accent-soft: rgba(59, 130, 246, 0.14);

    --success: #4ade80;
    --success-soft: rgba(34, 197, 94, 0.12);

    --danger: #f87171;
    --danger-hover: #ef4444;
    --danger-soft: rgba(239, 68, 68, 0.12);

    --warning: #fbbf24;
    --warning-soft: rgba(245, 158, 11, 0.12);

    --radius: 12px;
    --transition: 160ms ease;
}


/* ==================================================
   APPLICATION BACKGROUND
   ================================================== */

body,
.gradio-container,
.gradio-container main {
    background: var(--app-bg) !important;
    color: var(--text-primary) !important;
}

.gradio-container {
    max-width: 1600px !important;
}

footer {
    display: none !important;
}


/* ==================================================
   HEADER
   ================================================== */

.main-header {
    padding: 26px 30px;
    margin-bottom: 22px;
    border: 1px solid var(--border);
    border-radius: 16px;
    background: linear-gradient(120deg, #14233b, #101827);
}

.main-header h1 {
    color: var(--text-primary) !important;
    font-size: 28px;
    font-weight: 750;
    margin: 0 0 7px 0;
}

.main-header p {
    color: var(--text-muted) !important;
    margin: 0;
    font-size: 14px;
}


/* ==================================================
   TYPOGRAPHY
   ================================================== */

.gradio-container h1,
.gradio-container h2,
.gradio-container h3,
.gradio-container h4,
.gradio-container strong {
    color: var(--text-primary) !important;
}

.gradio-container p,
.gradio-container li {
    color: var(--text-secondary);
}

.gradio-container label,
.gradio-container .label-wrap {
    color: var(--text-secondary) !important;
}

.gradio-container small,
.gradio-container .secondary {
    color: var(--text-muted);
}


/* ==================================================
   METRIC CARDS
   ================================================== */

.metric-card {
    background: var(--surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: var(--radius);
    padding: 18px;
    min-height: 105px;
    transition: border-color var(--transition),
                background var(--transition),
                transform var(--transition);
}

.metric-card:hover {
    background: var(--surface-raised) !important;
    border-color: var(--border-hover) !important;
    transform: translateY(-2px);
}

.metric-label {
    color: var(--text-muted) !important;
    font-size: 12px;
    font-weight: 650;
    text-transform: uppercase;
    letter-spacing: 0.7px;
}

.metric-value {
    color: var(--text-primary) !important;
    font-size: 30px;
    font-weight: 750;
    margin-top: 8px;
}

.metric-danger {
    color: var(--danger) !important;
}

.metric-success {
    color: var(--success) !important;
}

.metric-warning {
    color: var(--warning) !important;
}


/* ==================================================
   SERVICE STATUS
   ================================================== */

.status-healthy {
    color: var(--success) !important;
    font-weight: 700;
}

.status-unhealthy {
    color: var(--danger) !important;
    font-weight: 700;
}

.status-unknown {
    color: var(--warning) !important;
    font-weight: 700;
}


/* ==================================================
   TABS
   ================================================== */

.gradio-container [role="tab"] {
    color: var(--text-muted) !important;
    border-color: transparent !important;
    transition: color var(--transition),
                background var(--transition),
                border-color var(--transition);
}

.gradio-container [role="tab"]:hover {
    color: var(--text-primary) !important;
    background: var(--surface-hover) !important;
}

.gradio-container [role="tab"][aria-selected="true"] {
    color: #93c5fd !important;
    border-bottom: 2px solid var(--accent) !important;
    background: var(--accent-soft) !important;
    font-weight: 700;
}


/* ==================================================
   BUTTON BASE STYLES
   ================================================== */

.gradio-container button {
    border-radius: 9px !important;
    font-weight: 650 !important;
    transition:
        background var(--transition),
        border-color var(--transition),
        color var(--transition),
        box-shadow var(--transition),
        transform var(--transition) !important;
}

/* Primary actions */

.gradio-container button.primary {
    background: var(--accent) !important;
    border: 1px solid var(--accent) !important;
    color: #ffffff !important;
}

.gradio-container button.primary:hover:not(:disabled) {
    background: var(--accent-hover) !important;
    border-color: var(--accent-hover) !important;
    color: #ffffff !important;
    box-shadow: 0 4px 14px rgba(37, 99, 235, 0.28);
    transform: translateY(-1px);
}

/* Secondary actions */

.gradio-container button.secondary {
    background: var(--surface-raised) !important;
    border: 1px solid var(--border) !important;
    color: var(--text-secondary) !important;
}

.gradio-container button.secondary:hover:not(:disabled) {
    background: var(--surface-hover) !important;
    border-color: var(--border-hover) !important;
    color: #ffffff !important;
}

/* Destructive actions */

.gradio-container button.stop {
    background: #7f1d1d !important;
    border: 1px solid #991b1b !important;
    color: #ffffff !important;
}

.gradio-container button.stop:hover:not(:disabled) {
    background: #991b1b !important;
    border-color: #ef4444 !important;
    color: #ffffff !important;
}

/* Disabled buttons */

.gradio-container button:disabled {
    opacity: 0.45 !important;
    cursor: not-allowed !important;
    transform: none !important;
    box-shadow: none !important;
}


/* ==================================================
   INPUTS / DROPDOWNS / TEXT AREAS
   ================================================== */

.gradio-container input,
.gradio-container textarea,
.gradio-container select {
    background: var(--surface) !important;
    color: var(--text-primary) !important;
    border: 1px solid var(--border) !important;
    border-radius: 9px !important;
}

.gradio-container input:hover,
.gradio-container textarea:hover,
.gradio-container select:hover {
    border-color: var(--border-hover) !important;
}

.gradio-container input:focus,
.gradio-container textarea:focus,
.gradio-container select:focus {
    border-color: var(--accent) !important;
    box-shadow: 0 0 0 2px var(--accent-soft) !important;
    outline: none !important;
}

.gradio-container input::placeholder,
.gradio-container textarea::placeholder {
    color: var(--text-muted) !important;
    opacity: 1;
}

/* Dropdown menu */

.gradio-container [role="listbox"],
.gradio-container [role="option"] {
    background: var(--surface) !important;
    color: var(--text-primary) !important;
}

.gradio-container [role="option"]:hover,
.gradio-container [role="option"][aria-selected="true"] {
    background: var(--surface-hover) !important;
    color: #ffffff !important;
}


/* ==================================================
   ACCORDIONS
   ================================================== */

.gradio-container details,
.gradio-container .accordion {
    background: var(--surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: var(--radius) !important;
}

.gradio-container summary {
    color: var(--text-primary) !important;
    transition: background var(--transition);
}

.gradio-container summary:hover {
    background: var(--surface-hover) !important;
}


/* ==================================================
   TABLES
   ================================================== */

.gradio-container table {
    width: 100%;
    border-collapse: collapse;
    color: var(--text-secondary) !important;
}

.gradio-container th {
    background: var(--surface-raised) !important;
    color: var(--text-primary) !important;
    font-weight: 700;
    border-bottom: 1px solid var(--border) !important;
}

.gradio-container td {
    color: var(--text-secondary) !important;
    border-bottom: 1px solid var(--border) !important;
}

.gradio-container tr:hover td {
    background: var(--surface-hover) !important;
}


/* ==================================================
   JSON / CODE / OUTPUT PANELS
   ================================================== */

.gradio-container pre,
.gradio-container code {
    background: #0a1322 !important;
    color: #bfdbfe !important;
    border: 1px solid var(--border);
    border-radius: 7px;
}

.gradio-container pre {
    padding: 14px;
    overflow-x: auto;
}

.gradio-container .prose {
    color: var(--text-secondary) !important;
}


/* ==================================================
   TOPOLOGY
   ================================================== */

.topology-node {
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 20px;
    text-align: center;
    color: var(--text-primary);
    min-width: 190px;
    transition: border-color var(--transition),
                background var(--transition);
}

.topology-node:hover {
    background: var(--surface-hover);
    border-color: var(--accent);
}

.topology-arrow {
    color: var(--text-muted);
    font-size: 22px;
    text-align: center;
    padding: 5px;
}


/* ==================================================
   FOCUS ACCESSIBILITY
   ================================================== */

.gradio-container button:focus-visible,
.gradio-container [role="tab"]:focus-visible,
.gradio-container input:focus-visible,
.gradio-container textarea:focus-visible {
    outline: 2px solid #60a5fa !important;
    outline-offset: 2px !important;
}


/* ==================================================
   SCROLLBARS
   ================================================== */

.gradio-container * {
    scrollbar-color: #405570 var(--app-bg);
    scrollbar-width: thin;
}


/* ==================================================
   REDUCED MOTION
   ================================================== */

@media (prefers-reduced-motion: reduce) {
    .gradio-container *,
    .metric-card,
    .topology-node {
        transition: none !important;
        transform: none !important;
    }
}
"""


# ==================================================
# GENERAL HELPERS
# ==================================================

def api_get(path):
    """Read-only request to the incident detector."""
    try:
        response = requests.get(f"{DETECTOR_URL}{path}", timeout=10)
        response.raise_for_status()
        return response.json(), None
    except requests.RequestException as exc:
        return None, str(exc)


def normalize_list(data, keys):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in keys:
            if isinstance(data.get(key), list):
                return data[key]
    return []


def format_timestamp(value):
    if not value:
        return "Not available"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST).strftime("%d %b %Y, %I:%M:%S %p") + " IST"
    except (ValueError, TypeError):
        return str(value)


def add_ist_display_fields(data):
    """Keep original UTC timestamps and add IST display fields recursively."""
    if isinstance(data, dict):
        result = {}
        for key, value in data.items():
            result[key] = add_ist_display_fields(value)
            if key.endswith("_at") and value:
                result[f"{key}_ist"] = format_timestamp(value)
        return result
    if isinstance(data, list):
        return [add_ist_display_fields(item) for item in data]
    return data


def safe_cell(value):
    return html.escape(str(value if value is not None else "—")).replace("|", "&#124;").replace("\n", " ")


# ==================================================
# OVERVIEW: SERVICES + EXISTING INCIDENTS
# ==================================================

def refresh_dashboard():
    services_data, services_error = api_get("/services")
    incidents_data, incidents_error = api_get("/incidents?limit=100")

    services = normalize_list(services_data, ["services", "items"])
    incidents = normalize_list(incidents_data, ["incidents", "items"])

    active = [i for i in incidents if i.get("status") in ACTIVE_STATUSES]
    resolved = [i for i in incidents if i.get("status") == "resolved"]

    healthy = sum(s.get("status") == "healthy" for s in services)
    unhealthy = sum(s.get("status") == "unhealthy" for s in services)
    unknown = sum(s.get("status") == "unknown" for s in services)
    investigating = sum(i.get("status") == "investigating" for i in active)

    overview = f"""
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px">
      <div class="metric-card"><div class="metric-label">Monitored Services</div><div class="metric-value">{len(services)}</div></div>
      <div class="metric-card"><div class="metric-label">Healthy Services</div><div class="metric-value metric-success">{healthy}</div></div>
      <div class="metric-card"><div class="metric-label">Unhealthy Services</div><div class="metric-value metric-danger">{unhealthy}</div></div>
      <div class="metric-card"><div class="metric-label">Unknown Services</div><div class="metric-value metric-warning">{unknown}</div></div>
      <div class="metric-card"><div class="metric-label">Active Incidents</div><div class="metric-value metric-warning">{len(active)}</div></div>
      <div class="metric-card"><div class="metric-label">Investigations Running</div><div class="metric-value">{investigating}</div></div>
    </div>
    """

    service_rows = [
        "| Service | Status | Requests | Error count | Error ratio | P95 latency (s) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for service in services:
        name = safe_cell(service.get("service", "Unknown"))
        status = str(service.get("status", "unknown")).lower()
        css_class = {"healthy": "status-healthy", "unhealthy": "status-unhealthy"}.get(status, "status-unknown")
        service_rows.append(
            f"| {name} | <span class='{css_class}'>{safe_cell(status.upper())}</span> "
            f"| {safe_cell(service.get('request_count'))} | {safe_cell(service.get('error_count'))} "
            f"| {safe_cell(service.get('error_ratio'))} | {safe_cell(service.get('p95_latency_seconds'))} |"
        )
    if not services:
        service_rows.append("| — | No service data available | — | — | — | — |")

    incident_rows = [
        "| ID | Suspected root cause / Service | Status | Created (IST) | Last updated (IST) |",
        "|---:|---|---|---|---|",
    ]
    for incident in incidents:
        incident_rows.append(
            f"| {safe_cell(incident.get('id'))} "
            f"| {safe_cell(incident.get('service', 'Unknown'))} "
            f"| {safe_cell(incident.get('status', 'Unknown'))} "
            f"| {safe_cell(format_timestamp(incident.get('created_at')))} "
            f"| {safe_cell(format_timestamp(incident.get('updated_at')))} |"
        )
    if not incidents:
        incident_rows.append("| — | No incidents found | — | — | — |")

    service_updated = format_timestamp((services_data or {}).get("updated_at"))
    errors = []
    if services_error:
        errors.append(f"Services API: {services_error}")
    if incidents_error:
        errors.append(f"Incidents API: {incidents_error}")

    if errors:
        connection_status = "### Backend connection issues\n" + "\n".join(f"- {safe_cell(e)}" for e in errors)
    else:
        connection_status = (
            "### Backend connected\n"
            f"Service snapshot updated: **{service_updated}** · "
            f"Incident records: **{len(incidents)}** · "
            f"Active: **{len(active)}** · Resolved: **{len(resolved)}**"
        )

    return overview, "\n".join(service_rows), "\n".join(incident_rows), connection_status


# ==================================================
# AI ANALYSIS: SELECT + MANUAL RCA + DISPLAY REPORT
# ==================================================

def refresh_investigable_incidents():
    data, error = api_get("/incidents?limit=100")
    if error:
        return gr.update(choices=[], value=None), f"Unable to load incidents: {error}"

    incidents = normalize_list(data, ["incidents", "items"])
    eligible = [
        incident for incident in incidents
        if incident.get("status") in INVESTIGABLE_STATUSES
    ]
    choices = [
        (
            f"#{incident.get('id')} · {incident.get('service')} · {incident.get('status')}",
            str(incident.get("id")),
        )
        for incident in eligible
    ]
    selected = choices[0][1] if choices else None
    message = (
        f"Loaded {len(choices)} incident(s) available for investigation. "
        "Incidents already investigating or resolved are excluded."
    )
    return gr.update(choices=choices, value=selected), message


def format_investigation_report(incident):
    investigation = incident.get("investigation") or {}
    rca = investigation.get("rca") or {}
    report = investigation.get("report")

    sections = []
    sections.append(f"## Incident #{incident.get('id')} · {incident.get('service', 'Unknown')}")
    sections.append(f"**Status:** {incident.get('status', 'Unknown')}  \n**Last updated:** {format_timestamp(incident.get('updated_at'))}")

    if isinstance(rca, dict) and rca:
        root_cause = rca.get("root_cause")
        confidence = rca.get("confidence")
        impact = rca.get("impact")
        if root_cause:
            sections.append("### Root cause\n" + (root_cause if isinstance(root_cause, str) else f"```json\n{json.dumps(root_cause, indent=2, default=str)}\n```"))
        if confidence is not None:
            sections.append("### Confidence\n" + (confidence if isinstance(confidence, str) else f"```json\n{json.dumps(confidence, indent=2, default=str)}\n```"))
        if impact:
            sections.append("### Impact\n" + (impact if isinstance(impact, str) else f"```json\n{json.dumps(impact, indent=2, default=str)}\n```"))
        for key, heading in [("evidence", "Evidence"), ("recommendations", "Recommendations"), ("competing_hypotheses", "Competing hypotheses")]:
            value = rca.get(key)
            if value:
                sections.append(f"### {heading}\n```json\n{json.dumps(value, indent=2, default=str)}\n```")

    if report:
        sections.append("### Investigation report\n" + str(report))
    elif not rca:
        sections.append("No structured RCA report was found in the persisted investigation payload.")

    return "\n\n".join(sections), add_ist_display_fields(investigation)


def run_manual_rca(incident_id):
    """Run RCA only after explicit user action, then fetch the persisted result."""
    if not incident_id:
        return "Select an incident first.", "", {}

    incident_id = str(incident_id).strip()
    try:
        response = requests.post(
            f"{DETECTOR_URL}/incidents/{incident_id}/investigate",
            timeout=190,
        )
        if not response.ok:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text
            return f"Investigation failed (HTTP {response.status_code}): {detail}", "", {"error": detail}

        incident, error = api_get(f"/incidents/{incident_id}")
        if error:
            return f"RCA completed, but fetching the saved report failed: {error}", "", response.json()

        report_markdown, investigation_json = format_investigation_report(incident)
        return f"Investigation completed for incident #{incident_id}.", report_markdown, investigation_json

    except requests.RequestException as exc:
        return f"Investigation request failed: {exc}", "", {"error": str(exc)}


def load_saved_analysis(incident_id):
    if not incident_id:
        return "Select an incident first.", "", {}
    incident, error = api_get(f"/incidents/{str(incident_id).strip()}")
    if error:
        return f"Unable to load incident: {error}", "", {}
    report, investigation = format_investigation_report(incident)
    if not investigation:
        return f"Incident #{incident_id} loaded, but no saved investigation is available yet.", report, {}
    return f"Loaded saved investigation for incident #{incident_id}.", report, investigation


# ==================================================
# SIMULATOR
# ==================================================

def run_request(method, url, payload=None, timeout=30):
    curl_command = f"curl -X {method} '{url}'"
    if payload is not None:
        curl_command += " -H 'Content-Type: application/json'" + f" -d '{json.dumps(payload)}'"
    try:
        response = requests.request(method, url, json=payload, timeout=timeout)
        try:
            body = json.dumps(response.json(), indent=2)
        except ValueError:
            body = response.text
        return (
            f"HTTP Status: {response.status_code}\n"
            f"Success: {'YES' if response.ok else 'NO'}\n\n"
            f"Equivalent curl command:\n{curl_command}\n\nResponse:\n{body}"
        )
    except requests.RequestException as exc:
        return f"Success: NO\nEquivalent curl command:\n{curl_command}\n\nRequest failed:\n{exc}"


def inject_errors():
    return run_request("POST", f"{INVENTORY_URL}/admin/fault", {"latency_ms": 0, "error_rate": 1})


def inject_latency():
    return run_request("POST", f"{INVENTORY_URL}/admin/fault", {"latency_ms": 3000, "error_rate": 0})


def inject_payment_errors():
    return run_request("POST", f"{PAYMENT_URL}/admin/fault", {"latency_ms": 0, "error_rate": 1})


def inject_payment_latency():
    return run_request("POST", f"{PAYMENT_URL}/admin/fault", {"latency_ms": 3000, "error_rate": 0})


def reset_inventory_fault():
    return run_request("POST", f"{INVENTORY_URL}/admin/fault/reset")


def reset_payment_fault():
    return run_request("POST", f"{PAYMENT_URL}/admin/fault/reset")


def reset_faults():
    inventory = run_request("POST", f"{INVENTORY_URL}/admin/fault/reset")
    payment = run_request("POST", f"{PAYMENT_URL}/admin/fault/reset")
    return "### Inventory reset\n" + inventory + "\n\n### Payment reset\n" + payment


def inject_database_timeout():
    """Inventory currently exposes a TimeoutError-backed database timeout fault."""
    return run_request("POST", f"{INVENTORY_URL}/admin/fault", {"latency_ms": 0, "error_rate": 1})


def generate_orders(count):
    results = []
    for index in range(int(count)):
        result = run_request(
            "POST",
            f"{GATEWAY_URL}/orders",
            {"product_id": "test-product", "quantity": 1},
        )
        results.append(f"ORDER {index + 1}\n{result}")
    return "\n\n" + ("\n" + "=" * 60 + "\n").join(results)


# ==================================================
# APPLICATION
# ==================================================

with gr.Blocks(title="AI Incident Commander") as demo:
    gr.HTML("""
    <div class="main-header">
      <h1>◈ AI Incident Commander</h1>
      <p>Agentic observability · Incident detection · Root cause intelligence</p>
    </div>
    """)

    with gr.Tabs():
        # OVERVIEW
        with gr.Tab("Overview"):
            gr.Markdown("## Command Center")
            refresh_btn = gr.Button("↻ Refresh Dashboard", variant="primary")
            connection_status = gr.Markdown()
            overview_output = gr.HTML()
            gr.Markdown("### Service Health")
            services_output = gr.Markdown()
            gr.Markdown("### Existing Incidents")
            incidents_output = gr.Markdown()

            dashboard_outputs = [overview_output, services_output, incidents_output, connection_status]
            refresh_btn.click(fn=refresh_dashboard, outputs=dashboard_outputs)
            gr.Timer(15).tick(fn=refresh_dashboard, outputs=dashboard_outputs)

        # SIMULATOR
        with gr.Tab("Simulator"):
            gr.Markdown("## Incident Simulation Lab")
            gr.Markdown(
                "Inject a controlled failure, generate traffic, then return to Overview. "
                "The background detector evaluates telemetry automatically; incident creation may take 15–30 seconds."
            )
            with gr.Accordion("Inventory Scenarios", open=True):
                with gr.Row():
                    inject_error_btn = gr.Button("Inventory HTTP 500 / Timeout", variant="stop")
                    inject_latency_btn = gr.Button("Inventory 3s Latency", variant="secondary")
                    reset_inventory_btn = gr.Button("Reset Inventory", variant="secondary")

            with gr.Accordion("Payment Scenarios", open=True):
                with gr.Row():
                    inject_payment_error_btn = gr.Button("Payment HTTP 500 / Timeout", variant="stop")
                    inject_payment_latency_btn = gr.Button("Payment 3s Latency", variant="secondary")
                    reset_payment_btn = gr.Button("Reset Payment", variant="secondary")

            with gr.Accordion("Combined and Clean Scenarios", open=False):
                gr.Markdown(
                    "Use the fault CTAs above, then generate traffic. "
                    "Pool exhaustion and database-unavailable CTAs require real database metrics and are not fabricating live faults."
                )
                reset_btn = gr.Button("Reset All Faults", variant="secondary")
            gr.Markdown("### Generate Test Traffic")
            order_count = gr.Slider(minimum=1, maximum=50, value=10, step=1, label="Number of orders")
            generate_btn = gr.Button("Generate Orders", variant="primary")
            simulator_output = gr.Textbox(label="Execution Logs", lines=18, interactive=False)
            inject_error_btn.click(fn=inject_database_timeout, outputs=simulator_output)
            inject_latency_btn.click(fn=inject_latency, outputs=simulator_output)
            reset_inventory_btn.click(fn=reset_inventory_fault, outputs=simulator_output)
            inject_payment_error_btn.click(fn=inject_payment_errors, outputs=simulator_output)
            inject_payment_latency_btn.click(fn=inject_payment_latency, outputs=simulator_output)
            reset_payment_btn.click(fn=reset_payment_fault, outputs=simulator_output)
            reset_btn.click(fn=reset_faults, outputs=simulator_output)
            generate_btn.click(fn=generate_orders, inputs=order_count, outputs=simulator_output)

        # AI ANALYSIS
        with gr.Tab("AI Analysis"):
            gr.Markdown("## On-demand Root Cause Analysis")
            gr.Markdown(
                "Select an existing active incident and explicitly run the investigation. "
                "Refreshing this tab or the dashboard never invokes the LLM."
            )
            with gr.Row():
                incident_selector = gr.Dropdown(
                    label="Incident to investigate",
                    choices=[],
                    value=None,
                    interactive=True,
                    scale=4,
                )
                refresh_choices_btn = gr.Button("Refresh Incidents", scale=1)
            incident_choices_status = gr.Markdown("Click Refresh Incidents to load eligible incidents.")
            with gr.Row():
                load_saved_btn = gr.Button("Load Saved Analysis", variant="secondary")
                run_rca_btn = gr.Button("Investigate Incident", variant="primary")
            rca_status = gr.Markdown()
            rca_report = gr.Markdown()
            rca_json = gr.JSON(label="Persisted Investigation Data")

            refresh_choices_btn.click(
                fn=refresh_investigable_incidents,
                outputs=[incident_selector, incident_choices_status],
            )
            load_saved_btn.click(
                fn=load_saved_analysis,
                inputs=incident_selector,
                outputs=[rca_status, rca_report, rca_json],
            )
            run_rca_btn.click(
                fn=run_manual_rca,
                inputs=incident_selector,
                outputs=[rca_status, rca_report, rca_json],
            )

        # STATIC TOPOLOGY
        with gr.Tab("Service Topology"):
            gr.Markdown("## Service Dependency Map")
            gr.HTML("""
            <div style="background:#111c2e;border:1px solid #263247;border-radius:12px;padding:28px;color:#e2e8f0;text-align:center">
              <div class="topology-node" style="margin:auto">API Gateway<div style="color:#94a3b8;font-size:12px">:8000</div></div>
              <div class="topology-arrow">↓</div>
              <div class="topology-node" style="margin:auto">Order Service<div style="color:#94a3b8;font-size:12px">:8001</div></div>
              <div style="display:flex;justify-content:center;gap:30px;flex-wrap:wrap">
                <div><div class="topology-arrow">↓</div><div class="topology-node">Inventory Service<div style="color:#94a3b8;font-size:12px">:8003</div></div></div>
                <div><div class="topology-arrow">↓</div><div class="topology-node">Payment Service<div style="color:#94a3b8;font-size:12px">:8002</div></div></div>
              </div>
            </div>
            """)
            gr.Markdown(
                "**Dependency flow**\n\n"
                "- API Gateway → Order Service\n"
                "- Order Service → Inventory Service\n"
                "- Order Service → Payment Service\n\n"
                "This is the static service architecture."
            )

    demo.load(
        fn=refresh_dashboard,
        outputs=[overview_output, services_output, incidents_output, connection_status],
    )


demo.launch(
    server_name="0.0.0.0",
    server_port=7860,
    css=CUSTOM_CSS,
    theme=gr.themes.Base(primary_hue="blue", neutral_hue="slate"),
)

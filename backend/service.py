
import os
import time
import json
import random
import logging
from uuid import uuid4
from datetime import datetime, timezone

import requests
from fastapi import FastAPI, HTTPException
from prometheus_client import (
    Counter,
    Histogram,
    Gauge,
    generate_latest,
    CONTENT_TYPE_LATEST,
)
from fastapi.responses import Response

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
    OTLPSpanExporter,
)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor


# --------------------------------------------------
# Service configuration
# --------------------------------------------------

SERVICE_NAME = os.getenv("SERVICE_NAME", "api-gateway")
PORT = int(os.getenv("PORT", "8000"))

ORDER_URL = os.getenv("ORDER_URL", "http://order-service:8001")
PAYMENT_URL = os.getenv("PAYMENT_URL", "http://payment-service:8002")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory-service:8003")

OTEL_ENDPOINT = os.getenv(
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "http://otel-collector:4317"
)


# --------------------------------------------------
# Structured logging
# --------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(SERVICE_NAME)


def log_event(level, message, **attributes):
    span_context = trace.get_current_span().get_span_context()

    trace_id = None
    span_id = None

    if span_context.is_valid:
        trace_id = format(span_context.trace_id, "032x")
        span_id = format(span_context.span_id, "016x")

    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "service": SERVICE_NAME,
        "level": level,
        "message": message,
        "trace_id": trace_id,
        "span_id": span_id,
        **attributes,
    }

    print(json.dumps(event), flush=True)


# --------------------------------------------------
# OpenTelemetry tracing
# --------------------------------------------------

resource = Resource.create({
    "service.name": SERVICE_NAME,
    "deployment.environment": "development",
})

provider = TracerProvider(resource=resource)

provider.add_span_processor(
    BatchSpanProcessor(
        OTLPSpanExporter(
            endpoint=OTEL_ENDPOINT,
            insecure=True,
        )
    )
)

trace.set_tracer_provider(provider)

tracer = trace.get_tracer(SERVICE_NAME)

RequestsInstrumentor().instrument()


# --------------------------------------------------
# Prometheus metrics
# --------------------------------------------------

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["service", "endpoint", "method", "status"],
)

DATABASE_POOL_ACTIVE = Gauge(
    "database_pool_active_connections",
    "Active database connections",
    ["service"],
)
DATABASE_POOL_IDLE = Gauge(
    "database_pool_idle_connections",
    "Idle database connections",
    ["service"],
)
DATABASE_POOL_MAX = Gauge(
    "database_pool_max_connections",
    "Maximum database pool size",
    ["service"],
)
DATABASE_POOL_PENDING = Gauge(
    "database_pool_pending_requests",
    "Pending database connection requests",
    ["service"],
)
DATABASE_ACQUISITION_TIMEOUTS = Counter(
    "database_connection_acquisition_timeout_total",
    "Database connection acquisition timeouts",
    ["service"],
)
DATABASE_AVAILABLE = Gauge(
    "database_available",
    "Database availability (1 available, 0 unavailable)",
    ["service"],
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["service", "endpoint"],
)

ERROR_COUNT = Counter(
    "application_errors_total",
    "Application errors",
    ["service", "error_type"],
)


# --------------------------------------------------
# FastAPI application
# --------------------------------------------------

app = FastAPI(title=f"{SERVICE_NAME} API")

# The ASGI instrumentation evaluates this expression against the complete request
# URL (for example, ``http://api-gateway:8000/metrics``), not just the path.
# Keep the leading ``.*`` so the match works for every service hostname and port.
# These routes are scraped or probed infrastructure endpoints, rather than
# customer-facing transactions, and must not be exported to Tempo.
OTEL_EXCLUDED_URLS = r".*/(?:health|metrics)(?:/|$|\?)"

FastAPIInstrumentor.instrument_app(
    app,
    excluded_urls=OTEL_EXCLUDED_URLS,
)

fault_config = {
    "latency_ms": 0,
    "error_rate": 0,
}


def should_fail():
    return random.random() < fault_config["error_rate"]


def apply_latency():
    delay = fault_config["latency_ms"] / 1000

    if delay > 0:
        time.sleep(delay)


def record_request(endpoint, method, status, duration):
    REQUEST_COUNT.labels(
        SERVICE_NAME,
        endpoint,
        method,
        str(status),
    ).inc()

    REQUEST_LATENCY.labels(
        SERVICE_NAME,
        endpoint,
    ).observe(duration)


# --------------------------------------------------
# Middleware: metrics + request logging
# --------------------------------------------------

@app.middleware("http")
async def telemetry_middleware(request, call_next):
    start = time.perf_counter()
    status = 500

    try:
        response = await call_next(request)
        status = response.status_code
        return response

    except Exception as exc:
        log_event(
            "ERROR",
            "Unhandled request exception",
        error_type=type(exc).__name__,
        error_message=str(exc),
        error=str(exc),
        operation=f"{request.method} {request.url.path}",
        path=request.url.path,
        )
        raise

    finally:
        duration = time.perf_counter() - start

        record_request(
            request.url.path,
            request.method,
            status,
            duration,
        )

        log_event(
            "INFO",
            "HTTP request completed",
            path=request.url.path,
            method=request.method,
            status=status,
            duration_ms=round(duration * 1000, 2),
        )


# --------------------------------------------------
# Health and telemetry endpoints
# --------------------------------------------------

@app.get("/health")
def health():
    return {
        "service": SERVICE_NAME,
        "status": "healthy",
    }


@app.get("/metrics")
def metrics():
    return Response(
        generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


@app.get("/admin/fault")
def get_fault():
    return {
        "service": SERVICE_NAME,
        "fault_config": fault_config,
    }


@app.post("/admin/fault")
def inject_fault(config: dict):
    latency = int(config.get("latency_ms", 0))
    error_rate = float(config.get("error_rate", 0))

    if latency < 0 or latency > 30000:
        raise HTTPException(400, "latency_ms must be 0-30000")

    if not 0 <= error_rate <= 1:
        raise HTTPException(400, "error_rate must be between 0 and 1")

    fault_config["latency_ms"] = latency
    fault_config["error_rate"] = error_rate

    log_event(
        "WARNING",
        "Fault configuration updated",
        **fault_config,
    )

    return {
        "message": "Fault configuration updated",
        "config": fault_config,
    }


@app.post("/admin/fault/reset")
def reset_fault():
    fault_config["latency_ms"] = 0
    fault_config["error_rate"] = 0

    return {"message": "Faults reset", "config": fault_config}


# --------------------------------------------------
# Business operations
# --------------------------------------------------

def call_service(url, payload):
    response = requests.post(
        url,
        json=payload,
        timeout=15,
    )
    response.raise_for_status()
    return response.json()


@app.get("/")
def root():
    return {
        "service": SERVICE_NAME,
        "message": "Service is running",
    }


@app.post("/orders")
def create_order():
    order_id = str(uuid4())

    with tracer.start_as_current_span("create-order") as span:
        span.set_attribute("order.id", order_id)

        log_event(
            "INFO",
            "Order creation started",
            order_id=order_id,
        )

        try:
            if SERVICE_NAME == "api-gateway":
                result = call_service(
                    f"{ORDER_URL}/orders",
                    {"order_id": order_id},
                )

                return {
                    "order_id": order_id,
                    "result": result,
                }

            elif SERVICE_NAME == "order-service":

                inventory = call_service(
                    f"{INVENTORY_URL}/inventory/check",
                    {"order_id": order_id},
                )

                payment = call_service(
                    f"{PAYMENT_URL}/payments",
                    {"order_id": order_id},
                )

                return {
                    "order_id": order_id,
                    "inventory": inventory,
                    "payment": payment,
                    "status": "completed",
                }

            else:
                raise HTTPException(
                    404,
                    "Orders endpoint not available"
                )

        except requests.RequestException as exc:
            span.record_exception(exc)
            span.set_attribute("error", True)

            ERROR_COUNT.labels(
                SERVICE_NAME,
                "dependency_failure",
            ).inc()

            log_event(
                "ERROR",
                "Order dependency failed",
                order_id=order_id,
                operation="POST /orders",
                error_type=type(exc).__name__,
                error_message=str(exc),
                error=str(exc),
            )

            raise HTTPException(
                502,
                "Order processing failed"
            )


@app.post("/inventory/check")
def check_inventory(payload: dict):
    start = time.perf_counter()

    with tracer.start_as_current_span("inventory-check") as span:
        span.set_attribute("order.id", payload.get("order_id", ""))

        apply_latency()

        if should_fail():
            ERROR_COUNT.labels(
                SERVICE_NAME,
                "inventory_failure",
            ).inc()

            DATABASE_ACQUISITION_TIMEOUTS.labels(SERVICE_NAME).inc()

            timeout_error = TimeoutError(
                "Database connection acquisition timed out"
            )
            span.record_exception(timeout_error)
            span.set_attribute("error", True)
            span.set_attribute("error.type", "TimeoutError")
            span.set_attribute("http.status_code", 500)
            span.set_attribute("http.response.status_code", 500)
            span.set_status(Status(StatusCode.ERROR, str(timeout_error)))

            log_event(
                "ERROR",
                "Inventory check failed",
                order_id=payload.get("order_id"),
                operation="POST /inventory/check",
                error_type="TimeoutError",
                error_message=str(timeout_error),
                error=str(timeout_error),
            )

            raise HTTPException(
                500,
                "Inventory database timeout"
            )

        duration = time.perf_counter() - start

        log_event(
            "INFO",
            "Inventory check completed",
            duration_ms=round(duration * 1000, 2),
        )

        return {
            "available": True,
            "quantity": random.randint(1, 50),
        }


@app.post("/payments")
def process_payment(payload: dict):
    start = time.perf_counter()

    with tracer.start_as_current_span("process-payment") as span:
        span.set_attribute("order.id", payload.get("order_id", ""))

        apply_latency()

        if should_fail():
            ERROR_COUNT.labels(
                SERVICE_NAME,
                "payment_failure",
            ).inc()

            timeout_error = TimeoutError("Payment gateway timeout")
            span.record_exception(timeout_error)
            span.set_attribute("error", True)
            span.set_attribute("error.type", "TimeoutError")
            span.set_attribute("http.status_code", 500)
            span.set_attribute("http.response.status_code", 500)
            span.set_status(Status(StatusCode.ERROR, str(timeout_error)))

            log_event(
                "ERROR",
                "Payment processing failed",
                order_id=payload.get("order_id"),
                operation="POST /payments",
                error_type="TimeoutError",
                error_message=str(timeout_error),
                error=str(timeout_error),
            )

            raise HTTPException(
                500,
                "Payment gateway timeout"
            )

        duration = time.perf_counter() - start

        log_event(
            "INFO",
            "Payment completed",
            duration_ms=round(duration * 1000, 2),
        )

        return {
            "payment_status": "success",
            "transaction_id": str(uuid4()),
        }

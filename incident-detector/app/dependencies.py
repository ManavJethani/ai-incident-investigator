"""Dependencies for the incident detector application."""
SERVICE_DEPENDENCIES = {
    "api-gateway": [
        "order-service"
    ],
    "order-service": [
        "inventory-service",
        "payment-service"
    ],
    "inventory-service": [],
    "payment-service": []
}
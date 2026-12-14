"""Shared data models for incident investigation."""
from pydantic import BaseModel, Field, field_validator

from app.config import ALLOWED_SERVICES, TEST_DEFAULT_WINDOW_MINUTES


class InvestigationRequest(BaseModel):

    service: str

    window_minutes: int = Field(
        default=TEST_DEFAULT_WINDOW_MINUTES,
        ge=1,
        le=60
    )

    @field_validator("service")
    @classmethod
    def validate_service(cls, value):
        if value not in ALLOWED_SERVICES:
            raise ValueError("Unsupported service")

        return value
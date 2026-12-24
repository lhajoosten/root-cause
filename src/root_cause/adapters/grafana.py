"""Take only allowlisted routing labels from an already authenticated envelope."""

import json
import re
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from root_cause.domain.model import Incident

from .payload import parse_object


class External(BaseModel):
    """Project the external webhook onto an allowlist before it crosses the adapter."""

    model_config = ConfigDict(frozen=True, strict=True, extra="ignore")


class Labels(External):
    alertname: Literal["High5xx"]
    env: Literal["test"]
    service: Literal["inference-api"]
    cluster: Literal["lab"]
    namespace: Literal["ai"]


class Alert(External):
    labels: Labels
    status: Literal["firing", "resolved"]
    fingerprint: str = Field(pattern=r"^[a-f0-9]{16}$")
    startsAt: AwareDatetime

    @field_validator("startsAt", mode="before")
    @classmethod
    def validate_timestamp(cls, value: object) -> datetime:
        pattern = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})"
        if not isinstance(value, str) or re.fullmatch(pattern, value) is None:
            raise ValueError("Expected RFC 3339 with at most microsecond precision")
        try:
            return datetime.fromisoformat(value).astimezone(UTC)
        except OverflowError as exc:
            raise ValueError("timestamp outside UTC range") from exc


class Webhook(External):
    version: Literal["1"]
    orgId: Annotated[int, Field(ge=1, le=1)]
    truncatedAlerts: Annotated[int, Field(ge=0, le=0)]
    alerts: tuple[Alert, ...] = Field(min_length=1, max_length=20)


def episode(alert: Alert) -> Incident:
    start = alert.startsAt.astimezone(UTC)
    parts = ["amg-lab", 1, "lab-ai-test", alert.fingerprint, start.isoformat()]
    key = sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()
    return Incident(key=key, scope="lab-ai-test", start=start)


def decode(raw: bytes) -> tuple[Incident, ...]:
    """Reject malformed batches atomically. Resolved alerts never start investigations."""
    message = Webhook.model_validate_json(json.dumps(parse_object(raw)))
    unique = dict.fromkeys(episode(item) for item in message.alerts if item.status == "firing")
    return tuple(unique)

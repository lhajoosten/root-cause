"""One idempotent evaluation per episode and policy revision."""

from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal, Protocol, Self
from uuid import uuid4

from pydantic import AwareDatetime, Field, model_validator

from root_cause.domain.model import (
    Correlation,
    Draft,
    Finding,
    Incident,
    Record,
    Signal,
    Window,
    assemble,
    correlate,
    decide,
)

type Reason = Literal[
    "invalid_response", "timeout", "access", "rate_limit", "transport", "refused", "incomplete"
]


class Failure(Record):
    reason: Reason


class SourceIssue(Record):
    signal: Signal
    reason: Reason


class Telemetry(Protocol):
    @property
    def failures(self) -> tuple[SourceIssue, ...]: ...

    async def collect(self, incident: Incident) -> Window: ...


class Assessment(Protocol):
    async def assess(self, facts: Correlation) -> Draft | Failure: ...


class Report(Record):
    revision: str = Field(pattern=r"^[a-z0-9-]{1,48}$")
    run_id: str = Field(pattern="^[0-9a-f]{32}$")
    collected_at: AwareDatetime
    digest: str
    finding: Finding
    issue: Reason | None
    source_issues: tuple[SourceIssue, ...] = ()

    @model_validator(mode="after")
    def verify(self) -> Self:
        """A syntactically valid but inconsistent cached finding cannot count as success."""
        value = self.finding
        left, right = value.correlation.evidence
        window = Window(
            scope=value.incident.scope,
            end=value.window_end,
            api_5xx=left.series,
            upstream_429=right.series,
        )
        draft = None
        if value.analysis == "accepted":
            draft = Draft(
                hypothesis=value.hypothesis, support=value.support, next_check=value.next_check
            )
        if assemble(value.incident, window, value.analysis, draft) != value:
            raise ValueError("inconsistent evidence")
        if (value.analysis in {"unavailable", "rejected"}) != (self.issue is not None):
            raise ValueError("inconsistent model status")
        if any(failure.signal not in value.missing for failure in self.source_issues):
            raise ValueError("invalid source issue")
        if self.digest != digest(value):
            raise ValueError("unexpected finding digest")
        return self


def digest(value: Finding) -> str:
    return sha256(value.model_dump_json().encode()).hexdigest()


class Store(Protocol):
    async def get(self, incident: Incident, revision: str) -> Report | None: ...
    async def create(self, report: Report) -> bool: ...


class CorruptReport(Exception):
    """Storage returned an invalid object or one belonging to a different episode."""


def checked(raw: bytes, episode: Incident, revision: str) -> Report:
    try:
        report = Report.model_validate_json(raw)
    except ValueError as exc:
        raise CorruptReport from exc
    if report.finding.incident != episode or report.revision != revision:
        raise CorruptReport
    return report


async def evaluate(
    episode: Incident, window: Window, model: Assessment
) -> tuple[Finding, Reason | None]:
    facts = correlate(episode, window)
    if facts.relation != "coincident":
        return assemble(episode, window, "skipped", None), None
    result = await model.assess(facts)
    if isinstance(result, Failure):
        rejected = result.reason in {"refused", "incomplete", "invalid_response"}
        return assemble(
            episode, window, "rejected" if rejected else "unavailable", None
        ), result.reason
    if not decide(facts, result):
        return assemble(episode, window, "rejected", None), "invalid_response"
    return assemble(episode, window, "accepted", result), None


async def investigate(
    episode: Incident, revision: str, data: Telemetry, model: Assessment, store: Store
) -> tuple[Report, bool]:
    existing = await store.get(episode, revision)
    if existing is not None:
        return existing, True
    window = await data.collect(episode)
    now = datetime.now(UTC)
    finding, issue = await evaluate(episode, window, model)
    report = Report(
        revision=revision,
        run_id=uuid4().hex,
        collected_at=now,
        digest=digest(finding),
        finding=finding,
        issue=issue,
        source_issues=data.failures,
    )
    if await store.create(report):
        return report, False
    winner = await store.get(episode, revision)
    if winner is None:
        raise CorruptReport
    return winner, True

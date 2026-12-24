"""Closed contracts for minute-level incident evidence."""

from datetime import UTC
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

State = Literal["present", "absent", "unavailable", "stale", "truncated"]
Signal = Literal["api_5xx", "upstream_429"]
Ref = Literal["E1", "E2"]
Count = Annotated[int, Field(ge=0, le=10**9)]
Counts = tuple[Count, Count, Count, Count, Count]
Hypothesis = Literal["upstream_throttling", "inconclusive"]
Check = Literal["compare_request_traces", "verify_telemetry"]
Outcome = Literal["accepted", "skipped", "rejected", "unavailable"]


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class Incident(Record):
    key: str = Field(pattern="^[0-9a-f]{64}$")
    scope: Literal["lab-ai-test"]
    start: AwareDatetime


class Series(Record):
    state: State
    counts: Counts | None

    @model_validator(mode="after")
    def check_counts(self) -> Self:
        if (self.state == "present") != (self.counts is not None):
            raise ValueError("Only complete series have five counts")
        return self


class Window(Record):
    scope: Literal["lab-ai-test"]
    end: AwareDatetime
    api_5xx: Series
    upstream_429: Series


class Evidence(Record):
    id: Ref
    signal: Signal
    source: Literal["prometheus"]
    query_id: Literal["api_5xx.v1", "upstream_429.v1"]
    series: Series


class Correlation(Record):
    evidence: tuple[Evidence, Evidence]
    relation: Literal["coincident", "unsupported", "insufficient"]


class Draft(Record):
    hypothesis: Hypothesis
    support: tuple[Ref, ...]
    next_check: Check


class Finding(Record):
    schema_version: Literal["1.0"]
    incident: Incident
    window_end: AwareDatetime
    correlation: Correlation
    analysis: Outcome
    hypothesis: Hypothesis
    support: tuple[Ref, ...]
    next_check: Check
    certainty: Literal["possible", "unknown"]
    run_status: Literal["complete", "partial"]
    missing: tuple[Signal, ...]
    mode: Literal["preview"]


def elevated(series: Series) -> bool:
    values = series.counts
    return values is not None and max(values[:3]) <= 1 and min(values[3:]) >= 5


def correlate(incident: Incident, window: Window) -> Correlation:
    """Refuse cross-scope joins and never infer zero for missing observations."""
    expected = incident.start.replace(second=0, microsecond=0)
    if window.scope != incident.scope or window.end != expected:
        raise ValueError("Mismatched evidence location or interval")
    left = Evidence(
        id="E1", signal="api_5xx", source="prometheus", query_id="api_5xx.v1", series=window.api_5xx
    )
    right = Evidence(
        id="E2",
        signal="upstream_429",
        source="prometheus",
        query_id="upstream_429.v1",
        series=window.upstream_429,
    )
    if any(item.series.state != "present" for item in (left, right)):
        return Correlation(evidence=(left, right), relation="insufficient")
    both = elevated(left.series) and elevated(right.series)
    return Correlation(evidence=(left, right), relation="coincident" if both else "unsupported")


def decide(facts: Correlation, draft: Draft) -> bool:
    """Only supported combinations may contribute to a finding."""
    if facts.relation != "coincident":
        return False
    if draft.hypothesis == "inconclusive":
        return not draft.support and draft.next_check == "verify_telemetry"
    return sorted(draft.support) == ["E1", "E2"] and draft.next_check == "compare_request_traces"


def assemble(incident: Incident, window: Window, outcome: Outcome, draft: Draft | None) -> Finding:
    result = correlate(incident, window)
    if (outcome == "accepted") != (draft is not None):
        raise ValueError("inconsistent decision")
    if draft is not None and not decide(result, draft):
        raise ValueError("unsupported draft")
    missing = tuple(e.signal for e in result.evidence if e.series.state != "present")
    choice = draft or Draft(hypothesis="inconclusive", support=(), next_check="verify_telemetry")
    possible = choice.hypothesis == "upstream_throttling"
    degraded = bool(missing) or outcome in ("rejected", "unavailable")
    return Finding(
        schema_version="1.0",
        incident=incident,
        window_end=window.end.astimezone(UTC),
        correlation=result,
        analysis=outcome,
        missing=missing,
        mode="preview",
        hypothesis=choice.hypothesis,
        support=tuple(sorted(choice.support)),
        next_check=choice.next_check,
        certainty="possible" if possible else "unknown",
        run_status="partial" if degraded else "complete",
    )

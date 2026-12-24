import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from root_cause.adapters.grafana import decode
from root_cause.domain.model import Draft, Series, Window, correlate, decide, elevated

CASE = Path(__file__).parent / "fixtures/high-5xx"
ALERT = (CASE / "grafana.json").read_bytes()
INCIDENT = decode(ALERT)[0]
WINDOW = Window.model_validate_json((CASE / "series.json").read_bytes())


@pytest.mark.parametrize("name", ["draft", "finding"])
def test_snapshot(name: str) -> None:
    schema = json.loads(Path(f"contracts/{name}.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(json.loads((CASE / f"{name}.json").read_bytes()))


@given(st.integers(0, 10), st.integers(0, 10))
def test_thresholds(before: int, after: int) -> None:
    series = Series(state="present", counts=(before, 0, 1, after, 5))
    assert elevated(series) == (before <= 1 and after >= 5)


@pytest.mark.parametrize("state", ["absent", "unavailable", "stale", "truncated"])
def test_incomplete(state: str) -> None:
    incomplete = Series.model_validate({"state": state, "counts": None})
    facts = correlate(INCIDENT, WINDOW.model_copy(update={"api_5xx": incomplete}))
    assert facts.relation == "insufficient"


def test_measured_zero_is_counterevidence() -> None:
    observed = Series(state="present", counts=(0, 0, 0, 0, 0))
    assert (
        correlate(INCIDENT, WINDOW.model_copy(update={"upstream_429": observed})).relation
        == "unsupported"
    )


def test_model_cannot_duplicate_support() -> None:
    draft = Draft(
        hypothesis="upstream_throttling", support=("E1", "E1"), next_check="compare_request_traces"
    )
    assert not decide(correlate(INCIDENT, WINDOW), draft)


def test_grouping_and_timezone() -> None:
    data = json.loads(ALERT)
    entry = data["alerts"][0]
    data["alerts"] += [
        entry,
        dict(entry, status="resolved"),
        dict(entry, startsAt="2026-12-17T10:01:15Z"),
    ]
    episodes = decode(json.dumps(data).encode())
    assert len(episodes) == 2
    assert episodes[0] == decode(ALERT.replace(b"10:00:15Z", b"11:00:15+01:00"))[0]
    assert episodes[0].key != episodes[1].key


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b"15Z", b"15"),
        (b"15Z", b"15.1234567Z"),
        (b'"orgId": 1', b'"orgId": true'),
        (b'"truncatedAlerts": 0', b'"truncatedAlerts": 1'),
        (b'"lab"', b'"untrusted"'),
        (b'"orgId"', b'"orgId":1,"orgId"'),
    ],
)
def test_untrusted_webhook(old: bytes, new: bytes) -> None:
    with pytest.raises(ValueError):
        decode(ALERT.replace(old, new))

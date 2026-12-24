"""Query two pre-aggregated minute gauges, checking source timestamps independently."""

import asyncio
import json
import random
import re
from dataclasses import dataclass, field
from time import monotonic

import aiohttp
from pydantic import BaseModel, ConfigDict

from root_cause.application.investigate import Reason, SourceIssue
from root_cause.domain.model import Incident, Series, Signal, Window

from .http import PolicyError, ServiceError, Token, body, check
from .payload import parse_object

SCOPE = "https://prometheus.monitor.azure.com/.default"


@dataclass(frozen=True)
class Query:
    signal: Signal
    end: int

    @property
    def labels(self) -> dict[str, str]:
        result = {"cluster": "lab", "namespace": "ai", "service": "inference-api", "env": "test"}
        if self.signal == "upstream_429":
            result["deployment"] = "model-test"
        return result

    @property
    def times(self) -> tuple[int, ...]:
        return tuple(range(self.end - 240, self.end + 1, 60))

    def params(self, freshness: bool) -> dict[str, str]:
        labels = ",".join(f'{key}="{value}"' for key, value in self.labels.items())
        selector = f"rc_{self.signal}_1m{{{labels}}}"
        return {
            "query": f"timestamp({selector})" if freshness else selector,
            "start": str(self.times[0]),
            "end": str(self.end),
            "step": "60",
        }


class Samples(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    metric: dict[str, str]
    values: list[tuple[int, str]]


def points(query: Query, raw: bytes) -> dict[int, str] | None:
    payload = parse_object(raw)
    data = payload.get("data")
    if (
        payload.get("status") != "success"
        or not isinstance(data, dict)
        or data.get("resultType") != "matrix"
    ):
        raise ValueError("invalid matrix")
    result = data.get("result")
    if not isinstance(result, list) or len(result) > 1:
        raise ValueError("ambiguous response")
    if payload.get("warnings"):
        return {}
    if not result:
        return None
    samples = Samples.model_validate_json(json.dumps(result[0]))
    labels = samples.metric.copy()
    expected = f"rc_{query.signal}_1m"
    if labels.pop("__name__", expected) != expected or labels != query.labels:
        raise PolicyError
    readings = dict(samples.values)
    if len(readings) != len(samples.values) or not readings.keys() <= set(query.times):
        raise ValueError("duplicate or misaligned samples")
    return readings


def count(raw: str) -> int:
    if not re.fullmatch(r"[0-9]{1,10}(?:\.0+)?", raw):
        raise ValueError("not a nonnegative minute count")
    return int(raw.partition(".")[0])


def normalize(query: Query, raw: bytes, timestamps: bytes) -> Series:
    values = points(query, raw)
    stamps = points(query, timestamps)
    if values is None:
        return Series(state="absent", counts=None)
    if len(values) != 5:
        return Series(state="truncated", counts=None)
    if not stamps or any(count(stamps.get(t, "0")) != t for t in query.times):
        return Series(state="stale", counts=None)
    return Series.model_validate(
        {"state": "present", "counts": tuple(count(values[t]) for t in query.times)}
    )


@dataclass
class Prometheus:
    session: aiohttp.ClientSession
    origin: str
    token: Token
    issues: dict[Signal, Reason] = field(default_factory=dict, init=False)
    retries: int = field(default=0, init=False)

    duration_ms: dict[Signal, int] = field(default_factory=dict, init=False)

    @property
    def failures(self) -> tuple[SourceIssue, ...]:
        return tuple(SourceIssue(signal=k, reason=v) for k, v in sorted(self.issues.items()))

    async def request(self, query: Query, freshness: bool) -> bytes:
        try:
            async with asyncio.timeout(5):
                bearer = await self.token(SCOPE)
                async with self.session.get(
                    self.origin + "/api/v1/query_range",
                    headers={"Authorization": "Bearer " + bearer},
                    params=query.params(freshness),
                    allow_redirects=False,
                ) as response:
                    check(response)
                    return await body(response)
        except TimeoutError as exc:
            raise ServiceError("timeout") from exc
        except aiohttp.ClientError as exc:
            raise ServiceError("transport") from exc

    async def read(self, query: Query, freshness: bool) -> bytes:
        try:
            return await self.request(query, freshness)
        except ServiceError as exc:
            if exc.reason not in {"transport", "timeout", "rate_limit"} or exc.delay > 2:
                raise
            self.retries += 1
            await asyncio.sleep(exc.delay + random.uniform(0.01, 0.12))
        return await self.request(query, freshness)

    async def series(self, query: Query) -> Series:
        started = monotonic()
        try:
            raw = await self.read(query, False)
            freshness = await self.read(query, True)
            return normalize(query, raw, freshness)
        except ServiceError as exc:
            self.issues[query.signal] = exc.reason
            if exc.reason == "incomplete":
                return Series(state="truncated", counts=None)
        except ValueError:
            self.issues[query.signal] = "invalid_response"
        finally:
            self.duration_ms[query.signal] = round((monotonic() - started) * 1000)
        return Series(state="unavailable", counts=None)

    async def collect(self, incident: Incident) -> Window:
        self.issues.clear()
        self.retries = 0
        end = incident.start.replace(second=0, microsecond=0)
        epoch = int(end.timestamp())
        try:
            async with asyncio.TaskGroup() as group:
                left = group.create_task(self.series(Query("api_5xx", epoch)))
                right = group.create_task(self.series(Query("upstream_429", epoch)))
        except* PolicyError as errors:
            raise PolicyError from errors
        return Window(
            scope=incident.scope, end=end, api_5xx=left.result(), upstream_429=right.result()
        )

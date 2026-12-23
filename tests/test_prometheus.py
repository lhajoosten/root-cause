import asyncio
import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from hypothesis import given
from hypothesis import strategies as st

from root_cause.adapters.grafana import decode
from root_cause.adapters.http import PolicyError
from root_cause.adapters.prometheus import SCOPE, Prometheus, Query, normalize

ALERT = decode(Path("tests/fixtures/high-5xx/grafana.json").read_bytes())[0]
QUERY = Query("api_5xx", int(ALERT.start.timestamp()) - 15)


def response(query: Query, *, freshness: bool = False) -> bytes:
    points = [[stamp, str(stamp if freshness else 1)] for stamp in query.times]
    series = {"metric": query.labels, "values": points}
    return json.dumps(
        {"status": "success", "data": {"resultType": "matrix", "result": [series]}}
    ).encode()


@given(st.permutations(range(5)))
def test_points_follow_time(order: list[int]) -> None:
    data = json.loads(response(QUERY))
    series = data["data"]["result"][0]
    series["values"] = [[QUERY.times[i], str(i)] for i in order]
    assert normalize(QUERY, json.dumps(data).encode(), response(QUERY, freshness=True)).counts == (
        0,
        1,
        2,
        3,
        4,
    )


@pytest.mark.parametrize("value", ["-1", "NaN", "Inf", "1.1", "1e9999"])
def test_invalid_readings(value: str) -> None:
    raw = response(QUERY).replace(b'"1"', json.dumps(value).encode())
    with pytest.raises(ValueError):
        normalize(QUERY, raw, response(QUERY, freshness=True))


def test_scope_confusion() -> None:
    with pytest.raises(PolicyError):
        normalize(
            QUERY, response(QUERY).replace(b'"lab"', b'"prod"'), response(QUERY, freshness=True)
        )


def test_stale_and_truncated() -> None:
    assert normalize(QUERY, response(QUERY), response(QUERY)).state == "stale"
    data = json.loads(response(QUERY))
    data["data"]["result"][0]["values"].pop()
    assert (
        normalize(QUERY, json.dumps(data).encode(), response(QUERY, freshness=True)).state
        == "truncated"
    )
    data["data"]["result"] = []
    assert (
        normalize(QUERY, json.dumps(data).encode(), response(QUERY, freshness=True)).state
        == "absent"
    )


async def token(scope: str) -> str:
    assert scope == SCOPE
    return "test-only"


@pytest.mark.parametrize("status,expected", [(200, 4), (403, 2), (429, 6), (302, 2)])
def test_range_requests(status: int, expected: int) -> None:
    requests: list[web.Request] = []

    async def serve(request: web.Request) -> web.Response:
        requests.append(request)
        text = request.query["query"]
        if status != 200 and not text.startswith("timestamp") and len(requests) <= 2:
            return web.Response(
                status=status, headers={"Location": "/unexpected", "Retry-After": "0"}
            )
        query = Query("api_5xx" if "api_5xx" in text else "upstream_429", QUERY.end)
        return web.Response(body=response(query, freshness=text.startswith("timestamp")))

    async def run() -> None:
        app = web.Application()
        app.router.add_get("/api/v1/query_range", serve)
        async with TestClient(TestServer(app)) as client:
            adapter = Prometheus(client.session, str(client.make_url("/")).rstrip("/"), token)
            window = await adapter.collect(ALERT)
            assert window.api_5xx.state == ("present" if status in {200, 429} else "unavailable")

    asyncio.run(run())
    assert len(requests) == expected
    for request in requests:
        assert request.headers["Authorization"] == "Bearer test-only"
        assert request.query["step"] == "60"
        assert int(request.query["end"]) - int(request.query["start"]) == 240
        assert 'namespace="ai"' in request.query["query"]

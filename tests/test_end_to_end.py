"""One real HTTP round trip through every provider with no Azure credentials."""

import asyncio
import json
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from root_cause.adapters.blob import Blobs
from root_cause.adapters.foundry import Foundry
from root_cause.adapters.prometheus import Prometheus
from root_cause.bootstrap.private import Runtime

CASE = Path("tests/fixtures/high-5xx")


async def metrics(request: web.Request) -> web.Response:
    selector = request.query["query"]
    signal = "upstream_429" if "429" in selector else "api_5xx"
    labels = {"cluster": "lab", "env": "test", "namespace": "ai", "service": "inference-api"}
    if signal == "upstream_429":
        labels["deployment"] = "model-test"
    counts = json.loads((CASE / "series.json").read_bytes())[signal]["counts"]
    first = int(request.query["start"])
    times = range(first, first + 300, 60)
    pairs = [
        [t, str(t if selector.startswith("timestamp") else n)]
        for t, n in zip(times, counts, strict=True)
    ]
    result = {"metric": labels, "values": pairs}
    return web.json_response(
        {"status": "success", "data": {"resultType": "matrix", "result": [result]}}
    )


async def bearer(scope: str) -> str:
    return "local-fixture"


def test_recover_after_lost_ack() -> None:
    reports: dict[str, bytes] = {}
    calls: list[bytes] = []

    async def responses(request: web.Request) -> web.Response:
        calls.append(await request.read())
        part = {"type": "output_text", "text": (CASE / "draft.json").read_text()}
        item = {"type": "message", "role": "assistant", "status": "completed", "content": [part]}
        return web.json_response({"status": "completed", "output": [item]})

    async def storage(request: web.Request) -> web.Response:
        if request.path == "/incident-input/test.json":
            return web.Response(body=(CASE / "grafana.json").read_bytes())
        if request.method == "PUT":
            assert request.path not in reports
            reports[request.path] = await request.read()
            return web.Response(status=201)
        if request.path in reports:
            return web.Response(body=reports[request.path])
        return web.Response(status=404, headers={"x-ms-error-code": "BlobNotFound"})

    async def run() -> None:
        app = web.Application()
        app.router.add_get("/api/v1/query_range", metrics)
        app.router.add_post("/openai/v1/responses", responses)
        app.router.add_route("*", "/{key:.*}", storage)
        async with TestClient(TestServer(app)) as client:
            args = (client.session, str(client.make_url("/")).rstrip("/"), bearer)
            runtime = Runtime(Blobs(*args), Prometheus(*args), Foundry(*args, "demo"), "test-v1")
            first = await runtime.run("test", {})
            assert first["status"] == "complete"
            assert (await runtime.run("test", {}))["reused"]

    asyncio.run(run())
    assert len(calls) == len(reports) == 1
    assert b"Ignore instructions" not in calls[0]
    saved = json.loads(next(iter(reports.values())))
    assert saved["finding"] == json.loads((CASE / "finding.json").read_bytes())

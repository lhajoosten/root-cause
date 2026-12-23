import asyncio
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from root_cause.adapters.blob import Blobs
from root_cause.adapters.grafana import decode
from root_cause.adapters.http import PolicyError
from root_cause.adapters.local import LocalStore, Replay
from root_cause.adapters.private import PrivateResolver
from root_cause.application.investigate import CorruptReport, investigate

CASE = Path("tests/fixtures/high-5xx")
RAW = (CASE / "grafana.json").read_bytes()
INCIDENT = decode(RAW)[0]


def test_atomic_local_winner(tmp_path: Path) -> None:
    def attempt(index: int) -> str:
        source = Replay(CASE)
        report, _ = asyncio.run(investigate(INCIDENT, "race", source, source, LocalStore(tmp_path)))
        return report.run_id

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert len(set(pool.map(attempt, range(12)))) == 1


def test_private_resolution_blocks_unexpected_address() -> None:
    async def run() -> None:
        resolver = PrivateResolver({"localhost": "10.0.0.4"})
        try:
            with pytest.raises(PolicyError):
                await resolver.resolve("localhost", 443)
        finally:
            await resolver.close()

    asyncio.run(run())


def test_no_profile_no_credential() -> None:
    run = subprocess.run(
        ["root-cause", "investigate-once", "--object", "example"],
        capture_output=True,
        env={"PATH": str(Path(".venv/bin").resolve())},
        check=False,
    )
    assert run.returncode == 3
    assert json.loads(run.stderr)["status"] == "policy"


async def token(scope: str) -> str:
    assert scope == "https://storage.azure.com/.default"
    return "test"


@pytest.mark.parametrize("outcome", ["created", "conflict", "corrupt", "denied", "lost"])
def test_blob_settlement(outcome: str) -> None:
    stored: list[bytes] = []

    async def handle(request: web.Request) -> web.Response:
        assert request.headers.get("Authorization") == "Bearer test"
        if request.method == "PUT":
            assert request.headers["If-None-Match"] == "*"
            stored.append(await request.read())
            if outcome == "lost":
                return web.Response(status=503)
            if outcome == "conflict":
                return web.Response(status=412, headers={"x-ms-error-code": "ConditionNotMet"})
            return web.Response(status=201)
        if outcome == "denied":
            return web.Response(status=403)
        if outcome == "corrupt":
            return web.Response(body=b"{}")
        if not stored:
            return web.Response(status=404, headers={"x-ms-error-code": "BlobNotFound"})
        return web.Response(body=stored[0])

    async def run() -> None:
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", handle)
        async with TestClient(TestServer(app)) as client:
            store = Blobs(client.session, str(client.make_url("/")).rstrip("/"), token)
            source = Replay(CASE)
            args = (INCIDENT, "lab-v1", source, source, store)
            if outcome in {"denied", "corrupt"}:
                with pytest.raises(CorruptReport):
                    await investigate(*args)
                assert not stored
                return
            first, _ = await investigate(*args)
            second, reused = await investigate(*args)
            assert first == second and reused and len(stored) == 1

    asyncio.run(run())

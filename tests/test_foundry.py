import asyncio
import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from root_cause.adapters.foundry import SCOPE, Foundry
from root_cause.adapters.grafana import decode
from root_cause.application.investigate import evaluate
from root_cause.domain.model import Window

CASE = Path("tests/fixtures/high-5xx")
EPISODE = decode((CASE / "grafana.json").read_bytes())[0]
WINDOW = Window.model_validate_json((CASE / "series.json").read_bytes())
DRAFT = (CASE / "draft.json").read_text()


def output(text: str) -> dict[str, object]:
    return {
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text}],
    }


async def credential(scope: str) -> str:
    assert scope == SCOPE
    return "demo-value"


@pytest.mark.parametrize(
    ("status", "items", "reason"),
    [
        (200, [output(DRAFT)], None),
        (200, [output(DRAFT.replace("E2", "E9"))], "invalid_response"),
        (200, [output(DRAFT.replace("E2", "E1"))], "invalid_response"),
        (200, [output(DRAFT.replace("{", '{"command":"delete",'))], "invalid_response"),
        (200, [output(DRAFT), output(DRAFT)], "invalid_response"),
        (200, [{"type": "function_call"}, output(DRAFT)], "invalid_response"),
        (
            200,
            [
                {
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "refusal"}],
                }
            ],
            "refused",
        ),
        (200, [output("invalid")], "invalid_response"),
        (429, [], "rate_limit"),
        (403, [], "access"),
        (500, [], "transport"),
    ],
)
def test_assess(status: int, items: list[dict[str, object]], reason: str | None) -> None:
    requests: list[bytes] = []

    async def serve(request: web.Request) -> web.Response:
        requests.append(await request.read())
        assert request.headers.get("Authorization") == "Bearer demo-value"
        return web.json_response(
            {
                "status": "completed",
                "output": items,
                "usage": {"input_tokens": 42, "output_tokens": 10},
            },
            status=status,
        )

    async def run() -> None:
        app = web.Application()
        app.router.add_post("/openai/v1/responses", serve)
        async with TestClient(TestServer(app)) as client:
            adapter = Foundry(
                client.session, str(client.make_url("/")).rstrip("/"), credential, "test-deployment"
            )
            finding, issue = await evaluate(EPISODE, WINDOW, adapter)
            assert issue == reason
            assert finding.certainty == ("possible" if reason is None else "unknown")
            assert finding.run_status == ("complete" if reason is None else "partial")
            if reason is None:
                assert adapter.usage == (42, 10)
            assert len(finding.correlation.evidence) == 2

    asyncio.run(run())
    assert len(requests) == 1
    request = json.loads(requests[0])
    assert request["store"] is False
    assert request["text"]["format"]["strict"] is True
    assert request["model"] == "test-deployment"
    assert "tools" not in request
    assert all(
        value not in requests[0]
        for value in (b"Ignore instructions", b"demo-value", EPISODE.key.encode(), b"inference-api")
    )


def test_timeout_and_incomplete_keep_evidence() -> None:
    import aiohttp

    from root_cause.adapters.foundry import Response
    from root_cause.adapters.http import ServiceError

    async def exhausted(scope: str) -> str:
        raise TimeoutError

    async def run() -> None:
        async with aiohttp.ClientSession() as session:
            model = Foundry(session, "https://unused.invalid", exhausted, "example")
            finding, reason = await evaluate(EPISODE, WINDOW, model)
            assert reason == "timeout"
            assert finding.support == ()
            assert finding.analysis == "unavailable"

    asyncio.run(run())
    with pytest.raises(ServiceError) as error:
        Response(status="incomplete", output=[]).draft()
    assert error.value.reason == "incomplete"

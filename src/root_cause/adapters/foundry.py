"""A single stateless Azure OpenAI Responses request. No tools or raw alert data."""

import asyncio
import json
from dataclasses import dataclass, field
from time import monotonic

import aiohttp
from pydantic import BaseModel, ConfigDict, NonNegativeInt

from root_cause.application.investigate import Failure
from root_cause.domain.model import Correlation, Draft

from .http import ServiceError, Token, body, check
from .payload import parse_object

SCOPE = "https://ai.azure.com/.default"
POLICY = (
    "Assess a possible shared incident. E1 counts API 5xx responses and E2 counts "
    "upstream 429 responses including retries. Each array is five consecutive minutes, "
    "oldest first. Only consider upstream_throttling when both series rise from at "
    "most 1 in each of the first three minutes to at least 5 in both final minutes. "
    "For that hypothesis cite E1 and E2 and choose compare_request_traces. "
    "Correlation does not prove causation. If unsure, return inconclusive, "
    "an empty support array and verify_telemetry."
)


class Wire(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")


class Content(Wire):
    type: str
    text: str | None = None


class Item(Wire):
    type: str
    role: str | None = None
    status: str | None = None
    content: list[Content] | None = None


class Usage(Wire):
    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt


class Response(Wire):
    status: str
    output: list[Item]
    usage: Usage | None = None
    error: object | None = None

    def draft(self) -> Draft:
        if self.status != "completed" or self.error is not None:
            raise ServiceError("incomplete")
        messages = [item for item in self.output if item.type != "reasoning"]
        if len(messages) != 1:
            raise ServiceError("invalid_response")
        message = messages[0]
        if (message.type, message.role, message.status) != ("message", "assistant", "completed"):
            raise ServiceError("invalid_response")
        content = message.content
        if not content or len(content) != 1:
            raise ServiceError("invalid_response")
        part = content[0]
        if part.type == "refusal":
            raise ServiceError("refused")
        if part.type != "output_text" or not part.text:
            raise ServiceError("invalid_response")
        return Draft.model_validate_json(json.dumps(parse_object(part.text.encode())))


def payload(facts: Correlation, deployment: str) -> dict[str, object]:
    return {
        "model": deployment,
        "instructions": POLICY,
        "input": facts.model_dump_json(),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "assessment_v1",
                "strict": True,
                "schema": Draft.model_json_schema(),
            }
        },
        "max_output_tokens": 512,
        "store": False,
    }


@dataclass
class Foundry:
    session: aiohttp.ClientSession
    origin: str
    token: Token
    deployment: str
    usage: tuple[int, int] | None = field(default=None, init=False)

    duration_ms: int | None = field(default=None, init=False)

    async def request(self, facts: Correlation) -> Response:
        bearer = await self.token(SCOPE)
        async with self.session.post(
            self.origin + "/openai/v1/responses",
            json=payload(facts, self.deployment),
            headers={"Authorization": "Bearer " + bearer},
            allow_redirects=False,
        ) as response:
            check(response)
            return Response.model_validate(parse_object(await body(response)))

    async def assess(self, facts: Correlation) -> Draft | Failure:
        started = monotonic()
        self.usage = None
        try:
            async with asyncio.timeout(20):
                result = await self.request(facts)
                if result.usage:
                    self.usage = (result.usage.input_tokens, result.usage.output_tokens)
                return result.draft()
        except TimeoutError:
            return Failure(reason="timeout")
        except ServiceError as exc:
            return Failure(reason=exc.reason)
        except aiohttp.ClientError:
            return Failure(reason="transport")
        except ValueError:
            return Failure(reason="invalid_response")
        finally:
            self.duration_ms = round((monotonic() - started) * 1000)

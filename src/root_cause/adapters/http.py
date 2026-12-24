"""Common transport limits. Provider diagnostics never include response bodies."""

from collections.abc import Awaitable, Callable

import aiohttp

from root_cause.application.investigate import Reason

from .payload import LIMIT

type Token = Callable[[str], Awaitable[str]]


class PolicyError(Exception):
    """Stop when a trusted target or scope does not match configuration."""


class ServiceError(Exception):
    def __init__(self, reason: Reason, delay: float = 0) -> None:
        super().__init__(reason)
        self.reason = reason
        self.delay = delay


async def body(response: aiohttp.ClientResponse) -> bytes:
    data = bytearray()
    async for chunk in response.content.iter_chunked(16384):
        if len(data) + len(chunk) > LIMIT:
            raise ServiceError("incomplete")
        data.extend(chunk)
    return bytes(data)


def check(response: aiohttp.ClientResponse) -> None:
    if response.status == 200:
        return
    if response.status in {401, 403}:
        raise ServiceError("access")
    if response.status in {429, 500, 502, 503, 504}:
        header = response.headers.get("Retry-After", "0")
        delay = int(header) if header.isascii() and header.isdigit() and len(header) < 4 else 999
        raise ServiceError("rate_limit" if response.status == 429 else "transport", delay)
    raise ServiceError("invalid_response")

"""One private input container and a separate, create-only report container."""

import asyncio
import re
from dataclasses import dataclass
from email.utils import formatdate

import aiohttp

from root_cause.application.investigate import CorruptReport, Report, checked
from root_cause.domain.model import Incident

from .http import ServiceError, Token, body
from .payload import parse_object

SCOPE = "https://storage.azure.com/.default"


@dataclass(frozen=True)
class Blobs:
    session: aiohttp.ClientSession
    origin: str
    token: Token

    async def headers(self) -> dict[str, str]:
        return {
            "Authorization": "Bearer " + await self.token(SCOPE),
            "x-ms-date": formatdate(usegmt=True),
            "x-ms-version": "2023-11-03",
        }

    async def read(self, path: str) -> bytes | None:
        try:
            async with asyncio.timeout(5):
                async with self.session.get(
                    self.origin + path, headers=await self.headers(), allow_redirects=False
                ) as response:
                    return await read_object(response)
        except (aiohttp.ClientError, TimeoutError, ServiceError) as exc:
            raise CorruptReport from exc

    async def input(self, name: str) -> bytes:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name):
            raise ValueError("invalid input key")
        raw = await self.read(f"/incident-input/{name}.json")
        if raw is None:
            raise ValueError("missing input")
        return raw

    @staticmethod
    def path(episode: Incident, revision: str) -> str:
        return f"/incident-reports/{episode.scope}/{episode.key}/{revision}.json"

    async def get(self, incident: Incident, revision: str) -> Report | None:
        data = await self.read(self.path(incident, revision))
        if data is None:
            return None
        try:
            parse_object(data)
        except ValueError as exc:
            raise CorruptReport from exc
        return checked(data, incident, revision)

    async def create(self, report: Report) -> bool:
        """A lost PUT result is reconciled by reading and validating the exact object."""
        path = self.path(report.finding.incident, report.revision)
        try:
            async with asyncio.timeout(5):
                headers = await self.headers()
                headers.update(
                    {
                        "If-None-Match": "*",
                        "x-ms-blob-type": "BlockBlob",
                        "Content-Type": "application/json",
                    }
                )
                async with self.session.put(
                    self.origin + path,
                    data=report.model_dump_json().encode(),
                    headers=headers,
                    allow_redirects=False,
                ) as response:
                    return created(response)
        except aiohttp.ClientError, TimeoutError:
            return False
        except ServiceError as exc:
            raise CorruptReport from exc


async def read_object(response: aiohttp.ClientResponse) -> bytes | None:
    if response.status == 404 and response.headers.get("x-ms-error-code") == "BlobNotFound":
        return None
    if response.status != 200:
        raise CorruptReport
    return await body(response)


def created(response: aiohttp.ClientResponse) -> bool:
    if response.status == 201:
        return True
    code = response.headers.get("x-ms-error-code")
    if (response.status, code) in {
        (412, "ConditionNotMet"),
        (409, "BlobAlreadyExists"),
    } or response.status >= 500:
        return False
    raise CorruptReport

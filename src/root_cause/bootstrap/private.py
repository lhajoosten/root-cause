"""Composition root for one managed-identity investigation in the lab."""

import asyncio
import logging
import os
from dataclasses import dataclass
from hashlib import sha256

import aiohttp
from azure.core.exceptions import AzureError
from azure.identity.aio import ManagedIdentityCredential

from root_cause.adapters.blob import Blobs
from root_cause.adapters.foundry import Foundry
from root_cause.adapters.grafana import decode
from root_cause.adapters.http import ServiceError, Token
from root_cause.adapters.private import PrivateResolver, Profile
from root_cause.adapters.prometheus import Prometheus
from root_cause.application.investigate import investigate


def provider(identity: ManagedIdentityCredential) -> Token:
    async def token(scope: str) -> str:
        try:
            return (await identity.get_token(scope)).token
        except AzureError as exc:
            raise ServiceError("access") from exc

    return token


@dataclass(frozen=True)
class Runtime:
    store: Blobs
    data: Prometheus
    model: Foundry
    revision: str

    @classmethod
    def build(cls, profile: Profile, session: aiohttp.ClientSession, token: Token) -> Runtime:
        revision = "lab-v1-" + sha256(profile.model_dump_json().encode()).hexdigest()[:16]
        return cls(
            Blobs(session, "https://" + profile.storage_host, token),
            Prometheus(session, "https://" + profile.metrics_host, token),
            Foundry(session, "https://" + profile.model_host, token, profile.deployment),
            revision,
        )

    async def run(self, name: str, event: dict[str, object]) -> dict[str, object]:
        episodes = decode(await self.store.input(name))
        if not episodes:
            return {"status": "ignored"}
        if len(episodes) != 1:
            raise ValueError("one episode per job")
        incident = episodes[0]
        event.update(episode=incident.key, revision=self.revision)
        try:
            report, reused = await investigate(
                incident, self.revision, self.data, self.model, self.store
            )
        finally:
            event.update(
                retries=self.data.retries,
                source_errors=self.data.issues,
                source_ms=self.data.duration_ms,
                model_ms=self.model.duration_ms,
                tokens=self.model.usage,
                cost=None,
            )
        finding = report.finding
        event.update(
            report_id=report.run_id,
            analysis=finding.analysis,
            reused=reused,
            missing=finding.missing,
            issue=report.issue,
        )
        return {
            "status": finding.run_status,
            "path": self.store.path(incident, self.revision),
            "missing": finding.missing,
            "issue": report.issue,
            "source_issues": [problem.model_dump() for problem in report.source_issues],
            "reused": reused,
        }


async def private_run(name: str, event: dict[str, object]) -> dict[str, object]:
    profile = Profile.load(os.environ)
    resolver = PrivateResolver(profile.hosts())
    logging.getLogger("azure").setLevel(logging.CRITICAL)
    try:
        async with asyncio.timeout(60):
            for host in profile.hosts():
                await resolver.resolve(host, 443)
            connector = aiohttp.TCPConnector(resolver=resolver, use_dns_cache=False)
            async with aiohttp.ClientSession(
                connector=connector,
                trust_env=False,
                cookie_jar=aiohttp.DummyCookieJar(),
                auto_decompress=False,
                headers={"Accept-Encoding": "identity"},
            ) as session:
                async with ManagedIdentityCredential() as identity:
                    runtime = Runtime.build(profile, session, provider(identity))
                    return await runtime.run(name, event)
    finally:
        await resolver.close()

"""Resolve normal TLS hostnames only to their independently approved private endpoints."""

import socket
from collections.abc import Mapping
from ipaddress import IPv4Address, IPv4Network
from typing import Annotated

from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.resolver import ThreadedResolver
from pydantic import BaseModel, Field, ValidationError

from .http import PolicyError

NETWORKS = tuple(IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
type HostLabel = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,61}[a-z0-9]$")]


class Profile(BaseModel, frozen=True, extra="forbid"):
    workspace: HostLabel
    region: HostLabel
    openai: HostLabel
    deployment: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}$")
    storage: str = Field(pattern=r"^[a-z0-9]{3,24}$")
    prometheus_ip: IPv4Address
    openai_ip: IPv4Address
    storage_ip: IPv4Address

    @property
    def metrics_host(self) -> str:
        return f"{self.workspace}.{self.region}.prometheus.monitor.azure.com"

    @property
    def model_host(self) -> str:
        return f"{self.openai}.openai.azure.com"

    @property
    def storage_host(self) -> str:
        return f"{self.storage}.blob.core.windows.net"

    def hosts(self) -> dict[str, str]:
        return {
            self.metrics_host: str(self.prometheus_ip),
            self.model_host: str(self.openai_ip),
            self.storage_host: str(self.storage_ip),
        }

    @classmethod
    def load(cls, env: Mapping[str, str]) -> Profile:
        try:
            return cls.model_validate(
                {k[3:].lower(): v for k, v in env.items() if k.startswith("RC_")}
            )
        except ValidationError as exc:
            raise PolicyError from exc


class PrivateResolver(AbstractResolver):
    def __init__(self, expected: dict[str, str]) -> None:
        for ip in expected.values():
            if not any(IPv4Address(ip) in subnet for subnet in NETWORKS):
                raise PolicyError
        self.expected = expected
        self.dns = ThreadedResolver()

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        if host not in self.expected or port != 443:
            raise PolicyError
        try:
            addresses = await self.dns.resolve(host, port, socket.AF_INET)
        except OSError as exc:
            raise PolicyError from exc
        if {item["host"] for item in addresses} != {self.expected[host]}:
            raise PolicyError
        return addresses

    async def close(self) -> None:
        await self.dns.close()

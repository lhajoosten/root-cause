"""Refuse ambiguous input before projecting it onto provider-specific contracts."""

import json
from pathlib import Path

LIMIT = 256 * 1024


def read(path: Path) -> bytes:
    with path.open("rb") as stream:
        return bounded(stream.read(LIMIT + 1))


def bounded(data: bytes) -> bytes:
    if len(data) > LIMIT:
        raise ValueError("payload too large")
    return data


def unique(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def invalid_constant(value: str) -> None:
    raise ValueError("nonfinite number")


def parse_object(raw: bytes) -> dict[str, object]:
    try:
        data = json.loads(
            bounded(raw).decode(), object_pairs_hook=unique, parse_constant=invalid_constant
        )
    except RecursionError as exc:
        raise ValueError("payload too deep") from exc
    if not isinstance(data, dict):
        raise ValueError("expected object")
    return data

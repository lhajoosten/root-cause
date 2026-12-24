import argparse
import asyncio
import json
import sys
from pathlib import Path

from root_cause.adapters.grafana import decode
from root_cause.adapters.local import LocalStore, Replay, publish, render
from root_cause.adapters.payload import read
from root_cause.application.investigate import CorruptReport, investigate


async def replay(case: Path, out: Path) -> int:
    store = LocalStore(out)
    source = Replay(case)
    episodes = decode(read(case / "grafana.json"))
    if not episodes:
        print(json.dumps({"status": "ignored"}))
    for episode in episodes:
        report, reused = await investigate(episode, "replay-v1", source, source, store)
        target = store.path(episode, report.revision)
        publish(target.with_suffix(".md"), render(report.finding))
        print(
            json.dumps(
                {
                    "status": report.finding.run_status,
                    "path": str(target),
                    "reused": reused,
                    "missing": report.finding.missing,
                    "issue": report.issue,
                }
            )
        )
    return 0


def once(name: str) -> int:
    from time import monotonic
    from uuid import uuid4

    from root_cause.adapters.http import PolicyError

    from .private import private_run

    started = monotonic()
    event: dict[str, object] = {"run_id": uuid4().hex, "profile": "lab", "status": "failed"}
    try:
        result = asyncio.run(private_run(name, event))
        event["status"] = result["status"]
        print(json.dumps(result))
        return 0
    except PolicyError:
        event["status"] = "policy"
        return 3
    except ValueError, OverflowError:
        event["status"] = "invalid_input"
        return 2
    except CorruptReport, OSError:
        event["status"] = "not_persisted"
        return 4
    finally:
        event["duration_ms"] = round((monotonic() - started) * 1000)
        print(json.dumps(event), file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True, dest="command")
    command = commands.add_parser("replay")
    command.add_argument("--case", type=Path, required=True)
    command.add_argument("--out", type=Path, required=True)
    live = commands.add_parser("investigate-once")
    live.add_argument("--object", required=True)
    args = parser.parse_args()
    if args.command == "investigate-once":
        return once(args.object)
    try:
        return asyncio.run(replay(args.case, args.out))
    except ValueError, FileNotFoundError:
        print("Invalid replay input", file=sys.stderr)
        return 2
    except CorruptReport, OSError:
        print("Report storage failed", file=sys.stderr)
        return 4

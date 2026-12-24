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


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("replay")
    command.add_argument("--case", type=Path, required=True)
    command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        return asyncio.run(replay(args.case, args.out))
    except ValueError, FileNotFoundError:
        print("Invalid replay input", file=sys.stderr)
        return 2
    except CorruptReport, OSError:
        print("Report storage failed", file=sys.stderr)
        return 4

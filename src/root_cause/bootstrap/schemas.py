"""Generate versioned schema snapshots from the canonical Python contracts."""

import argparse
import json
from pathlib import Path

from root_cause.application.investigate import Report
from root_cause.domain.model import Draft, Finding


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for model in (Draft, Finding, Report):
        destination = Path("contracts") / f"{model.__name__.lower()}.schema.json"
        content = json.dumps(model.model_json_schema(), indent=2) + "\n"
        if not args.check:
            destination.write_text(content)
        elif destination.read_text() != content:
            raise SystemExit(f"Schema drift in {destination}")


if __name__ == "__main__":
    main()

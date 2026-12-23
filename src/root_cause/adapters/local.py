import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from root_cause.application.investigate import CorruptReport, Failure, Report, SourceIssue, checked
from root_cause.domain.model import Correlation, Draft, Finding, Incident, Window

from .payload import parse_object, read


@dataclass(frozen=True)
class Replay:
    case: Path
    failures: tuple[SourceIssue, ...] = ()

    async def collect(self, incident: Incident) -> Window:
        raw = read(self.case / "series.json")
        parse_object(raw)
        return Window.model_validate_json(raw)

    async def assess(self, facts: Correlation) -> Draft | Failure:
        try:
            raw = read(self.case / "draft.json")
            parse_object(raw)
            return Draft.model_validate_json(raw)
        except ValueError, FileNotFoundError:
            return Failure(reason="invalid_response")


def publish(path: Path, content: str) -> bool:
    """Link a complete file atomically, never overwrite a concurrent winner."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as stream:
        stream.write(content.encode())
        stream.flush()
        os.fsync(stream.fileno())
        stream.close()
        try:
            os.link(stream.name, path)
        except FileExistsError:
            return False
    return True


@dataclass(frozen=True)
class LocalStore:
    root: Path

    def path(self, episode: Incident, revision: str) -> Path:
        return self.root / episode.scope / episode.key / f"{revision}.json"

    async def get(self, incident: Incident, revision: str) -> Report | None:
        try:
            raw = read(self.path(incident, revision))
            parse_object(raw)
        except FileNotFoundError:
            return None
        except ValueError as exc:
            raise CorruptReport from exc
        return checked(raw, incident, revision)

    async def create(self, report: Report) -> bool:
        return publish(
            self.path(report.finding.incident, report.revision), report.model_dump_json(indent=2)
        )


def render(finding: Finding) -> str:
    lines = [
        "# Incident preview",
        "",
        f"Window ending {finding.window_end.isoformat()}",
        "",
        "## Observed counts per minute",
        "",
    ]
    for item in finding.correlation.evidence:
        values = str(list(item.series.counts)) if item.series.counts else item.series.state
        lines.append(f"- [{item.id}] {item.signal} · {values}")
    possible = finding.certainty == "possible"
    lines += [
        "",
        f"Evidence relation · {finding.correlation.relation}",
        "",
        "Upstream throttling may have contributed [E1, E2]. Timing alone cannot establish cause."
        if possible
        else "No supported diagnosis. Missing counts are never treated as zero.",
        "",
        "Compare traces for the same requests and check retry order."
        if possible
        else "Verify telemetry and request traces before drawing conclusions.",
    ]
    return "\n".join(lines) + "\n"

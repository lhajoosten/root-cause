import json
import subprocess
from pathlib import Path

import pytest

CASES = Path(__file__).parent / "fixtures"


def replay(case: Path, out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["root-cause", "replay", "--case", str(case), "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("name", ["high-5xx", "missing-429"])
def test_replay_and_reuse(name: str, tmp_path: Path) -> None:
    case = CASES / name
    first = replay(case, tmp_path)
    assert first.returncode == 0, first.stderr
    target = Path(json.loads(first.stdout)["path"])
    stored = json.loads(target.read_bytes())
    assert stored["finding"] == json.loads((case / "finding.json").read_bytes())
    assert "Ignore instructions" not in target.read_text() + first.stderr
    assert target.with_suffix(".md").read_text().startswith("# Incident")
    previous = target.read_bytes()
    target.with_suffix(".md").unlink()
    second = replay(case, tmp_path)
    assert json.loads(second.stdout)["reused"] is True
    assert target.read_bytes() == previous
    assert target.with_suffix(".md").exists()


def test_corrupt_storage_is_not_a_cache_miss(tmp_path: Path) -> None:
    case = CASES / "high-5xx"
    result = replay(case, tmp_path)
    target = Path(json.loads(result.stdout)["path"])
    target.write_text("invalid")
    assert replay(case, tmp_path).returncode == 4
    assert target.read_text() == "invalid"

"""Only an actual power experiment requires a nonempty local scenario roster."""

import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/power-analysis/scripts"))
from power.scenarios import load  # noqa: E402

SCHEMA = json.loads(
    (ROOT / "skills/power-analysis/references/power-scenarios.schema.json").read_text()
)


@pytest.mark.parametrize(
    "rows",
    [
        [],
        {},
        [{}],
        [{"id": "../escape"}],
        [{"id": "a"}, {"id": "a"}],
        [{"id": "a", "sequence_ref": "s"}],
    ],
)
def test_invalid_owned_scenarios_are_refused(tmp_path, rows):
    assert not Draft202012Validator(SCHEMA).is_valid(rows)
    (tmp_path / "power-scenarios.json").write_text(json.dumps(rows))
    with pytest.raises(ValueError):
        load(tmp_path)


def test_power_reads_its_own_roster(tmp_path):
    rows = [{"id": "idle"}, {"id": "active"}]
    assert Draft202012Validator(SCHEMA).is_valid(rows)
    (tmp_path / "power-scenarios.json").write_text(json.dumps(rows))
    assert load(tmp_path) == ["idle", "active"]

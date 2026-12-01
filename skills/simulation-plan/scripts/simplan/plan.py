"""Read the functional scaffold and sequence roster for cross-file checks."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCAFFOLD_NAME = "tb-scaffold.json"
SEQUENCES_NAME = "sequences.json"

# (filename, schema, the merged-dict key it lands under; None = merged at the top level)
FILES = (
    (SCAFFOLD_NAME, "tb-scaffold.schema.json", None),
    (SEQUENCES_NAME, "sequences.schema.json", "sequences"),
)


REFERENCES = Path(__file__).resolve().parent.parent.parent / "references"


class PlanError(Exception):
    """Malformed or absent plan state — the gate must fail loudly."""


def read_validated(path: Path, schema_name: str):
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise PlanError(f"{path.name} missing: {path}") from e
    except json.JSONDecodeError as e:
        raise PlanError(f"{path} is not valid JSON: {e}") from e
    except OSError as e:
        raise PlanError(f"cannot read {path}: {e}") from e
    schema = json.loads((REFERENCES / schema_name).read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema).iter_errors(doc),
        key=lambda x: list(x.absolute_path),
    )
    if errors:
        err = errors[0]
        where = "$" + "".join(
            f"[{q!r}]" if isinstance(q, int) else f".{q}" for q in err.absolute_path
        )
        raise PlanError(
            f"{path.name} schema violation at {where}: {err.message} "
            f"(validator={err.validator})"
        )
    return doc


def load_plan(workdir) -> dict:
    """Read and validate the scaffold and sequences, then merge them for checks.

    `tb-scaffold.json` permits additional top-level properties, so a `sequences` key
    would validate and then be silently replaced by the merge. That is the one way this split
    can regress into two homes, so it is rejected by name.
    """
    merged: dict = {}
    for name, schema_name, key in FILES:
        doc = read_validated(Path(workdir) / name, schema_name)
        if key is None:
            if "sequences" in doc:
                raise PlanError(
                    f"{name} carries sequences — those live in {SEQUENCES_NAME}. "
                    f"Remove them from {name}."
                )
            merged.update(doc)
        else:
            merged[key] = doc
    return merged

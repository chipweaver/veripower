"""Module storage: event I/O, artifact validation, input protection and publication."""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import jsonschema
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

sys.path.insert(0, str(Path(__file__).parent))
import facts  # noqa: E402
import rules  # noqa: E402

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
EVENT_SCHEMA_DIR = PLUGIN_ROOT / "framework" / "references" / "schemas" / "events"


def _read_log(p):
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    out = []
    for i, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as e:
            sys.exit(f"read_events: corrupt line {i} of {p}: {e.msg}")
    return out, b"\n" if text and not text.endswith("\n") else b""


def read_events(workspace: str) -> list[dict]:
    return _read_log(Path(workspace) / "events.jsonl")[0]


ENVELOPE_URI = "https://veripower.local/schemas/envelope.schema.json"
ENVELOPE_SCHEMA_PATH = (
    PLUGIN_ROOT / "framework" / "references" / "schemas" / "envelope.schema.json"
)


def envelope_registry() -> Registry:
    """Register the shared envelope for event and task schema references."""
    envelope = Resource.from_contents(
        json.loads(ENVELOPE_SCHEMA_PATH.read_text()),
        default_specification=DRAFT202012,
    )
    return Registry().with_resource(ENVELOPE_URI, envelope)


def freeze_inputs(workspace: str) -> None:
    """Keep intent owner-read-only, including between runs and during queries.

    Preserve other permission bits and leave symlink targets unchanged."""
    for key in rules.PIPELINE_INPUTS:
        root = Path(workspace) / key
        if not root.exists():
            continue
        for q in (root, *root.rglob("*")):
            if (
                q.is_symlink()
            ):  # chmod follows a link; its target may be outside the tree
                continue
            mode = q.stat().st_mode
            if mode & 0o200:
                q.chmod(mode & ~0o200)


def append_event(workspace: str, event: dict, ts: str) -> None:
    etype = event.get("type")
    schema_path = EVENT_SCHEMA_DIR / f"{etype}.schema.json"
    if not schema_path.is_file():
        sys.exit(f"append_event: no schema for event type {etype!r}")
    schema = json.loads(schema_path.read_text())
    record = {"ts": ts, **event}  # ts first
    try:
        jsonschema.Draft202012Validator(schema, registry=envelope_registry()).validate(
            record
        )
    except jsonschema.ValidationError as e:
        sys.exit(f"append_event: {etype} schema violation: {e.message}")
    p = Path(workspace) / "events.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    _, separator = _read_log(p)
    record_bytes = json.dumps(record, ensure_ascii=False).encode() + b"\n"
    payload = separator + record_bytes
    file_descriptor = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o666)
    try:
        if os.write(file_descriptor, payload) != len(payload):
            raise OSError(f"append_event: incomplete write to {p}")
    finally:
        os.close(file_descriptor)


def validate_result(rule_name: str, result: dict) -> str | None:
    """Return the first task-schema error, or None for a valid result.

    Schema files are maintained with the plugin; loading errors propagate."""
    skill_name = rules.RULES[rule_name].skill
    schema_path = PLUGIN_ROOT / "skills" / skill_name / "references/result.schema.json"
    task_schema = json.loads(schema_path.read_text())
    validator = jsonschema.Draft202012Validator(
        task_schema, registry=envelope_registry()
    )
    errors = sorted(validator.iter_errors(result), key=lambda e: list(e.absolute_path))
    if not errors:
        return None
    err = errors[0]
    path = "$" + "".join(
        f"[{p!r}]" if isinstance(p, int) else f".{p}" for p in err.absolute_path
    )
    return f"schema violation at {path}: {err.message}"


def resolve_sim_run(root: Path, sim_run) -> str:
    """Absolute location of a specific past simulation run: <sim-task>/runs/<N>."""
    try:
        n = int(str(sim_run))
    except ValueError:
        raise ValueError(f"sim_run not an integer: {sim_run!r}")
    if n < 1:
        raise ValueError(f"sim_run must be a positive integer: {n}")
    sim_root = (root / Path(*rules.RULES["simulation"].workdir_root)).resolve()
    runs = sim_root / "runs"
    run_dir = (runs / str(n)).resolve()
    if run_dir.parent != runs:
        raise ValueError(f"sim_run escapes simulation runs/: {run_dir}")
    return str(run_dir)


def write_dispatch(
    root: Path,
    rule: str,
    workdir,
    params=None,
    scope=None,
    caused_by=None,
    reasons=None,
) -> None:
    """Write current input locations and the context for any requested repairs."""
    r = rules.RULES[rule]
    table: dict[str, str] = {}
    for key, globs in r.inputs.items():
        g0 = globs[0]
        if g0 in rules.PIPELINE_INPUTS:
            table[key] = str((root / g0).resolve())
            continue
        # Every glob under one input key shares a single producer, so globs[0]'s
        # producer represents the whole key.
        prod = rules.producer_of(g0)
        if prod is None:
            raise ValueError(f"{rule}: input key {key!r} glob {g0!r} has no producer")
        location = root.joinpath(*rules.RULES[prod].workdir_root)
        table[key] = str(location.resolve())
    if params and "sim_run" in r.params and "sim_run" in params:
        table["sim_run"] = resolve_sim_run(root, params["sim_run"])
    doc: dict = {"inputs": table}
    if scope:
        doc["scope"] = list(scope)
    if caused_by:
        doc["caused_by"] = list(caused_by)
    if reasons:
        doc["reasons"] = list(reasons)
    (Path(workdir) / "dispatch.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def carry_self(root: Path, rule: str, workdir) -> None:
    """Make an editable copy of current products, not of the previous run."""
    r = rules.RULES[rule]
    task_dir = (root / Path(*r.workdir_root)).resolve()
    if not r.carry or not task_dir.is_dir():
        return
    dest = Path(workdir).resolve()
    products = (p for p in task_dir.iterdir() if p.name not in rules.RUN_INTERNALS)
    with tempfile.TemporaryDirectory(prefix=".carry-", dir=dest.parent) as temporary:
        pending = Path(temporary)
        copy_products(products, pending, exclude=r.no_carry, history=dest.parent)
        pending.chmod(dest.stat().st_mode)
        os.replace(pending, dest)


def copy_products(
    entries,
    dest,
    *,
    exclude=(),
    history=None,
    ancestors=frozenset(),
):
    """Assemble one writable tree. Relative links refer to the assembled names."""
    copies = {}
    for entry in entries:
        if any(fnmatch.fnmatch(entry.name, g) for g in exclude):
            continue
        copies[entry] = dest / entry.name
        if not entry.is_symlink() and entry.is_dir():
            for src in entry.rglob("*"):
                rel = src.relative_to(entry.parent)
                if not any(
                    "/" in g and fnmatch.fnmatch(rel.as_posix(), g) for g in exclude
                ):
                    copies[src] = dest / rel
    local = {}
    sources = {dst: src for src, dst in copies.items()}
    for src, dst in copies.items():
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():
            edge = os.readlink(src)
            if not os.path.isabs(edge):
                # Keep intermediate aliases such as current/table switchable.
                name = Path(os.path.abspath(dst.parent / edge))
                if name in sources or any(
                    p in sources and sources[p].is_symlink() for p in name.parents
                ):
                    dst.symlink_to(edge)
                    continue
            target = src.parent / edge
            if target not in copies:
                target = src.resolve(strict=True)
            if target in copies:
                dst.symlink_to(os.path.relpath(copies[target], dst.parent))
                continue
            if target.is_dir():
                if history and target.parent == history:
                    raise ValueError(f"Cannot import a complete prior run: {src}")
                if target in ancestors or dst.is_relative_to(target):
                    raise ValueError(
                        f"cannot copy recursive directory reference: {src}"
                    )
                dst.mkdir()
                copy_products(
                    target.iterdir(),
                    dst,
                    ancestors=ancestors | {target},
                    history=history,
                )
                continue
        if src.is_dir():
            dst.mkdir(exist_ok=True)
            continue
        st = src.stat()
        first = local.setdefault((st.st_dev, st.st_ino), dst)
        if first != dst:
            os.link(first, dst)
        else:
            shutil.copy2(src, dst)
            dst.chmod(st.st_mode | 0o200)


def artifact_roots(artifacts: list[dict]) -> list[Path]:
    """Select each declared file once, including files covered by a directory."""
    roots: list[Path] = []
    for rel in sorted(
        {Path(a["path"]) for a in artifacts}, key=lambda p: (len(p.parts), str(p))
    ):
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"artifact path escapes run dir: {rel}")
        if rel == Path("result.json"):
            raise ValueError("result.json is not an artifact")
        if not rel.parts or rel.parts[0] == "runs":
            raise ValueError(f"artifact path conflicts with run storage: {rel}")
        if not any(parent in rel.parents for parent in roots):
            roots.append(rel)
    return roots


def _stage_products(run, ready, artifacts):
    """Keep the link graph, not just its endpoints. Validate the complete delivery."""
    pending = artifact_roots(artifacts)
    for rel in pending:
        parent = run / rel.parent
        if parent.resolve(strict=True) != parent:
            raise ValueError(f"artifact has a linked parent: {rel}")
        (ready / rel).parent.mkdir(parents=True, exist_ok=True)
    links = []
    while pending:
        rel = pending.pop()
        src, dst = run / rel, ready / rel
        if src.is_symlink():
            edge = os.readlink(src)
            if os.path.isabs(edge):
                edge = os.path.relpath(edge, src.parent)
            dst.symlink_to(edge)
            links.append((rel, edge))
        elif src.is_dir():
            dst.mkdir()
            pending.extend(rel / child.name for child in src.iterdir())
        else:
            os.link(src, dst)

    # A missing intermediate or a reference to the outgoing public view must
    # fail before touching the old delivery, regardless of declaration order.
    for rel, edge in links:
        try:
            source = (run / rel).resolve(strict=True).relative_to(run)
            staged = (ready / rel).resolve(strict=True).relative_to(ready)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(
                f"include the link target in this delivery: {rel} -> {edge}"
            ) from exc
        if source != staged or staged in rel.parents:
            raise ValueError(f"invalid link in delivery: {rel}")


def promote(task_dir: Path, run_dir: Path, artifacts: list[dict]) -> None:
    """Publish a prepared view; restore the previous view if a move fails.

    Run directories retain the source artifacts. Interrupted process termination
    can leave a staging directory; an explicit reap rebuilds the requested view.
    """
    task_dir = task_dir.resolve()
    run_dir = run_dir.resolve()
    rj_src = run_dir / "result.json"
    if rj_src.is_symlink():
        raise ValueError("result.json must be a regular file")
    temporary = Path(tempfile.mkdtemp(prefix=".promote-", dir=task_dir))
    ready, previous = temporary / "ready", temporary / "previous"
    moved, published = [], []
    try:
        ready.mkdir()
        previous.mkdir()
        os.link(rj_src, ready / "result.json")
        _stage_products(run_dir, ready, artifacts)

        for entry in list(task_dir.iterdir()):
            if entry.name == "runs" or entry == temporary:
                continue
            os.rename(entry, previous / entry.name)
            moved.append(entry.name)
        for entry in list(ready.iterdir()):
            os.rename(entry, task_dir / entry.name)
            published.append(entry.name)
    except BaseException:
        for name in reversed(published):
            os.rename(task_dir / name, ready / name)
        for name in reversed(moved):
            os.rename(previous / name, task_dir / name)
        shutil.rmtree(temporary)
        raise
    shutil.rmtree(temporary)


def _build_paths(wd, rule):
    """Only conventional tool outputs. Do not traverse linked work trees."""
    if rule == "lint-cdc":
        db = wd / "spyglass_work"
        if not db.is_symlink() and db.is_dir():
            for path in db.rglob("*.sdb"):
                if not path.is_symlink() and path.is_file():
                    yield path
    elif rule == "simulation":
        executable, *directories = rules.SIM_BUILD
        if not (wd / executable).is_symlink() and (wd / executable).is_file():
            yield wd / executable
        for name in directories:
            if not (wd / name).is_symlink() and (wd / name).is_dir():
                yield wd / name
    elif rule == "power-analysis":
        if not (wd / "work").is_symlink() and (wd / "work").is_dir():
            yield wd / "work"


def _retired_paths(root, events, rule):
    current = facts.latest_outcome(events, rule)
    if not current or current["verdict"] != "pass" or not current["outputs"]:
        return set()
    task = Path(*rules.RULES[rule].workdir_root)
    published = {}
    for old in facts.deliveries(events, rule):
        if old["verdict"] in ("pass", "fail") and old["run"] < current["run"]:
            # Repeated collections of a run can have different manifests.
            published.setdefault(old["run"], set()).update(
                Path(p).relative_to(task).parts[0] for p in old["outputs"]
            )
    targets = set()
    for run, keep in published.items():
        wd = root / task / "runs" / str(run)
        if not isinstance(run, int) or run < 1 or wd.resolve() != wd:
            continue
        for path in _build_paths(wd, rule):
            if path.relative_to(wd).parts[0] not in keep:
                targets.add(path)
    if targets and not facts.proof_valid(str(root), events, rule):
        return set()
    return targets


def _unreferenced(root, targets):
    """Retained links can originate in any run, including private diagnoses."""
    removable = targets.copy()
    pending = {root}
    while pending and removable:
        folder = pending.pop()
        with os.scandir(folder) as entries:
            for item in entries:
                if item.is_dir(follow_symlinks=False):
                    path = Path(item.path)
                    if path not in targets:
                        pending.add(path)
                elif item.is_symlink():
                    # Protect intermediate names as well as the final destination.
                    dest = folder / os.readlink(item.path)
                    for ref in {Path(os.path.abspath(dest)), dest.resolve()}:
                        keep = removable.intersection((ref, *ref.parents))
                        if ref.is_dir():
                            keep.update(p for p in removable if p.is_relative_to(ref))
                        removable.difference_update(keep)
                        # A retained build can itself refer to another candidate.
                        pending.update(p for p in keep if p.is_dir())
    return removable


def retire_builds(root, events, completed):
    """Remove superseded tool scratch only after collection has committed."""
    try:
        root = root.resolve()
        targets = set()
        for rule in completed & {"lint-cdc", "simulation", "power-analysis"}:
            targets.update(_retired_paths(root, events, rule))
        removable = _unreferenced(root, targets)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Historical build cleanup skipped: {exc}", file=sys.stderr)
        return
    for path in removable:
        try:
            if path.resolve(strict=True) != path:
                continue
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except (OSError, RuntimeError) as exc:
            print(f"Cannot remove historical build {path}: {exc}", file=sys.stderr)

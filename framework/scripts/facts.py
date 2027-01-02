"""Read-only queries over event history and current artifact content."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import rules  # noqa: E402
import workflow  # noqa: E402

UNKNOWN = "unknown"


def fingerprint(path: Path, parents=frozenset()) -> str:
    """Version the content a reader reaches, including linked support files."""
    try:
        if path.is_symlink():
            version = fingerprint(path.resolve(strict=True), parents)
            if version == UNKNOWN:
                return UNKNOWN
            # Identical drivers in different directories can read different tables.
            return (
                "link:"
                + hashlib.sha256(
                    os.fsencode(os.readlink(path)) + b"\0" + version.encode()
                ).hexdigest()
            )
        if path.is_dir():
            if path in parents:
                return UNKNOWN
            digest = hashlib.sha256()
            branch = parents | {path}
            for child in sorted(path.iterdir()):
                version = fingerprint(child, branch)
                if version == UNKNOWN:
                    return UNKNOWN
                digest.update(
                    os.fsencode(child.name) + b"\0" + version.encode() + b"\0"
                )
            return "merkle:" + digest.hexdigest()
        if path.is_file():
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(65536), b""):
                    digest.update(chunk)
            return "sha256:" + digest.hexdigest()
    except (
        OSError,
        RuntimeError,
    ):  # resolve() reports a symlink loop as RuntimeError before 3.13
        return UNKNOWN
    return UNKNOWN


def versions_match(recorded: str, current: str) -> bool:
    """True iff both are known and equal. UNKNOWN never matches (conservatively stale)."""
    return recorded == current and recorded != UNKNOWN


def run_activity(events):
    """Open dispatches and tasks collected since the previous idle point."""
    pending = {}
    collected = set()
    for event in events:
        if (
            event["type"] not in ("dispatch", "outcome")
            or event["rule"] not in rules.RULES
        ):
            continue
        if not pending:
            collected.clear()
        key = event["rule"], event["run"]
        if event["type"] == "dispatch":
            pending[key] = event
        else:
            pending.pop(key, None)
            collected.add(event["rule"])
    return list(pending.values()), collected


def in_flight(events: list[dict]) -> list[dict]:
    return run_activity(events)[0]


def latest_outcome(events: list[dict], rule: str) -> dict | None:
    for event in reversed(events):
        if event["type"] == "outcome" and event["rule"] == rule:
            return event
    return None


def dispatch_for(events, rule, run):
    """Look up the dispatch for this exact run, including on repeated collection."""
    for event in reversed(events):
        if (
            event["type"] == "dispatch"
            and event["rule"] == rule
            and event["run"] == run
        ):
            return event
    return None


def declared_fix_owner(workspace: str, rule: str) -> str | None:
    """Read fix_owner from the failed rule's canonical result.

    Return a registered rule name, or None when no owner can be read."""
    result_path = (
        Path(workspace) / Path(*rules.RULES[rule].workdir_root) / "result.json"
    )
    try:
        task_specific = json.loads(result_path.read_text()).get("task_specific", {})
    except (OSError, ValueError):
        return None
    owner = task_specific.get("fix_owner")
    return owner if owner in rules.RULES else None


# Freshness: proof validity, input availability, projection


def proof_outcome(events: list[dict], proof_name: str) -> tuple[int, dict] | None:
    """Read this task's latest outcome; an incomplete result has no current proof."""
    for index in range(len(events) - 1, -1, -1):
        event = events[index]
        if event["type"] == "outcome" and event["rule"] == proof_name:
            return (
                (index, event)
                if any(proof["name"] == proof_name for proof in event["proofs"])
                else None
            )
    return None


def deliveries(events, rule):
    return (
        e
        for e in reversed(events)
        if e["type"] == "outcome" and e["rule"] == rule and e["outputs"]
    )


def changed_inputs(root, proof, *, include_intent=True):
    for path, recorded in proof["inputs"].items():
        if not include_intent and path in rules.PIPELINE_INPUTS:
            continue
        if not versions_match(recorded, fingerprint(root / path)):
            yield path


def proof_valid(workspace: str, events: list[dict], proof_name: str) -> bool:
    """A passing conclusion remains valid while its recorded inputs and outputs match."""
    hit = proof_outcome(events, proof_name)
    if hit is None:
        return False
    unused, outcome = hit
    proof = next(proof for proof in outcome["proofs"] if proof["name"] == proof_name)
    if proof["verdict"] != "pass":
        return False
    root = Path(workspace)
    return not any(changed_inputs(root, proof)) and all(
        versions_match(recorded, fingerprint(root / path))
        for path, recorded in outcome["outputs"].items()
    )


def stale_inputs(
    workspace: str, events: list[dict], rule: str, outcome=None
) -> list[str]:
    """Return recorded producer inputs whose content has changed since the latest outcome.

    The external intent tree is excluded from edit scope, while still participating
    in proof validity. A first delivery has no recorded scope."""
    if outcome is None:
        hit = proof_outcome(events, rule)
        if hit is None:
            return []
        unused, outcome = hit
    proof = next(proof for proof in outcome["proofs"] if proof["name"] == rule)
    return list(changed_inputs(Path(workspace), proof, include_intent=False))


def rule_available(
    workspace: str, events: list[dict], rule_name: str, *, valid=None
) -> bool:
    """Check every selector. Only a scheduling decision already knows its valid proofs."""
    rule = rules.RULES[rule_name]
    if rule.proof is None:
        # Diagnostics must be dispatchable even when upstream proofs are invalid.
        return True
    root = Path(workspace)
    if rule.requires and any(run["rule"] in rule.requires for run in in_flight(events)):
        return False
    inputs = {}
    for globs in rule.inputs.values():
        for selector in globs:
            if selector in rules.PIPELINE_INPUTS:
                if not (root / rules.INTENT_DOC).exists():
                    return False
                continue
            producer = rules.producer_of(selector)
            if producer is None:
                return False
            inputs.setdefault(producer, set()).add(selector)

    proofs = set(rule.requires)
    for producer, selectors in inputs.items():
        outcome = latest_outcome(events, producer)
        if outcome is None:
            return False
        outputs = outcome.get("outputs", {})
        proof = rules.RULES[producer].proof
        if proof:
            # proof_valid checks all recorded outputs, including selector matches.
            proofs.add(proof)
        for selector in selectors:
            matches = fnmatch.filter(outputs, selector)
            if not matches and not any(root.glob(selector)):
                return False
            if not proof and any(
                not versions_match(outputs[p], fingerprint(root / p)) for p in matches
            ):
                return False
    if valid is not None:
        return proofs <= valid
    return all(proof_valid(workspace, events, name) for name in proofs)


def required_tasks(workspace: str, events: list[dict]) -> set[str]:
    """Selected conclusions plus actual work, unresolved failures and change impact."""
    selected = workflow.selection(events)
    if selected is None:
        return set()
    dispatched = {
        (event["rule"], event["run"]): index
        for index, event in enumerate(events)
        if event["type"] == "dispatch"
    }
    published = {
        event["rule"]: index
        for index, event in enumerate(events)
        if event["type"] == "outcome" and event["outputs"]
    }
    required = workflow.recorded_scope(events)
    for name in rules.proof_tasks():
        # Only work outside the recorded scope can expand it.
        if name in required or name not in published:
            continue
        index = published[name]
        outcome = events[index]
        # A blocked attempt does not replace the last published engineering assessment.
        if outcome["verdict"] == "fail":
            required.add(name)
        if any(
            published.get(rules.producer_of(path), -1)
            > dispatched[(name, outcome["run"])]
            for path in stale_inputs(workspace, events, name, outcome)
        ):
            required.add(name)
    return workflow.closure(required)


def projection(workspace: str, events: list[dict]) -> dict[str, str]:
    """Project the state of tasks with a declared proof."""
    flying = {execution["rule"] for execution in in_flight(events)}
    cells: dict[str, str] = {}
    for rule_name in rules.proof_tasks():
        if rule_name in flying:
            cells[rule_name] = "in-flight"
            continue
        outcome = latest_outcome(events, rule_name)
        if outcome is None:
            cells[rule_name] = "missing"
            continue
        if outcome["verdict"] == "blocked":
            cells[rule_name] = "blocked"
            continue
        if outcome["verdict"] == "fail":
            cells[rule_name] = "failed"
            continue
        cells[rule_name] = (
            "valid" if proof_valid(workspace, events, rule_name) else "stale"
        )
    return cells


def signed_off(workspace: str, events: list[dict]) -> bool:
    """The current evidence must still be the evidence accepted at the last signoff."""
    anchor = next(
        (i for i in range(len(events) - 1, -1, -1) if events[i]["type"] == "signoff"),
        None,
    )
    if anchor is None or signoff_gate(workspace, events) is not None:
        return False
    accepted = events[:anchor]
    required = required_tasks(workspace, events)
    if not required <= workflow.recorded_scope(accepted):
        return False
    for name in required:
        before = proof_outcome(accepted, name)
        current = proof_outcome(events, name)
        if before is None or current is None:
            return False
        evidence = [
            {key: value for key, value in hit[1].items() if key != "ts"}
            for hit in (before, current)
        ]
        if evidence[0] != evidence[1]:
            return False
    return True


def unrecorded_artifacts(workspace: str, rule_name: str, outcome: dict) -> list[str]:
    """Find canonical files not covered by the latest outcome, excluding run history."""
    root = Path(workspace)
    task = root / Path(*rules.RULES[rule_name].workdir_root)
    if not task.is_dir():
        return []
    # A recorded directory already covers its entire tree. Skip it and the
    # task's history before descending, not after enumerating their files.
    skip = {root / path for path in outcome.get("outputs", {})}
    skip.add(task / "runs")
    pending = [task]
    added = []
    while pending:
        for path in pending.pop().iterdir():
            if path in skip:
                continue
            if path.is_file():
                added.append(str(path.relative_to(root)))
            elif not path.is_symlink() and path.is_dir():
                pending.append(path)
    return sorted(added)


def unrecorded_issue(workspace, events, proof):
    """Check for files outside an otherwise valid delivery."""
    _, outcome = proof_outcome(events, proof)
    added = unrecorded_artifacts(workspace, proof, outcome)
    if added:
        return f"signoff blocked: {proof} has unrecorded file(s) {added}"
    return None


def signoff_gate(workspace: str, events: list[dict]) -> str | None:
    """Return the first unmet requirement in registered-task order.

    Require valid proofs and no unrecorded products."""
    if workflow.selection(events) is None:
        return "signoff blocked: no task configuration"
    if in_flight(events):
        return "signoff blocked: task runs remain uncollected"
    required = required_tasks(workspace, events)
    for proof in rules.proof_tasks():
        if proof not in required:
            continue
        if not proof_valid(workspace, events, proof):
            return f"signoff blocked: {proof} not valid"
        if reason := unrecorded_issue(workspace, events, proof):
            return reason
    return None


def signoff_basis(events: list[dict]) -> list[dict]:
    """Assemble the proposition being signed, in registered-task order.

    Include each proof's run, tool identity, requirement verdicts and input paths."""
    basis: list[dict] = []
    required = workflow.recorded_scope(events)
    for proof_name in rules.proof_tasks():
        if proof_name not in required:
            continue
        hit = proof_outcome(events, proof_name)
        if hit is None:
            continue
        unused, outcome = hit
        proof = next(
            proof for proof in outcome["proofs"] if proof["name"] == proof_name
        )
        basis.append(
            {
                "proof": proof_name,
                "run": outcome["run"],
                "tool_versions": outcome.get("tool_versions", {}),
                "requirements": outcome.get("requirements", []),
                "inputs": sorted(proof.get("inputs", {})),
            }
        )
    return basis

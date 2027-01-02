#!/usr/bin/env python3
"""Install missing tool setup from the dispatched inputs, preserving authored files."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates"


def report_error(msg: str) -> None:
    print(f"[timing bootstrap] {msg}", file=sys.stderr)


def infer_top(syn_dir: Path) -> str | None:
    candidates = list((syn_dir / "out").glob("*_syn.v"))
    return candidates[0].name.removesuffix("_syn.v") if len(candidates) == 1 else None


def literal(value):
    return json.dumps(value, ensure_ascii=False).replace("$", "\\$").replace("[", "\\[")


def run(workdir, top: str | None = None) -> int:
    (Path(workdir) / "result.json").unlink(missing_ok=True)
    if not TEMPLATE_DIR.is_dir():
        report_error(f"missing {TEMPLATE_DIR}")
        return 1

    workdir = Path(workdir).resolve()
    inputs = json.loads((workdir / "dispatch.json").read_text(encoding="utf-8"))[
        "inputs"
    ]
    syn_dir = workdir / inputs["netlist"]

    # Resolve TOP from the single out/<TOP>_syn.v when not given.
    if top is None:
        top = infer_top(syn_dir)
        if top is None:
            report_error(f"cannot infer top from {syn_dir}/out/*_syn.v; pass --top")
            return 1

    # Verify the canonical netlist + SDC the TCL reads.
    for f in (syn_dir / "out" / f"{top}_syn.v", syn_dir / "out" / f"{top}_syn.sdc"):
        if not f.is_file():
            report_error(f"missing external reference: {f}")
            return 1

    for source in TEMPLATE_DIR.rglob("*"):
        target = workdir / source.relative_to(TEMPLATE_DIR)
        if source.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

    (workdir / "implementation.tcl").write_text(
        f"set TOP {literal(top)}\nset NETLIST_DIR {literal(str(syn_dir))}\n"
    )
    config = workdir / "config.tcl"
    if not config.exists():
        library = os.environ.get("LIB_DB")
        config.write_text(
            f"set LIB_DB {literal(library)}\n"
            if library
            else "# Cell library and local settings\n"
        )

    print(f"[timing bootstrap] deployed {workdir} (TOP={top})")
    return 0

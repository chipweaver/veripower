"""Deploy tool entrypoints without generating or replacing the experiment."""

import json
import shlex
import shutil
from pathlib import Path

TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates"


def implementation(workdir, top):
    inputs = json.loads((workdir / "dispatch.json").read_text())["inputs"]
    syn = workdir / inputs["netlist"] / "out"
    candidates = [
        p
        for p in syn.glob("*_syn.v")
        if p.is_file() and (not top or p.name == f"{top}_syn.v")
    ]
    if len(candidates) != 1:
        raise ValueError(
            f"expected one {top or '*'}_syn.v in {syn}, found {len(candidates)}"
        )
    return candidates[0]


def run(workdir, top=None):
    dest = Path(workdir).resolve()
    (dest / "result.json").unlink(missing_ok=True)
    implementation(dest, top)
    for src in TEMPLATE_DIR.rglob("*"):
        target = dest / src.relative_to(TEMPLATE_DIR)
        if not src.is_file() or target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.name == "env.sh":
            target.write_text(
                src.read_text() + f"export POWER_TOP={shlex.quote(top or '')}\n"
            )
        else:
            shutil.copy2(src, target)
    (dest / "experiment").mkdir(exist_ok=True)
    print(f"[power bootstrap] deployed missing setup in {dest}")
    return 0

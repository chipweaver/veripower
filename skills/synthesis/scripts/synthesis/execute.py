"""Replace the implementation only after a successful synthesis."""

import os
import shutil
import subprocess
from pathlib import Path

from synthesis import result


def _discard(path):
    if not path.is_symlink() and path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _copy_inputs(source, dest, exclude=(), ancestors=frozenset()):
    """Keep aliases inside the DC attempt, but never write through to its inputs."""
    dest.mkdir()
    inputs = [p for p in source.iterdir() if p.name not in exclude]
    roots = set(inputs)
    pending = list(reversed(inputs))
    local = {}
    while pending:
        src = pending.pop()
        dst = dest / src.relative_to(source)
        if src.is_symlink():
            link = os.readlink(src)
            direct = Path(os.path.abspath(src.parent / link))
            target = src.resolve(strict=True)
            # Every selected input is copied as a whole, including directory aliases.
            if direct in roots or not roots.isdisjoint(direct.parents):
                dst.symlink_to(
                    os.path.relpath(direct, src.parent) if os.path.isabs(link) else link
                )
                continue
            if target.is_dir():
                if target in ancestors or dst.is_relative_to(target):
                    raise ValueError(
                        f"cannot copy recursive directory reference: {src}"
                    )
                _copy_inputs(target, dst, ancestors=ancestors | {target})
                continue
        elif src.is_dir():
            dst.mkdir()
            pending.extend(reversed(list(src.iterdir())))
            continue
        st = src.stat()
        first = local.setdefault((st.st_dev, st.st_ino), dst)
        if first == dst:
            shutil.copy2(src, dst)
            dst.chmod(st.st_mode | 0o200)
        else:
            os.link(first, dst)


def run(workdir) -> int:
    workdir = Path(workdir).resolve()
    log = workdir / "run.log"
    for name in ("result.json", "run.log", "reports"):
        _discard(workdir / name)
    driver = "scripts/dc_run.tcl"
    if not (workdir / driver).is_file():
        raise FileNotFoundError(workdir / driver)
    attempt = workdir / ".pending"
    _discard(attempt)
    _copy_inputs(workdir, attempt, exclude=("dispatch.json", ".pending", "out", "work"))
    print(f"[dc_shell] {log}", flush=True)
    with log.open("w") as stream:
        rc = subprocess.run(
            ["dc_shell", "-f", driver],
            cwd=attempt,
            stdout=stream,
            stderr=subprocess.STDOUT,
        ).returncode
    if rc:
        return max(rc, 1)
    with log.open(errors="replace") as stream:
        if any(line.startswith(("Error:", "ERROR:")) for line in stream):
            return 1
    if result.run(attempt / "reports", [])[0] or result.missing_netlist(attempt):
        return 1
    _discard(workdir / "out")
    (attempt / "out").replace(workdir / "out")
    (attempt / "reports").replace(workdir / "reports")
    shutil.rmtree(attempt)
    return 0

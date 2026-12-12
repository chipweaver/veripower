"""Release fixtures share one build across artifact and native harness checks."""

import os
import shutil
from pathlib import Path

import pytest

from scripts import build as builder

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def release_source(tmp_path_factory):
    source = tmp_path_factory.mktemp("release-source")
    for name in builder.run("git", "ls-files", cwd=ROOT).splitlines():
        original = ROOT / name
        destination = source / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, destination, follow_symlinks=False)
    return source


@pytest.fixture(scope="session")
def release_distribution(release_source, tmp_path_factory):
    if "VERIPOWER_RELEASE_OUTPUT" in os.environ:
        output = Path(os.environ["VERIPOWER_RELEASE_OUTPUT"])
        return output, builder.verify(output)
    output = tmp_path_factory.mktemp("distributions") / "output"
    manifest = builder.build_snapshot(release_source, output, "1" * 40, 1700000000)
    return output, manifest

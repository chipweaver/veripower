"""Tests for framework/scripts/store.py — fs-lifecycle helpers.

Moved from test_state.py (TestPromoteAtomic + TestSubagentTraceMirror).
Imports the store functions from the store module directly to verify
the module boundary.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "framework" / "scripts"))

import store


def publish_lint(root, number):
    task = Path(root) / "Design/lint-cdc"
    run = task / "runs" / str(number)
    manifest = json.loads((run / "result.json").read_bytes())
    store.promote(task, run, manifest["artifacts"])


class TestPromoteAtomic:
    def setup_run(
        self,
        tmp_path,
        monkeypatch,
        task,
        run_n,
        artifacts_list=None,
        dir_artifacts=None,
    ):
        """Set up a run dir with result.json + optional file/dir artifacts.
        Returns (run_dir)."""
        monkeypatch.chdir(tmp_path)
        run_dir = (
            Path("foo", *store.rules.RULES[task].workdir_root, "result.json").parent
            / "runs"
            / str(run_n)
        )
        run_dir.mkdir(parents=True)
        if artifacts_list is None:
            artifacts_list = []
        if dir_artifacts is None:
            dir_artifacts = []
        # Create file artifacts
        for path in artifacts_list:
            (run_dir / path).parent.mkdir(parents=True, exist_ok=True)
            (run_dir / path).write_text(f"content of {path}")
        # Create dir artifacts (non-empty subdirs)
        for path in dir_artifacts:
            d = run_dir / path
            d.mkdir(parents=True, exist_ok=True)
            (d / "child.txt").write_text(f"child of {path}")
        # All artifact paths declared in result.json
        all_artifacts = [{"path": p} for p in (artifacts_list + dir_artifacts)]
        rj = {
            "task": task,
            "module": "foo",
            "produced_at": "2026-04-27T00:00:00Z",
            "status": "pass",
            "artifacts": all_artifacts,
            "task_specific": {},
        }
        # specification/synthesis/etc may need task_specific match — use lint-cdc for simplicity:
        if task == "lint-cdc":
            rj["task_specific"] = {"violations": []}
        (run_dir / "result.json").write_text(json.dumps(rj))
        return run_dir

    def test_promote_creates_canonical_view(self, tmp_path, monkeypatch):
        """Promote run → canonical has hardlinks to result.json + artifacts."""
        run_dir = self.setup_run(
            tmp_path, monkeypatch, "lint-cdc", 1, artifacts_list=["report.txt"]
        )
        publish_lint("foo", 1)
        canonical_rj = Path(
            "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
        )
        canonical_artifact = canonical_rj.parent / "report.txt"
        assert canonical_rj.exists()
        assert canonical_artifact.exists()
        # hardlink: same inode
        assert canonical_rj.stat().st_ino == (run_dir / "result.json").stat().st_ino
        assert (
            canonical_artifact.stat().st_ino == (run_dir / "report.txt").stat().st_ino
        )

    def test_promote_handles_directory_artifact(self, tmp_path, monkeypatch):
        """directory artifacts must work via cp_al
        (tree hardlinks)."""
        run_dir = self.setup_run(
            tmp_path, monkeypatch, "lint-cdc", 1, dir_artifacts=["reports"]
        )
        publish_lint("foo", 1)
        canonical_dir = (
            Path(
                "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
            ).parent
            / "reports"
        )
        assert canonical_dir.is_dir()
        assert (canonical_dir / "child.txt").exists()
        assert (canonical_dir / "child.txt").stat().st_ino == (
            run_dir / "reports" / "child.txt"
        ).stat().st_ino

    def test_promote_replaces_old_canonical(self, tmp_path, monkeypatch):
        """Run 2 promote replaces run 1's canonical view (file artifact)."""
        self.setup_run(
            tmp_path, monkeypatch, "lint-cdc", 1, artifacts_list=["report.txt"]
        )
        publish_lint("foo", 1)
        # run 2 with different content
        run2 = (
            Path(
                "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
            ).parent
            / "runs"
            / "2"
        )
        run2.mkdir()
        (run2 / "report.txt").write_text("v2 content")
        rj = {
            "task": "lint-cdc",
            "module": "foo",
            "produced_at": "2026-04-27T01:00:00Z",
            "status": "pass",
            "artifacts": [{"path": "report.txt"}],
            "task_specific": {"violations": []},
        }
        (run2 / "result.json").write_text(json.dumps(rj))
        publish_lint("foo", 2)
        canonical_rj = Path(
            "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
        )
        # canonical now reflects run 2
        assert canonical_rj.read_text() == (run2 / "result.json").read_text()
        assert (canonical_rj.parent / "report.txt").read_text() == "v2 content"

    def test_promote_replaces_non_empty_directory_artifact(self, tmp_path, monkeypatch):
        """second promote on a dir artifact must work
        (POSIX rename(2) on non-empty target returns ENOTEMPTY; need rmtree-then-rename)."""
        self.setup_run(tmp_path, monkeypatch, "lint-cdc", 1, dir_artifacts=["reports"])
        publish_lint("foo", 1)
        # run 2 with different content in reports/
        run2 = (
            Path(
                "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
            ).parent
            / "runs"
            / "2"
        )
        run2.mkdir()
        (run2 / "reports").mkdir()
        (run2 / "reports" / "v2-area.txt").write_text("v2 area report")
        (run2 / "reports" / "v2-timing.txt").write_text("v2 timing report")
        rj = {
            "task": "lint-cdc",
            "module": "foo",
            "produced_at": "2026-04-27T01:00:00Z",
            "status": "pass",
            "artifacts": [{"path": "reports"}],
            "task_specific": {"violations": []},
        }
        (run2 / "result.json").write_text(json.dumps(rj))
        publish_lint("foo", 2)  # KEY: should not raise ENOTEMPTY
        canonical_dir = (
            Path(
                "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
            ).parent
            / "reports"
        )
        # canonical reports/ now reflects run 2 (v1 child.txt gone, v2 files present)
        assert (canonical_dir / "v2-area.txt").exists()
        assert (canonical_dir / "v2-timing.txt").exists()
        # child.txt is not in canonical
        assert not (canonical_dir / "child.txt").exists()

    def test_promote_failure_leaves_canonical_intact(self, tmp_path, monkeypatch):
        """promote step 1 failure (e.g., missing artifact) → .promote-tmp cleared,
        canonical fully intact."""
        self.setup_run(
            tmp_path, monkeypatch, "lint-cdc", 1, artifacts_list=["report.txt"]
        )
        publish_lint("foo", 1)
        # run 2: artifact references non-existent file
        run2 = (
            Path(
                "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
            ).parent
            / "runs"
            / "2"
        )
        run2.mkdir()
        rj = {
            "task": "lint-cdc",
            "module": "foo",
            "produced_at": "2026-04-27T01:00:00Z",
            "status": "pass",
            "artifacts": [{"path": "missing-artifact.txt"}],
            "task_specific": {"violations": []},
        }
        (run2 / "result.json").write_text(json.dumps(rj))
        # promote should raise
        with pytest.raises((FileNotFoundError, OSError)):
            publish_lint("foo", 2)
        # canonical still reflects run 1 (run 1's produced_at is 00:00, run 2's 01:00)
        canonical_rj = Path(
            "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
        )
        canonical_data = json.loads(canonical_rj.read_text())
        assert canonical_data["produced_at"] == "2026-04-27T00:00:00Z"
        # .promote-tmp cleaned up
        assert not (canonical_rj.parent / ".promote-tmp").exists()

    def test_reject_self_listed_result_json(self, tmp_path, monkeypatch):
        run_dir = self.setup_run(
            tmp_path, monkeypatch, "lint-cdc", 1, artifacts_list=["result.json"]
        )
        with pytest.raises(ValueError, match="result.json"):
            publish_lint("foo", 1)
        assert not (run_dir.parent.parent / "result.json").exists()

    @pytest.mark.parametrize(
        "bad_path", ["../escape.txt", "/etc/escape.txt", "sub/../../escape.txt", ".."]
    )
    def test_promote_rejects_traversal_path(self, tmp_path, monkeypatch, bad_path):
        """A published name must be relative to the delivery."""
        run_dir = self.setup_run(tmp_path, monkeypatch, "lint-cdc", 1)
        rj = run_dir / "result.json"
        data = json.loads(rj.read_text())
        data["artifacts"] = [{"path": bad_path}]
        rj.write_text(json.dumps(data))
        with pytest.raises(ValueError, match="escapes run dir"):
            publish_lint("foo", 1)
        # tmp cleaned up by the except-handler; canonical untouched
        assert not (
            Path(
                "foo", *store.rules.RULES["lint-cdc"].workdir_root, "result.json"
            ).parent
            / ".promote-tmp"
        ).exists()

    def test_promote_refuses_external_directory(self, tmp_path):
        artifact = "reports"
        external = tmp_path / "external_dir"
        external.mkdir()
        (external / "input.txt").write_text("EXTERNAL")
        task = tmp_path / "Design/lint-cdc"
        run = task / "runs/1"
        run.mkdir(parents=True)
        (run / "reports").symlink_to(external, target_is_directory=True)
        (run / "result.json").write_text(
            json.dumps({"artifacts": [{"path": artifact}]})
        )
        with pytest.raises(ValueError, match="reports"):
            publish_lint(tmp_path, 1)
        assert not (task / "reports").exists()
        assert (external / "input.txt").read_text() == "EXTERNAL"
        assert not list(task.glob(".promote-*"))


@pytest.mark.parametrize(
    "artifacts",
    [
        ["reports", "reports/summary.txt"],
        ["reports/summary.txt", "reports", "reports/summary.txt"],
    ],
)
def test_promote_overlapping_artifacts_once(tmp_path, artifacts):
    run = tmp_path / "Design/lint-cdc/runs/1"
    (run / "reports").mkdir(parents=True)
    (run / "reports/summary.txt").write_text("report")
    (run / "result.json").write_text(
        json.dumps({"artifacts": [{"path": p} for p in artifacts]})
    )
    publish_lint(tmp_path, 1)
    assert (tmp_path / "Design/lint-cdc/reports/summary.txt").read_text() == "report"


@pytest.mark.parametrize("failed_move", range(1, 7))
def test_failed_publish_restores_previous_view(tmp_path, monkeypatch, failed_move):
    task = tmp_path / "Design/lint-cdc"
    for number in (1, 2):
        run = task / "runs" / str(number)
        (run / "reports").mkdir(parents=True)
        (run / "reports/summary.txt").write_text(f"report {number}")
        (run / "design.txt").write_text(f"design {number}")
        (run / "result.json").write_text(
            json.dumps(
                {
                    "artifacts": [{"path": "reports"}, {"path": "design.txt"}],
                    "run": number,
                }
            )
        )
    publish_lint(tmp_path, 1)
    before = {
        name: (task / name).read_bytes()
        for name in ["result.json", "design.txt", "reports/summary.txt"]
    }
    rename = store.os.rename
    count = 0

    def _interrupt_move(source, target):
        nonlocal count
        count += 1
        if count == failed_move:
            raise OSError("injected move failure")
        return rename(source, target)

    monkeypatch.setattr(store.os, "rename", _interrupt_move)
    with pytest.raises(OSError, match="injected move failure"):
        publish_lint(tmp_path, 2)
    assert {name: (task / name).read_bytes() for name in before} == before
    assert not list(task.glob(".promote-*"))
    assert (task / "runs/2/design.txt").read_text() == "design 2"
    publish_lint(tmp_path, 2)
    assert (task / "design.txt").read_text() == "design 2"


def test_replacing_canonical_directory_symlink(tmp_path):
    task = tmp_path / "Design/lint-cdc"
    for number in (1, 2):
        run = task / "runs" / str(number)
        (run / "checks").mkdir(parents=True)
        (run / "checks/report").write_text(str(number))
        (run / "reports").symlink_to("checks", target_is_directory=True)
        (run / "result.json").write_text(
            json.dumps({"artifacts": [{"path": "reports"}, {"path": "checks"}]})
        )
        publish_lint(tmp_path, number)
    assert (task / "reports").is_symlink()
    assert (task / "reports/report").read_text() == "2"
    assert (task / "runs/1/reports/report").read_text() == "1"


def test_artifact_cannot_replace_run_history(tmp_path):
    run = tmp_path / "Design/lint-cdc/runs/1"
    (run / "runs").mkdir(parents=True)
    (run / "runs/report.txt").write_text("report")
    envelope = json.dumps({"artifacts": [{"path": "runs"}]})
    (run / "result.json").write_text(envelope)
    with pytest.raises(ValueError, match="run storage"):
        publish_lint(tmp_path, 1)
    assert (run / "result.json").read_text() == envelope
    assert not list(run.parent.parent.glob(".promote-*"))


def test_failed_restoration_retains_staging_evidence(tmp_path, monkeypatch):
    task = tmp_path / "Design/lint-cdc"
    for number in (1, 2):
        run = task / "runs" / str(number)
        run.mkdir(parents=True)
        (run / "design.txt").write_text(f"design {number}")
        (run / "result.json").write_text(
            json.dumps({"artifacts": [{"path": "design.txt"}]})
        )
    publish_lint(tmp_path, 1)
    rename = store.os.rename

    def _fail_publication_and_restoration(source, target):
        if Path(source).parent.name in {"ready", "previous"}:
            raise OSError("move unavailable")
        return rename(source, target)

    monkeypatch.setattr(store.os, "rename", _fail_publication_and_restoration)
    with pytest.raises(OSError, match="move unavailable"):
        publish_lint(tmp_path, 2)
    saved = list(task.glob(".promote-*/previous/design.txt"))
    assert len(saved) == 1 and saved[0].read_text() == "design 1"
    monkeypatch.setattr(store.os, "rename", rename)
    publish_lint(tmp_path, 2)
    assert (task / "design.txt").read_text() == "design 2"
    assert not list(task.glob(".promote-*"))


def test_report_links_need_their_report_in_the_delivery(tmp_path):
    task = tmp_path / "Design/lint-cdc"
    run = task / "runs/1"
    (run / "reports").mkdir(parents=True)
    (run / "spyglass_work").mkdir()
    (run / "spyglass_work/log").write_text("lint")
    (run / "reports/log").symlink_to("../spyglass_work/log")
    (run / "result.json").write_text("{}")
    with pytest.raises(ValueError):
        store.promote(task, run, [{"path": "reports"}])
    store.promote(task, run, [{"path": "reports"}, {"path": "spyglass_work/log"}])
    assert (task / "reports/log").read_text() == "lint"

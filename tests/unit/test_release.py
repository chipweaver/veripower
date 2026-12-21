"""Exercise the shipped archives, including runtime files excluded by npm defaults."""

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

import pytest
from markdown_it import MarkdownIt
from skills_source import skill_names

from scripts import build as builder
from scripts import publish as publisher

ROOT = Path(__file__).resolve().parents[2]


def plugin_inventory(root):
    # Native caches retain Git metadata and Codex's install record outside our payload.
    return {
        name: item
        for name, item in builder.inventory(root).items()
        if name not in {".git", ".codex-marketplace-install.json"}
        and not name.startswith(".git/")
    }


def set_version(source, version):
    previous = builder.read_json(source / "package.json")["version"]
    for name in (
        "package.json",
        "package-lock.json",
        ".claude-plugin/plugin.json",
        ".claude-plugin/marketplace.json",
        ".codex-plugin/plugin.json",
    ):
        path = source / name
        data = builder.read_json(path)
        if name.endswith("marketplace.json"):
            data["plugins"][0]["version"] = version
        else:
            data["version"] = version
        if name == "package-lock.json":
            data["packages"][""]["version"] = version
        builder.write_json(path, data)
    for name in ("README.md", "README.zh.md"):
        path = source / name
        path.write_text(path.read_text().replace(f"v{previous}", f"v{version}"))


@pytest.fixture
def package_registry(release_distribution, release_source, tmp_path):
    """Advertise generated versions through npm's protocol, without public writes."""
    output, manifest = release_distribution
    releases = {manifest["version"]: release_distribution}
    latest = [manifest["version"]]

    def add_version(version):
        source = tmp_path / version / "source"
        shutil.copytree(release_source, source)
        set_version(source, version)
        output = tmp_path / version / "output"
        manifest = builder.build_snapshot(
            source, output, str(len(releases) + 1) * 40, 1700000000
        )
        releases[version] = output, manifest
        latest[0] = version
        return output, manifest

    class Registry(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = unquote(self.path).split("?")[0].rstrip("/")
            if path.startswith("/tar/"):
                version = path.removeprefix("/tar/").removesuffix(".tgz")
                output, manifest = releases[version]
                data = (output / manifest["artifacts"]["npm"]["filename"]).read_bytes()
            elif path.startswith("/@chipweaver/veripower"):
                versions = {
                    version: {
                        **builder.read_json(output / "npm/package.json"),
                        "dist": {
                            "tarball": f"http://127.0.0.1:{self.server.server_port}/tar/{version}.tgz",
                            "integrity": manifest["artifacts"]["npm"]["integrity"],
                        },
                    }
                    for version, (output, manifest) in releases.items()
                }
                if path == "/@chipweaver/veripower":
                    value = {
                        "name": builder.PACKAGE,
                        "dist-tags": {"latest": latest[0]},
                        "versions": versions,
                        # Use older timestamps to isolate update behavior from release-age checks.
                        "time": {
                            version: "2020-01-01T00:00:00.000Z" for version in versions
                        },
                    }
                else:
                    version = path.rsplit("/", 1)[-1]
                    value = versions[latest[0] if version == "latest" else version]
                data = json.dumps(value).encode()
            else:
                self.send_response(302)
                self.send_header("Location", "https://registry.npmjs.org" + self.path)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.send_header(
                "Content-Type",
                "application/octet-stream"
                if path.endswith(".tgz")
                else "application/json",
            )
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Registry)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", add_version
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


@pytest.fixture
def git_marketplace(release_distribution, release_source, tmp_path):
    """Serve a full source default branch and the generated plugin release branch."""
    output, manifest = release_distribution
    repository = tmp_path / "marketplace-source"
    shutil.copytree(release_source, repository)
    builder.run("git", "init", "--quiet", "--initial-branch=main", cwd=repository)
    for key, value in (
        ("user.name", "Installation test"),
        ("user.email", "test@example.invalid"),
        ("commit.gpgsign", "false"),
    ):
        builder.run("git", "config", key, value, cwd=repository)
    builder.run("git", "add", "--all", cwd=repository)
    builder.run("git", "commit", "--quiet", "-m", "Source", cwd=repository)
    directory = tmp_path / "git-server"
    directory.mkdir()
    remote = directory / "marketplace.git"
    builder.run("git", "init", "--bare", "--quiet", str(remote))
    builder.run("git", "push", "--quiet", str(remote), "main", cwd=repository)
    builder.run("git", "symbolic-ref", "HEAD", "refs/heads/main", cwd=remote)
    builder.run("git", "checkout", "--quiet", "--orphan", "release", cwd=repository)

    def publish_tree(tree, version):
        builder.run("git", "rm", "--quiet", "-rf", ".", cwd=repository)
        shutil.copytree(tree, repository, dirs_exist_ok=True)
        builder.run("git", "add", "--all", cwd=repository)
        builder.run("git", "commit", "--quiet", "-m", version, cwd=repository)
        builder.run("git", "push", "--quiet", str(remote), "release", cwd=repository)

    publish_tree(output / "git", manifest["version"])

    def add_version(version):
        source = tmp_path / version / "source"
        shutil.copytree(release_source, source)
        set_version(source, version)
        output = tmp_path / version / "output"
        manifest = builder.build_snapshot(source, output, "2" * 40, 1700000000)
        publish_tree(output / "git", version)
        return manifest

    class GitServer(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle_git(self):
            url = urlsplit(self.path)
            length = int(self.headers.get("Content-Length", "0"))
            result = subprocess.run(
                ["git", "http-backend"],
                env={
                    **os.environ,
                    "GIT_PROJECT_ROOT": str(directory),
                    "GIT_HTTP_EXPORT_ALL": "1",
                    "PATH_INFO": unquote(url.path),
                    "QUERY_STRING": url.query,
                    "REQUEST_METHOD": self.command,
                    "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                    "CONTENT_LENGTH": str(length),
                    "HTTP_GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
                },
                input=self.rfile.read(length),
                capture_output=True,
                check=True,
            )
            headers, body = result.stdout.split(b"\r\n\r\n", 1)
            headers = [line.decode().split(":", 1) for line in headers.splitlines()]
            status = next(
                (int(value.split()[0]) for key, value in headers if key == "Status"),
                200,
            )
            self.send_response(status)
            for key, value in headers:
                if key != "Status":
                    self.send_header(key, value.strip())
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = handle_git
        do_POST = handle_git

    server = ThreadingHTTPServer(("127.0.0.1", 0), GitServer)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/marketplace.git", add_version
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


def test_archives_ship_complete_runtime_and_only_selected_adapters(
    release_distribution, release_source
):
    output, manifest = release_distribution
    for channel in ("git", "npm"):
        names = manifest["files"][channel]
        assert "docs/eda-env.md" in names
        assert (
            "skills/simulation/templates/infra/scripts/run_vcs_regression.sh" in names
        )
        assert "framework/references/schemas/envelope.schema.json" in names
        assert "skills/memory-import/SKILL.md" in names
        assert "docs/recommended-practices.md" in names
        for harness in ("codex", "claude-code", "opencode", "dsh"):
            assert f"skills/memory-import/references/{harness}.md" in names
        assert not any(
            name.startswith(("tests/", "assets/", ".github/", "scripts/"))
            for name in names
        )
        assert (
            not {
                "AGENTS.md",
                "CONTRIBUTING.md",
                "framework/README.md",
                "docs/ARCHITECTURE.md",
                "docs/ARCHITECTURE.zh.md",
                "requirements-dev.txt",
                "package-lock.json",
            }
            & names.keys()
        )
        for rel in builder.selected_files(
            release_source, ["skills/", "framework/scripts/", "framework/references/"]
        ):
            assert (output / channel / rel).read_bytes() == (
                release_source / rel
            ).read_bytes()
    assert ".codex-plugin/adapter.py" in manifest["files"]["git"]
    assert ".agents/plugins/marketplace.json" in manifest["files"]["git"]
    assert ".claude/instructions.md" in manifest["files"]["git"]
    assert "package.json" not in manifest["files"]["git"]
    assert ".dsh/plugins/veripower.js" in manifest["files"]["npm"]
    assert ".opencode/plugins/veripower/server.js" in manifest["files"]["npm"]
    assert not any(
        name.startswith((".agents/", ".claude/", ".codex-plugin/", ".claude-plugin/"))
        for name in manifest["files"]["npm"]
    )


def test_shared_list_addition_ships_without_a_second_npm_list(release_source, tmp_path):
    source = tmp_path / "source"
    shutil.copytree(release_source, source)
    resource = "docs/new-runtime-resource.md"
    (source / resource).write_text(
        "Required runtime resource. [Release metadata](../release.json).\n"
    )
    files = builder.read_json(source / "scripts/files.json")
    files["shared"].append(resource)
    builder.write_json(source / "scripts/files.json", files)
    output = tmp_path / "output"
    manifest = builder.build_snapshot(source, output, "1" * 40, 1700000000)
    for channel in ("git", "npm"):
        names = builder.archive_inventory(
            output / manifest["artifacts"][channel]["filename"],
            "package/" if channel == "npm" else "",
        )
        assert resource in names
    with tarfile.open(output / manifest["artifacts"]["npm"]["filename"]) as archive:
        package = json.load(archive.extractfile("package/package.json"))
    assert package.get("private") is not True


class DocumentLinks(HTMLParser):
    def __init__(self, markdown):
        super().__init__()
        self.urls = set()
        self.feed(MarkdownIt().enable("table").render(markdown))
        self.close()

    def handle_starttag(self, tag, attrs):
        self.urls.update(
            value for key, value in attrs if key in ("href", "src") and value
        )


@pytest.mark.parametrize("channel", ["git", "npm"])
def test_distribution_document_links(release_distribution, release_source, channel):
    output, manifest = release_distribution
    root = output / channel
    online = f"{builder.REPOSITORY}/blob/{manifest['source_commit']}/"
    documents = {p: DocumentLinks(p.read_text()).urls for p in root.rglob("*.md")}
    for doc, links in documents.items():
        for href in links:
            url = urlsplit(href)
            if href.startswith(online):
                path = urlsplit(href.removeprefix(online)).path
                assert (release_source / unquote(path)).exists(), (doc, href)
            elif not (url.scheme or url.netloc) and url.path:
                target = (doc.parent / unquote(url.path)).resolve()
                assert target.is_relative_to(root.resolve()) and target.exists(), (
                    doc,
                    href,
                )

    for lang in ("", ".zh"):
        guide = root / f"docs/USER-MANUAL{lang}.md"
        links = documents[guide]
        assert online + f"docs/ARCHITECTURE{lang}.md" in links
        for adapter in (".claude", ".codex-plugin", ".dsh", ".opencode"):
            path = f"{adapter}/README.md"
            expected = "../" + path if (root / path).is_file() else online + path
            assert expected in links


def test_guide_rewrites_only_reference_destinations(tmp_path):
    root = tmp_path / "release"
    guide = root / "docs/USER-MANUAL.md"
    guide.parent.mkdir(parents=True)
    (tmp_path / "guide.md").touch()
    sample = """`[Demo](absent.md)`

~~~markdown
[demo]: ../guide.md
~~~

```markdown
[Rules](rules.md)
<img src="diagram.svg">
```

[Read more][details]

"""
    guide.write_text(sample + '[details]: ../guide.md#setup "Guide"\n')
    builder.link_user_guide(root, tmp_path, "abc", "")
    url = f"{builder.REPOSITORY}/blob/abc/guide.md#setup"
    assert guide.read_text() == sample + f'[details]: {url} "Guide"\n'
    assert DocumentLinks(guide.read_text()).urls == {url}


def test_missing_guide_reference_fails_generation(tmp_path):
    root = tmp_path / "release"
    guide = root / "docs/USER-MANUAL.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("[Guide][missing]\n\n[missing]: nonexistent-guide.md\n")
    with pytest.raises(ValueError, match="Missing documentation target"):
        builder.link_user_guide(root, tmp_path, "abc", "")


def test_generation_is_reproducible(release_source, tmp_path):
    manifest = builder.build_snapshot(
        release_source, tmp_path / "first", "1" * 40, 1700000000
    )
    repeated = builder.build_snapshot(
        release_source, tmp_path / "output", "1" * 40, 1700000000
    )
    assert repeated == manifest


@pytest.mark.parametrize("channel", ["git", "npm"])
def test_extracted_runtime_runs_outside_checkout(
    release_distribution, tmp_path, channel
):
    output, manifest = release_distribution
    installed = tmp_path / "installed"
    installed.mkdir()
    with tarfile.open(output / manifest["artifacts"][channel]["filename"]) as archive:
        for member in archive:
            if not member.isfile():
                continue
            name = (
                member.name.removeprefix("package/")
                if channel == "npm"
                else member.name
            )
            target = installed / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.extractfile(member).read())
            target.chmod(member.mode)
    workspace = tmp_path / "engineering"
    workspace.mkdir()
    declaration = workspace / "task.yml"
    declaration.write_text(f"workspace: {workspace}\ntargets: [specification]\n")
    (workspace / "intent").mkdir()
    (workspace / "intent/brainstorm.md").write_text("A combinational unsigned adder.\n")
    env = {**os.environ, "PYTHONPATH": "", "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run(
        [
            sys.executable,
            str(installed / "framework/scripts/kernel.py"),
            "apply",
            "--config",
            str(declaration),
        ],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    result = subprocess.run(
        [
            sys.executable,
            str(installed / "framework/scripts/kernel.py"),
            "decide",
            "--workspace",
            str(workspace),
        ],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "specification" in result.stdout
    if channel == "git":
        for adapter_dir in (".claude", ".codex-plugin"):
            for event in ("SessionStart", "SubagentStart"):
                result = subprocess.run(
                    [sys.executable, str(installed / adapter_dir / "adapter.py")],
                    input=json.dumps({"hook_event_name": event}),
                    cwd=workspace,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                assert str(installed) in result.stdout
                assert str(ROOT) not in result.stdout


def test_verify_rejects_changed_artifact(release_distribution, tmp_path):
    output, manifest = release_distribution
    shutil.copyfile(output / "manifest.json", tmp_path / "manifest.json")
    for item in manifest["artifacts"].values():
        shutil.copyfile(output / item["filename"], tmp_path / item["filename"])
    artifact = tmp_path / manifest["artifacts"]["npm"]["filename"]
    artifact.write_bytes(artifact.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="Changed npm archive"):
        builder.verify(tmp_path)


def test_version_mismatch_is_rejected(release_source, tmp_path):
    root = tmp_path / "release_source"
    shutil.copytree(release_source, root)
    path = root / ".codex-plugin/plugin.json"
    data = json.loads(path.read_text())
    data["version"] = "99.0.0"
    builder.write_json(path, data)
    with pytest.raises(ValueError, match="versions disagree"):
        builder.build_snapshot(root, tmp_path / "output", "1" * 40, 1700000000)


def test_build_reads_requested_commit_not_working_copy(release_source, tmp_path):
    root = tmp_path / "repository"
    shutil.copytree(release_source, root)
    builder.run("git", "init", "-q", cwd=root)
    builder.run("git", "add", ".", cwd=root)
    builder.run(
        "git",
        "-c",
        "user.name=Release test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "release_source",
        cwd=root,
    )
    commit = builder.run("git", "rev-parse", "HEAD", cwd=root)
    (root / "skills/env-precheck/SKILL.md").write_text("uncommitted change")
    (root / "skills/untracked.txt").write_text("must not ship")
    output = tmp_path / "output"
    manifest = builder.build(root, commit, output)
    assert manifest["source_commit"] == commit
    assert (output / "git/skills/env-precheck/SKILL.md").read_bytes() == (
        release_source / "skills/env-precheck/SKILL.md"
    ).read_bytes()
    assert not (output / "git/skills/untracked.txt").exists()

    (root / "developer-link").symlink_to("/not-a-release-input")
    builder.run("git", "add", "developer-link", cwd=root)
    builder.run(
        "git",
        "-c",
        "user.name=Release test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "development link",
        cwd=root,
    )
    builder.build(root, "HEAD", tmp_path / "with-dev-link")
    assert (
        builder.run("git", "worktree", "list", "--porcelain", cwd=root).count(
            "worktree "
        )
        == 1
    )


def test_git_release_is_lean_immutable_and_resumable(release_source, tmp_path):
    repository = tmp_path / "release_source"
    shutil.copytree(release_source, repository)
    builder.run("git", "init", "-q", cwd=repository)
    builder.run("git", "add", ".", cwd=repository)
    builder.run(
        "git",
        "-c",
        "user.name=Release test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "release_source",
        cwd=repository,
    )
    output = tmp_path / "output"
    manifest = builder.build(repository, "HEAD", output)
    remote = str(tmp_path / "remote.git")
    builder.run("git", "init", "--bare", "-q", remote)
    builder.run(
        "git", "push", "--quiet", remote, "HEAD:refs/heads/main", cwd=repository
    )
    builder.run("git", "symbolic-ref", "HEAD", "refs/heads/main", cwd=Path(remote))
    first, commit = publisher.prepare_git(output, manifest, tmp_path / "first", remote)
    publisher.publish_git(first, commit, manifest, repository, remote)
    assert builder.run("git", "rev-list", "--count", "release", cwd=Path(remote)) == "1"
    files = builder.run(
        "git", "ls-tree", "-r", "--name-only", "release", cwd=Path(remote)
    ).splitlines()
    assert set(files) == manifest["files"]["git"].keys()
    installed = tmp_path / "installed"
    builder.run("git", "clone", "--quiet", remote, str(installed))
    builder.run("git", "checkout", "release", cwd=installed)
    assert builder.run("git", "rev-parse", "HEAD", cwd=installed) == commit
    assert not builder.run("git", "status", "--porcelain", cwd=installed)
    second, same = publisher.prepare_git(output, manifest, tmp_path / "second", remote)
    assert same == commit
    publisher.publish_git(second, same, manifest, repository, remote)
    (output / "git/skills/env-precheck/SKILL.md").write_text("changed after publish")
    with pytest.raises(ValueError, match="different file tree"):
        publisher.prepare_git(output, manifest, tmp_path / "third", remote)


def test_existing_registry_version_must_match_actual_download(
    release_distribution, monkeypatch
):
    import io

    output, manifest = release_distribution
    package = manifest["artifacts"]["npm"]
    published = {
        "dist": {
            "integrity": package["integrity"],
            "tarball": "https://example.invalid/package.tgz",
        }
    }
    monkeypatch.setattr(
        publisher,
        "urlopen",
        lambda *args, **kwargs: io.BytesIO((output / package["filename"]).read_bytes()),
    )
    publisher.check_registry(manifest, published)
    monkeypatch.setattr(
        publisher, "urlopen", lambda *args, **kwargs: io.BytesIO(b"different bytes")
    )
    with pytest.raises(ValueError, match="Downloaded registry tarball differs"):
        publisher.check_registry(manifest, published)


@pytest.mark.parametrize("target_exists", [False, True])
@pytest.mark.parametrize("latest_suffix", ["", "-rc.1", "+build.1"])
def test_npm_release_cannot_downgrade_latest(
    release_distribution, monkeypatch, target_exists, latest_suffix
):
    output, manifest = release_distribution
    major, minor, patch = map(int, manifest["version"].split("."))
    latest = {"version": f"{major}.{minor}.{patch + 1}{latest_suffix}"}
    monkeypatch.setattr(
        publisher,
        "registry_version",
        lambda version: (
            latest if version == "latest" else (manifest if target_exists else None)
        ),
    )

    def no_publication(*args, **kwargs):
        raise AssertionError("A rejected downgrade must not publish anything")

    monkeypatch.setattr(publisher.subprocess, "run", no_publication)
    with pytest.raises(
        ValueError, match="Refusing to move npm latest to an older version"
    ):
        publisher.publish_npm(output, manifest)


@pytest.mark.parametrize("pending_reads", [0, 2])
@pytest.mark.parametrize("previous_version", ["0.0.1", "0.0.0-stage", "same-core-rc"])
def test_npm_publishes_new_version_and_verifies_actual_bytes(
    release_distribution, monkeypatch, pending_reads, previous_version
):
    import io

    output, manifest = release_distribution
    if previous_version == "same-core-rc":
        previous_version = manifest["version"] + "-rc.1"
    artifact = manifest["artifacts"]["npm"]
    published = {
        "version": manifest["version"],
        "dist": {
            "integrity": artifact["integrity"],
            "tarball": "https://example.invalid/package.tgz",
        },
    }
    calls = []

    def registry(version):
        nonlocal pending_reads
        if calls:
            if version == manifest["version"] and pending_reads:
                pending_reads -= 1
                return None
            return published
        return {"version": previous_version} if version == "latest" else None

    monkeypatch.setattr(publisher, "registry_version", registry)
    monkeypatch.setattr(publisher.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(
        publisher.subprocess, "run", lambda *args, **kwargs: calls.append(args)
    )
    monkeypatch.setattr(
        publisher,
        "urlopen",
        lambda *args, **kwargs: io.BytesIO(
            (output / artifact["filename"]).read_bytes()
        ),
    )
    publisher.publish_npm(output, manifest)
    assert len(calls) == 1
    assert str(output / artifact["filename"]) in calls[0][0]


def test_npm_registry_error_after_submission_does_not_republish(
    release_distribution, monkeypatch
):
    output, manifest = release_distribution
    calls = []
    submitted_reads = 0

    def registry(version):
        nonlocal submitted_reads
        if calls:
            submitted_reads += 1
            if submitted_reads == 1:
                return None
            raise HTTPError("https://registry.npmjs.org", 503, "Unavailable", {}, None)
        return None

    monkeypatch.setattr(publisher, "registry_version", registry)
    monkeypatch.setattr(publisher.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(
        publisher.subprocess, "run", lambda *args, **kwargs: calls.append(args)
    )
    with pytest.raises(HTTPError):
        publisher.publish_npm(output, manifest)
    assert len(calls) == 1


def test_retry_reuses_npm_version_that_already_succeeded(
    release_distribution, monkeypatch
):
    import io

    output, manifest = release_distribution
    artifact = manifest["artifacts"]["npm"]
    published = {
        "version": manifest["version"],
        "dist": {
            "integrity": artifact["integrity"],
            "tarball": "https://example.invalid/package.tgz",
        },
    }
    monkeypatch.setattr(publisher, "registry_version", lambda version: published)
    monkeypatch.setattr(
        publisher,
        "urlopen",
        lambda *args, **kwargs: io.BytesIO(
            (output / artifact["filename"]).read_bytes()
        ),
    )

    def no_republication(*args, **kwargs):
        raise AssertionError("An existing matching version must not be published again")

    monkeypatch.setattr(publisher.subprocess, "run", no_republication)
    publisher.publish_npm(output, manifest)


def test_github_query_failure_stops_before_creating_release(
    release_distribution, monkeypatch
):
    output, manifest = release_distribution
    calls = []

    def fail(args, **kwargs):
        calls.append(args)
        if args[:3] == ["gh", "release", "create"]:
            raise AssertionError(
                "A query failure must not be treated as a missing release"
            )
        return subprocess.CompletedProcess(args, 1, "", "query transport failed")

    monkeypatch.setattr(publisher.subprocess, "run", fail)
    with pytest.raises(RuntimeError, match="query transport failed"):
        publisher.publish_github(output, manifest)
    assert len(calls) == 1


@pytest.mark.parametrize("exists", [False, True])
def test_github_creates_only_a_confirmed_missing_release(
    release_distribution, monkeypatch, exists
):
    output, manifest = release_distribution
    calls = []

    def gh(*args, **kwargs):
        calls.append(args)
        if args[:3] == ("gh", "api", "graphql"):
            return json.dumps(
                {
                    "data": {
                        "repository": {
                            "release": {"id": "existing-release"} if exists else None
                        }
                    }
                }
            )
        if args[:3] == ("gh", "release", "view"):
            return json.dumps({"assets": []})
        return ""

    monkeypatch.setattr(publisher, "run", gh)
    publisher.publish_github(output, manifest)
    assert sum(command[:3] == ("gh", "release", "create") for command in calls) == (
        0 if exists else 1
    )


@pytest.mark.skipif(
    os.environ.get("VERIPOWER_INSTALL_TESTS") != "1",
    reason="opt-in isolated native installation checks",
)
@pytest.mark.parametrize("harness", ["claude", "codex", "dsh", "opencode"])
def test_native_installation_lifecycle(
    release_distribution, tmp_path, harness, request
):
    public = os.environ.get("VERIPOWER_PUBLIC_INSTALL") == "1"
    output, manifest = release_distribution
    workspace = tmp_path / "engineering"
    workspace.mkdir()
    config = tmp_path / "config"
    config.mkdir()
    variable = {
        "claude": "CLAUDE_CONFIG_DIR",
        "codex": "CODEX_HOME",
        "dsh": "DSH_HOME",
        "opencode": "OPENCODE_CONFIG_DIR",
    }[harness]
    env = {**os.environ, variable: str(config)}
    registry_args = []
    if harness in ("dsh", "opencode") and not public:
        registry, add_version = request.getfixturevalue("package_registry")
        env["npm_config_registry"] = registry
        registry_args = [f"--registry={registry}"]
    if harness == "opencode":
        for key in (
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
            "XDG_STATE_HOME",
            "XDG_CACHE_HOME",
        ):
            env[key] = str(tmp_path / key)

    major, minor, patch = map(int, manifest["version"].split("."))
    update_versions = (
        [manifest["version"]]
        if public
        else [
            f"{major}.{minor}.{patch + 1}",
            f"0.{minor + 1}.0" if major == 0 else f"{major + 1}.0.0",
        ]
    )

    expected_git_manifest = manifest
    if harness in ("claude", "codex") and not public:
        marketplace_url, add_git_version = request.getfixturevalue("git_marketplace")

    def prepare_update():
        nonlocal expected_git_manifest
        if public:
            return manifest["version"]
        major, minor, patch = map(int, manifest["version"].split("."))
        version = f"{major}.{minor}.{patch + 1}"
        expected_git_manifest = add_git_version(version)
        return version

    def cli(*args):
        result = subprocess.run(
            [harness, *args],
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    if harness == "claude":
        marketplace = (
            "chipweaver/veripower#release" if public else marketplace_url + "#release"
        )
        cli("plugin", "install", "veripower", "--marketplace", marketplace, "--json")
        record = builder.read_json(config / "plugins/installed_plugins.json")[
            "plugins"
        ]["veripower@chipweaver"][0]
        assert record["version"] == manifest["version"]
        installed = Path(record["installPath"])
        assert plugin_inventory(installed) == manifest["files"]["git"]
        next_version = prepare_update()
        cli("plugin", "marketplace", "update", "chipweaver")
        cli("plugin", "update", "veripower@chipweaver")
        updated = builder.read_json(config / "plugins/installed_plugins.json")[
            "plugins"
        ]["veripower@chipweaver"][0]
        assert updated["version"] == next_version
        assert (
            builder.read_json(Path(updated["installPath"]) / "release.json")["version"]
            == next_version
        )
        assert (
            plugin_inventory(Path(updated["installPath"]))
            == expected_git_manifest["files"]["git"]
        )
        cli("plugin", "disable", "veripower@chipweaver")
        assert (
            builder.read_json(config / "settings.json")["enabledPlugins"][
                "veripower@chipweaver"
            ]
            is False
        )
        cli("plugin", "enable", "veripower@chipweaver")
        assert (
            builder.read_json(config / "settings.json")["enabledPlugins"][
                "veripower@chipweaver"
            ]
            is True
        )
        cli("plugin", "uninstall", "veripower@chipweaver")
        assert (
            "veripower@chipweaver"
            not in builder.read_json(config / "plugins/installed_plugins.json")[
                "plugins"
            ]
        )
        cli("plugin", "install", "veripower@chipweaver")
    elif harness == "codex":
        marketplace = (
            ["chipweaver/veripower", "--ref", "release"]
            if public
            else [marketplace_url, "--ref", "release"]
        )
        cli("plugin", "marketplace", "add", *marketplace, "--json")
        record = json.loads(cli("plugin", "add", "veripower@chipweaver", "--json"))
        assert record["version"] == manifest["version"]
        installed = Path(record["installedPath"])
        # Codex owns any sibling cache metadata; the payload itself is exact.
        assert plugin_inventory(installed) == manifest["files"]["git"]
        next_version = prepare_update()
        cli("plugin", "marketplace", "upgrade", "chipweaver", "--json")
        updated = json.loads(cli("plugin", "list", "--json"))["installed"][0]
        assert updated["version"] == next_version
        updated_roots = [
            path.parent
            for path in installed.parent.glob("*/release.json")
            if builder.read_json(path)["version"] == next_version
        ]
        assert len(updated_roots) == 1
        if not public:
            metadata = builder.read_json(
                updated_roots[0] / ".codex-marketplace-install.json"
            )
            assert metadata["source_type"] == "git"
            assert metadata["source"] == marketplace_url
            assert metadata["ref_name"] == "release"
            assert metadata["revision"] == builder.run(
                "git", "rev-parse", "HEAD", cwd=updated_roots[0]
            )
        assert (
            plugin_inventory(updated_roots[0]) == expected_git_manifest["files"]["git"]
        )
        configuration = config / "config.toml"
        configuration.write_text(
            configuration.read_text().replace("enabled = true", "enabled = false")
        )
        assert (
            json.loads(cli("plugin", "list", "--json"))["installed"][0]["enabled"]
            is False
        )
        configuration.write_text(
            configuration.read_text().replace("enabled = false", "enabled = true")
        )
        assert (
            json.loads(cli("plugin", "list", "--json"))["installed"][0]["enabled"]
            is True
        )
        cli("plugin", "remove", "veripower@chipweaver", "--json")
        assert not json.loads(cli("plugin", "list", "--json"))["installed"]
        cli("plugin", "add", "veripower@chipweaver", "--json")
    elif harness == "dsh":
        package = builder.PACKAGE
        cli("plugin", "--profile", "web", "add", package, *registry_args)
        profile = config / "profiles/web"
        installed = profile / "node_modules/@chipweaver/veripower"
        assert builder.inventory(installed) == manifest["files"]["npm"]
        composed = cli("--profile", "web", "--dump-config")
        assert "@chipweaver/veripower/dsh" in composed
        expected_manifest = manifest
        for version in update_versions:
            if not public:
                _, expected_manifest = add_version(version)
                # Revalidate metadata after the fixture advertises a new release;
                # keep the profile and installed files, reset only its test cache.
                env["XDG_CACHE_HOME"] = str(tmp_path / f"cache-{version}")
            cli(
                "plugin",
                "--profile",
                "web",
                "update",
                package,
                "--latest",
                *registry_args,
            )
            assert builder.read_json(installed / "release.json")["version"] == version
            assert builder.inventory(installed) == expected_manifest["files"]["npm"]
        patch = profile / "cordis.patch.yml"
        original = patch.read_text() if patch.exists() else "[]\n"
        patch.write_text("- id: veripower-dsh\n  disabled: true\n")
        assert "disabled: true" in cli("--profile", "web", "--dump-config")
        patch.write_text(original)
        assert "@chipweaver/veripower/dsh" in cli("--profile", "web", "--dump-config")
        cli("plugin", "--profile", "web", "remove", package)
        assert "@chipweaver/veripower/dsh" not in cli(
            "--profile", "web", "--dump-config"
        )
        cli("plugin", "--profile", "web", "add", package, *registry_args)
        assert builder.inventory(installed) == expected_manifest["files"]["npm"]
    else:
        package = "@chipweaver/veripower"
        cli("plugin", "add", package)
        env["OPENCODE_PASSWORD"] = "local-install-test"
        env["OPENCODE_DISABLE_MODELS_FETCH"] = "true"
        with socket.socket() as address:
            address.bind(("127.0.0.1", 0))
            port = address.getsockname()[1]
        endpoint = f"http://127.0.0.1:{port}"
        log = (tmp_path / "server.log").open("w")
        server = subprocess.Popen(
            [harness, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
            cwd=workspace,
            env=env,
            stdout=log,
            stderr=log,
        )

        expected_skills = {f"veripower:{name}" for name in skill_names(output / "npm")}

        def api(path):
            auth = "Basic " + base64.b64encode(b"opencode:local-install-test").decode()
            with urlopen(
                Request(endpoint + path, headers={"Authorization": auth}), timeout=5
            ) as response:
                return json.load(response)["data"]

        def skills_present(expected, version=None):
            # Plugin activation and config reload are asynchronous native operations.
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                try:
                    actual = {
                        skill["id"]
                        for skill in api("/api/skill")
                        if skill["id"].startswith("veripower:")
                    }
                    loaded = version is None or any(
                        plugin.get("id") == "veripower"
                        and plugin["source"].get("version") == version
                        and plugin["state"]["status"] == "active"
                        for plugin in api("/api/plugin")
                    )
                    if actual == (expected_skills if expected else set()) and loaded:
                        return
                except OSError:
                    if server.poll() is not None:
                        break
                time.sleep(0.1)
            pytest.fail((tmp_path / "server.log").read_text())

        try:
            skills_present(True)
            assert "veripower" in cli("plugin", "list", "--server", endpoint)
            payloads = list(
                (tmp_path / "XDG_CACHE_HOME").rglob(
                    "node_modules/@chipweaver/veripower/release.json"
                )
            )
            assert payloads
            assert builder.inventory(payloads[0].parent) == manifest["files"]["npm"]
            cli("plugin", "check", "--server", endpoint)
            for version in update_versions:
                expected_manifest = manifest if public else add_version(version)[1]
                cli("plugin", "update", package, "--server", endpoint)
                skills_present(True, version)
                payload = next(
                    path.parent
                    for path in (tmp_path / "XDG_CACHE_HOME").rglob(
                        "node_modules/@chipweaver/veripower/release.json"
                    )
                    if builder.read_json(path)["version"] == version
                )
                assert builder.inventory(payload) == expected_manifest["files"]["npm"]
            configuration = config / "opencode.json"
            data = builder.read_json(configuration)
            assert package in data["plugins"]
            data["plugins"].append("-veripower")
            builder.write_json(configuration, data)
            skills_present(False)
            data["plugins"].remove("-veripower")
            builder.write_json(configuration, data)
            skills_present(True)
            cli("plugin", "remove", package)
            assert package not in builder.read_json(configuration)["plugins"]
            skills_present(False)
            cli("plugin", "add", package)
            skills_present(True)
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
            log.close()

#!/usr/bin/env python3
"""Publish verified archives and advance Git only after registry verification."""

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

if __package__:
    from .build import PACKAGE, REPOSITORY, run, verify
else:
    from build import PACKAGE, REPOSITORY, run, verify


def registry_version(version):
    url = f"https://registry.npmjs.org/{quote(PACKAGE, safe='')}/{version}"
    try:
        with urlopen(url, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def check_registry(manifest, published):
    expected = manifest["artifacts"]["npm"]["integrity"]
    if published["dist"]["integrity"] != expected:
        raise ValueError("Registry version already exists with different package bytes")
    with urlopen(published["dist"]["tarball"], timeout=60) as response:
        actual = (
            "sha512-"
            + base64.b64encode(hashlib.sha512(response.read()).digest()).decode()
        )
    if actual != expected:
        raise ValueError(
            "Downloaded registry tarball differs from the verified artifact"
        )


def publish_npm(output, manifest):
    version = manifest["version"]
    latest = registry_version("latest")
    if latest:
        # A prerelease cannot outrank our stable target when their numeric cores match.
        latest_core = latest["version"].split("-", 1)[0].split("+", 1)[0]
        if tuple(map(int, latest_core.split("."))) > tuple(
            map(int, version.split("."))
        ):
            raise ValueError("Refusing to move npm latest to an older version")
    published = registry_version(version)
    if published is None:
        artifact = output / manifest["artifacts"]["npm"]["filename"]
        # The caller supplies native interactive login or the workflow's OIDC identity.
        subprocess.run(
            [
                "npm",
                "publish",
                str(artifact),
                "--access",
                "public",
                "--tag",
                "latest",
                "--ignore-scripts",
            ],
            check=True,
        )
        published = registry_version(version)
        while published is None:
            print(f"Waiting for npm to make {version} available...", flush=True)
            time.sleep(30)
            published = registry_version(version)
    check_registry(manifest, published)
    latest = registry_version("latest")
    if latest is None or latest["version"] != version:
        raise ValueError(
            "Registry latest does not select this version; inspect publication state before continuing"
        )


def remote_refs(remote):
    output = run(
        "git",
        "ls-remote",
        remote,
        "refs/heads/release",
        "refs/tags/v*",
        "refs/tags/plugin-v*",
    )
    return dict(line.split("\t")[::-1] for line in output.splitlines())


def prepare_git(output, manifest, temporary, remote):
    """Validate immutable refs and build a commit whose parent is only release history."""
    version = manifest["version"]
    commit = manifest["source_commit"]
    refs = remote_refs(remote)
    source_ref = f"refs/tags/v{version}"
    plugin_ref = f"refs/tags/plugin-v{version}"
    existing_source = refs.get(source_ref + "^{}", refs.get(source_ref))
    if existing_source and existing_source != commit:
        raise ValueError(f"v{version} already identifies a different source commit")
    root = temporary / "plugin"
    shutil.copytree(output / "git", root)
    run("git", "init", "-q", cwd=root)
    run("git", "add", "--all", cwd=root)
    tree = run("git", "write-tree", cwd=root)
    parent = refs.get("refs/heads/release")
    if parent:
        run(
            "git",
            "fetch",
            "--quiet",
            remote,
            f"{parent}:refs/remotes/origin/release",
            cwd=root,
        )
        previous = json.loads(run("git", "show", f"{parent}:release.json", cwd=root))
        old_version = tuple(map(int, previous["version"].split(".")))
        new_version = tuple(map(int, version.split(".")))
        if old_version > new_version:
            raise ValueError("Refusing to move release to an older version")
        if old_version == new_version:
            if run("git", "rev-parse", f"{parent}^{{tree}}", cwd=root) != tree:
                raise ValueError(
                    "Release version already exists with a different file tree"
                )
    existing_plugin = refs.get(plugin_ref)
    if existing_plugin:
        run("git", "fetch", "--quiet", remote, f"{plugin_ref}:{plugin_ref}", cwd=root)
        if run("git", "rev-parse", f"{plugin_ref}^{{tree}}", cwd=root) != tree:
            raise ValueError(
                "Plugin version tag already exists with a different file tree"
            )
        plugin_commit = run("git", "rev-parse", plugin_ref, cwd=root)
    elif parent and run("git", "rev-parse", f"{parent}^{{tree}}", cwd=root) == tree:
        plugin_commit = parent
    else:
        args = [
            "git",
            "commit-tree",
            tree,
            "-m",
            f"Release VeriPower {version}\n\nSource: {commit}",
        ]
        if parent:
            args += ["-p", parent]
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "VeriPower release",
            "GIT_AUTHOR_EMAIL": "release@users.noreply.github.com",
            "GIT_COMMITTER_NAME": "VeriPower release",
            "GIT_COMMITTER_EMAIL": "release@users.noreply.github.com",
        }
        plugin_commit = subprocess.run(
            args, cwd=root, env=env, check=True, capture_output=True, text=True
        ).stdout.strip()
    return root, plugin_commit


def publish_git(root, plugin_commit, manifest, repository, remote):
    version = manifest["version"]
    # Source and payload tags identify different histories; neither is ever rewritten.
    refs = remote_refs(remote)
    if f"refs/tags/v{version}" not in refs:
        run(
            "git",
            "push",
            remote,
            f"{manifest['source_commit']}:refs/tags/v{version}",
            cwd=repository,
        )
    run(
        "git",
        "push",
        "--atomic",
        remote,
        f"{plugin_commit}:refs/heads/release",
        f"{plugin_commit}:refs/tags/plugin-v{version}",
        cwd=root,
    )
    refs = remote_refs(remote)
    if (
        refs.get("refs/heads/release") != plugin_commit
        or refs.get(f"refs/tags/plugin-v{version}") != plugin_commit
    ):
        raise RuntimeError(
            "Remote Git release pointers do not identify the published plugin"
        )
    source = refs.get(f"refs/tags/v{version}^{{}}", refs.get(f"refs/tags/v{version}"))
    if source != manifest["source_commit"]:
        raise RuntimeError("Remote source tag does not identify the verified commit")


def publish_github(output, manifest):
    version = manifest["version"]
    repository = "chipweaver/veripower"
    tag = f"v{version}"
    assets = [output / "manifest.json"] + [
        output / item["filename"] for item in manifest["artifacts"].values()
    ]
    query = "query($owner: String!, $repo: String!, $tag: String!) { repository(owner: $owner, name: $repo) { release(tagName: $tag) { id } } }"
    owner, name = repository.split("/")
    result = json.loads(
        run(
            "gh",
            "api",
            "graphql",
            "-f",
            f"query={query}",
            "-f",
            f"owner={owner}",
            "-f",
            f"repo={name}",
            "-f",
            f"tag={tag}",
        )
    )
    if result["data"]["repository"]["release"] is None:
        # No assets are replaced on retries. Check existing uploads below instead.
        run(
            "gh",
            "release",
            "create",
            tag,
            "--repo",
            repository,
            "--draft",
            "--title",
            f"VeriPower {version}",
            "--notes",
            f"Source: {manifest['source_commit']}\n\nGit plugins: release branch; immutable plugin-v{version} tag.\nnpm: {PACKAGE}@{version}",
        )
    data = json.loads(
        run("gh", "release", "view", tag, "--repo", repository, "--json", "assets")
    )
    names = {item["name"] for item in data["assets"]}
    for asset in assets:
        if asset.name in names:
            with tempfile.TemporaryDirectory() as temporary:
                run(
                    "gh",
                    "release",
                    "download",
                    tag,
                    "--repo",
                    repository,
                    "--pattern",
                    asset.name,
                    "--dir",
                    temporary,
                )
                if (Path(temporary) / asset.name).read_bytes() != asset.read_bytes():
                    raise ValueError(f"Existing release asset differs: {asset.name}")
        else:
            run("gh", "release", "upload", tag, str(asset), "--repo", repository)
    run("gh", "release", "edit", tag, "--repo", repository, "--draft=false", "--latest")


def publish(output, repository, remote):
    manifest = verify(output)
    if run("git", "rev-parse", "HEAD", cwd=repository) != manifest["source_commit"]:
        raise ValueError("Publish checkout must identify the verified source commit")
    with tempfile.TemporaryDirectory(prefix="veripower-publish-") as temporary:
        root, commit = prepare_git(output, manifest, Path(temporary), remote)
        publish_npm(output, manifest)
        publish_git(root, commit, manifest, repository, remote)
    publish_github(output, manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--repository", type=Path, default=Path(__file__).resolve().parents[1]
    )
    args = parser.parse_args()
    publish(args.output.resolve(), args.repository.resolve(), REPOSITORY + ".git")


if __name__ == "__main__":
    main()

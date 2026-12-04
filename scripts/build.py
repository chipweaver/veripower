#!/usr/bin/env python3
"""Build both distributions from one committed source tree; no install-time build."""

import argparse
import base64
import gzip
import hashlib
import io
import json
import posixpath
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

REPOSITORY = "https://github.com/chipweaver/veripower"
PACKAGE = "@chipweaver/veripower"


def run(*args, cwd=None):
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(
            f"{args[0]} failed: {result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout.strip()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(root):
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Release files must be regular files: {path}")
        if path.is_file():
            result[path.relative_to(root).as_posix()] = {
                "sha256": digest(path.read_bytes()),
                "executable": bool(path.stat().st_mode & 0o111),
            }
    return result


def version_at(root):
    package = read_json(root / "package.json")
    version = package["version"]
    if package["name"] != PACKAGE or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected scoped package name and stable X.Y.Z version")
    lock = read_json(root / "package-lock.json")
    manifests = [
        lock,
        lock["packages"][""],
        read_json(root / ".claude-plugin/plugin.json"),
        read_json(root / ".claude-plugin/marketplace.json")["plugins"][0],
        read_json(root / ".codex-plugin/plugin.json"),
    ]
    if any(item["version"] != version for item in manifests):
        raise ValueError("Package, lockfile and plugin versions disagree")
    if lock["name"] != PACKAGE or lock["packages"][""]["name"] != PACKAGE:
        raise ValueError("Lockfile package names disagree")
    for name in ("README.md", "README.zh.md"):
        if f"v{version}" not in (root / name).read_text(encoding="utf-8"):
            raise ValueError(f"{name} does not show version {version}")
    return version


def selected_files(root, entries):
    selected = set()
    for entry in entries:
        path = root / entry
        if not path.exists() or path.is_symlink():
            raise ValueError(f"Missing or linked release input: {entry}")
        for item in path.rglob("*") if path.is_dir() else [path]:
            if item.is_symlink():
                raise ValueError(f"Linked release input: {item}")
            if item.is_file():
                selected.add(item.relative_to(root))
    return sorted(selected)


def documentation_links(root, source, commit):
    """Keep runtime links local; link omitted source/development files to their commit."""

    def target(md, url, raw=False):
        if not url or url.startswith("#") or urlsplit(url).scheme:
            return url
        parts = urlsplit(url)
        rel = posixpath.normpath((md.parent / parts.path).relative_to(root).as_posix())
        if (root / rel).exists():
            return url
        if not (source / rel).exists():
            raise ValueError(
                f"Missing documentation target in {md.relative_to(root)}: {url}"
            )
        base = (
            f"https://raw.githubusercontent.com/chipweaver/veripower/{commit}"
            if raw
            else f"{REPOSITORY}/blob/{commit}"
        )
        suffix = f"#{parts.fragment}" if parts.fragment else ""
        return f"{base}/{rel}{suffix}"

    paths = list((root / "docs").glob("*.md"))
    paths += [p for p in root.glob(".*/README.md")]
    for md in paths:
        text = md.read_text(encoding="utf-8")
        text = re.sub(
            r"(\]\()([^\s)]+)(\))", lambda m: m[1] + target(md, m[2]) + m[3], text
        )
        text = re.sub(
            r'(src=")([^"]+)(")', lambda m: m[1] + target(md, m[2], True) + m[3], text
        )
        md.write_text(text, encoding="utf-8")


def archive_tree(root, archive, epoch):
    with archive.open("wb") as output:
        with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tar:
                for name, item in inventory(root).items():
                    data = (root / name).read_bytes()
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mode = 0o755 if item["executable"] else 0o644
                    info.mtime = epoch
                    tar.addfile(info, io.BytesIO(data))


def archive_inventory(archive, prefix=""):
    result = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            name = member.name
            if prefix:
                if not name.startswith(prefix):
                    raise ValueError(f"Unexpected archive member: {name}")
                name = name[len(prefix) :]
            if member.isdir():
                continue
            if (
                not member.isfile()
                or name.startswith("/")
                or ".." in Path(name).parts
                or name in result
            ):
                raise ValueError(f"Unsafe or duplicate archive member: {name}")
            result[name] = {
                "sha256": digest(tar.extractfile(member).read()),
                "executable": bool(member.mode & 0o111),
            }
    return result


def build_snapshot(source, output, commit, epoch):
    version = version_at(source)
    files = read_json(source / "scripts/files.json")
    output.mkdir(parents=True, exist_ok=False)
    metadata = {"package": PACKAGE, "version": version, "source_commit": commit}
    manifest = {**metadata, "artifacts": {}, "files": {}}
    for channel in ("git", "npm"):
        destination = output / channel
        destination.mkdir()
        entries = files["shared"] + files[channel]
        for rel in selected_files(source, entries):
            target = destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / rel, target)
        for lang in ("", ".zh"):
            text = (source / f"scripts/README.{channel}{lang}.md").read_text(
                encoding="utf-8"
            )
            (destination / f"README{lang}.md").write_text(
                text.replace("@VERSION@", version), encoding="utf-8"
            )
        write_json(destination / "release.json", metadata)
        if channel == "npm":
            package = read_json(destination / "package.json")
            del package["private"]
            package["files"] = entries + ["README.md", "README.zh.md", "release.json"]
            write_json(destination / "package.json", package)
        documentation_links(destination, source, commit)
        manifest["files"][channel] = inventory(destination)
        if channel == "git":
            archive = output / f"veripower-git-{version}.tar.gz"
            archive_tree(destination, archive, epoch)
        else:
            packed = json.loads(
                run(
                    "npm",
                    "pack",
                    "--ignore-scripts",
                    "--json",
                    "--pack-destination",
                    str(output),
                    cwd=destination,
                )
            )
            archive = output / packed[0]["filename"]
        manifest["artifacts"][channel] = {
            "filename": archive.name,
            "sha256": digest(archive.read_bytes()),
        }
    npm_data = (output / manifest["artifacts"]["npm"]["filename"]).read_bytes()
    manifest["artifacts"]["npm"]["integrity"] = (
        "sha512-" + base64.b64encode(hashlib.sha512(npm_data).digest()).decode()
    )
    write_json(output / "manifest.json", manifest)
    verify(output)
    return manifest


def verify(output):
    manifest = read_json(output / "manifest.json")
    for channel in ("git", "npm"):
        artifact = manifest["artifacts"][channel]
        archive = output / artifact["filename"]
        data = archive.read_bytes()
        if digest(data) != artifact["sha256"]:
            raise ValueError(f"Changed {channel} archive")
        if channel == "npm":
            integrity = (
                "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
            )
            if integrity != artifact["integrity"]:
                raise ValueError("npm integrity does not match the archive")
        actual = archive_inventory(archive, "package/" if channel == "npm" else "")
        if actual != manifest["files"][channel]:
            raise ValueError(
                f"{channel} archive differs from the selected release tree"
            )
        tree = output / channel
        if tree.exists() and inventory(tree) != actual:
            raise ValueError(f"Changed {channel} directory")
    return manifest


def build(repository, ref, output):
    commit = run("git", "rev-parse", f"{ref}^{{commit}}", cwd=repository)
    epoch = int(run("git", "show", "-s", "--format=%ct", commit, cwd=repository))
    with tempfile.TemporaryDirectory(prefix="veripower-source-") as temporary:
        source = Path(temporary) / "source"
        run(
            "git",
            "worktree",
            "add",
            "--quiet",
            "--detach",
            str(source),
            commit,
            cwd=repository,
        )
        try:
            return build_snapshot(source, output, commit, epoch)
        finally:
            run("git", "worktree", "remove", str(source), cwd=repository)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("build")
    command.add_argument(
        "--repository", type=Path, default=Path(__file__).resolve().parents[1]
    )
    command.add_argument("--ref", default="HEAD")
    command.add_argument("--output", type=Path, required=True)
    command = sub.add_parser("verify")
    command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        result = build(args.repository.resolve(), args.ref, args.output.resolve())
    else:
        result = verify(args.output.resolve())
    print(
        json.dumps(
            {key: result[key] for key in ("version", "source_commit", "artifacts")},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

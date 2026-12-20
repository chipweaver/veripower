# Releasing VeriPower

[中文版](RELEASING.zh.md)

VeriPower builds two distributions from one source commit and version:

- The `release` Git branch contains complete Claude Code and Codex plugins and
  their native marketplaces. `plugin-vX.Y.Z` retains each generated tree.
- The public npm package `@chipweaver/veripower` contains the DSH CLI bundle
  (including `dsh web`) and OpenCode v2 adapter. DSH Desktop is outside this scope.

The source tag is `vX.Y.Z`. GitHub Releases retain both archives and
`manifest.json`, with the source commit, version, file hashes, executable bits and
npm integrity. Plugin commits form a history of generated trees, separate from
source history.

## Build and validate

Update versions according to [versioning](../CONTRIBUTING.md#versioning), then
commit the inputs and select that commit:

```bash
python scripts/build.py build --ref <source-commit> --output /tmp/veripower-distributions
python scripts/build.py verify /tmp/veripower-distributions
```

Use a new output directory. The builder reads a detached Git worktree and creates
`git/`, `npm/`, two archives and `manifest.json`. [files.json](../scripts/files.json)
is the sole runtime file list. It includes complete skills and framework resources,
then adds each channel's adapters. The source npm package is private; the builder
generates the publishable package and its explicit `files` list. Users do not build
files during installation. Runtime Python dependencies are in `requirements.txt`;
repository testing and lint dependencies are in `requirements-dev.txt`.

Check the source using [CONTRIBUTING](../CONTRIBUTING.md#development-and-validation)
and the generated products using [tests](../tests/README.md). Acceptance covers:

1. Complete runtime files and references, selected adapters, consistent versions
   and source identity, executable permissions, and absence of root development files.
2. Extracted framework CLI execution outside the checkout; installed skill sets,
   parent/child context, completion, and native permission acceptance/refusal.
3. Isolated native installation, actual version upgrades, disable, enable, removal
   and reinstall. Collect active executors before update/removal and check fresh
   sessions afterwards. Installation does not grant hook trust or command permissions.

The validation baseline is Linux, Python 3.10+, Node.js 24.24.0, Claude Code 2.1.332,
Codex CLI 0.173.0, DSH CLI 0.3.0-rc.4 with pnpm 11.21.0, and OpenCode 2.4.4.
Record actual versions when changing it. Test setup and evidence limits are in the
[testing guide](../tests/README.md).

## First publication and publisher setup

A new npm package needs an authenticated local first publish before its Trusted
Publisher can be configured. Create or join the npm `chipweaver` organization with
package publishing rights. Verify your email, enable 2FA and run `npm login` on the
publishing machine.

After completing the build and validation above, check out the recorded source
commit and run the publisher against the validated output:

```bash
npm_config_browser=false python scripts/publish.py /tmp/veripower-distributions
```

Complete any authentication URL in your browser. `browser=false` prints the URL
without trying to launch a browser on the publishing machine. The publisher creates
the npm version, Git refs and GitHub Release; the source directory itself is not
the npm publication target.

After the package exists, configure its npm Trusted Publisher:

| Field | Value |
|---|---|
| GitHub owner / repository | `chipweaver` / `veripower` |
| Workflow filename | `release.yml` |
| Allowed action | Direct `npm publish` |

Use GitHub-hosted runners, `id-token: write`, Node.js 24 and npm 11.5.1+.
OIDC needs no stored publishing token and generates provenance for public packages
from public repositories. Follow [npm Trusted Publishing](https://docs.npmjs.com/trusted-publishers/)
for account setup. Verify OIDC with a subsequent new version: reusing an already
published version skips `npm publish` and does not prove OIDC works.

## Routine releases

The [Release workflow](../.github/workflows/release.yml) must exist on the
repository's default branch to be manually dispatchable. With Trusted Publishing
configured, select the reviewed source branch or an immutable source tag in the
Run workflow selector, or use:

```bash
gh workflow run release.yml --ref <source-branch-or-tag>
```

The workflow builds, validates and publishes both distributions. GitHub records
the event SHA when dispatching; checkout, builds and npm provenance use that same
commit. To release a specific reviewed commit, select an immutable source tag
pointing to it. Ordinary pushes do not publish.

## Retry a partial release

After npm accepts a publish, the publisher waits for the version to become
available after npm's scan, then verifies the downloaded tarball before advancing
Git refs. The Git branch and plugin tag update together. Git and npm are separate
transactions, so retry a partial release with the same source and artifacts.
Matching versions and assets are reused; content conflicts and query failures stop publication.
Keep version refs immutable and stable pointers moving forward. Re-running the
same workflow run retains its original event SHA.

## Verify public installation

After publication, the workflow repeats native installation checks through all
four public entry points. For the local first publish, run:

```bash
VERIPOWER_RELEASE_OUTPUT=/tmp/veripower-distributions \
VERIPOWER_INSTALL_TESTS=1 VERIPOWER_PUBLIC_INSTALL=1 \
python -m pytest -q tests/unit/test_release.py -k native_installation_lifecycle
```

Verify npm `latest`, the Git `release` branch,
installed versions and paths, skills, context and lifecycle behavior. A release is
complete only after these checks pass. See each harness's installation guide for commands.

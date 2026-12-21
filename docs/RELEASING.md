# Releasing VeriPower

[中文版](RELEASING.zh.md)

## Routine releases

[Bump the version](../CONTRIBUTING.md#versioning), commit the changes and have
the release reviewed. In GitHub Actions, open the [Release workflow](../.github/workflows/release.yml),
choose **Run workflow** and select the reviewed source branch or tag. You can
also start the release with the GitHub CLI.

```bash
gh workflow run release.yml --ref <source-branch-or-tag>
```

The branch or tag resolves to a commit when you start the workflow. Use an
immutable tag to pin the release to the exact commit you reviewed.
Ordinary pushes do not publish.

Both distributions share one source commit and version. Once the builds and
tests pass, the workflow publishes them in this order.

| Destination | What to expect |
|---|---|
| npm | `latest` selects the new version of `@chipweaver/veripower` for the DeepSeek Harness CLI (including `dsh web`, excluding DSH Desktop) and OpenCode v2. |
| Git | The `release` branch carries the Claude Code and Codex plugins and their marketplaces. The tag `plugin-vX.Y.Z` identifies the generated plugin commit and `vX.Y.Z` identifies the source commit. |
| GitHub Release | Both archives and `manifest.json` are attached. The manifest records the source commit, version, file hashes, executable bits and npm integrity value. |

The final workflow step installs the plugins from their public entry points in
all four agent harnesses. It checks installed versions, paths and files, then
exercises updates, disabling, re-enabling, removal and reinstallation. The
release is complete when these checks pass.

## Retry a partial release

Once you have resolved the failure, open the failed run in GitHub Actions and
choose **Re-run all jobs** to use the original commit. For a local retry, use
the same commit and verified artifacts.

A version can appear on npm before Git and GitHub Release are up to date.
The publisher verifies the downloaded npm tarball and checks `latest` before
updating the `release` branch and plugin tag together. It reuses matching
versions and assets. If a remote query fails or published content differs,
publication stops. Check the remote state and keep version tags immutable.

## Build and validate locally

Check out the commit you want to test. Run these commands from the repository
root with an output directory that does not yet exist.

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
npm ci --ignore-scripts
python scripts/build.py build --ref HEAD --output /tmp/veripower-distributions
python scripts/build.py verify /tmp/veripower-distributions
```

The [distribution file list](../scripts/files.json) selects shared files and
channel-specific adapters from the requested commit. The builder produces
`git/`, `npm/`, two archives and `manifest.json`. The `verify` command checks the
archives and output trees against the manifest.

Run the [source checks](../CONTRIBUTING.md#development-and-validation), then
export `VERIPOWER_RELEASE_OUTPUT` with the path to the output directory for the
[distribution and installation checks](../tests/README.md#distribution-and-installation-checks).
Use the tool versions in the [release workflow](../.github/workflows/release.yml)
and record any local differences.

- Check the version, source commit, runtime files, executable bits and adapters.
  In the user guide, links to bundled installation guides should stay local.
  Links to other platforms and the architecture guide should open the
  corresponding source revision on GitHub.
- Run the extracted framework CLI outside the checkout. Check skill loading,
  parent and child context, completion notifications, and both allowed and
  denied tool calls.
- Test installation and upgrades in isolation. Let active executors finish and
  collect their results before updating or removing a plugin. Check plugin
  state, hook trust and command permissions in a fresh session.

## First npm publication

To create the npm package, publish locally from an account with publishing
rights in the `chipweaver` organization. Verify your npm email address, enable
two-factor authentication and run `npm login`. Check that you can push branches
and tags with Git and create a GitHub Release with the GitHub CLI.

After local validation, check that `HEAD` matches the source commit recorded
in `manifest.json`. The publisher uploads the verified npm tarball from
the output directory. If npm requests browser authentication, open the URL it
prints.

```bash
npm_config_browser=false python scripts/publish.py /tmp/veripower-distributions
```

After publishing locally, run the public installation checks.

```bash
VERIPOWER_RELEASE_OUTPUT=/tmp/veripower-distributions \
VERIPOWER_INSTALL_TESTS=1 VERIPOWER_PUBLIC_INSTALL=1 \
python -m pytest -q tests/unit/test_release.py -k native_installation_lifecycle
```

### Set up trusted publishing for subsequent releases

Set up the publisher when the next version is ready. npm requires the first
successful trusted publish within two days of configuration.

In the npm package settings, select GitHub Actions as the
[trusted publisher](https://docs.npmjs.com/trusted-publishers/) and enter
these values.

| Setting | Value |
|---|---|
| GitHub owner and repository | `chipweaver` / `veripower` |
| Workflow filename | `release.yml` |
| Allowed action | Direct `npm publish` |

Manual dispatch requires the workflow on the default branch. The workflow
runs on a GitHub-hosted runner and uses `id-token: write` to authenticate to
npm via OIDC without a stored publishing token. npm automatically generates
provenance for public packages published from public repositories.

Verify OIDC with a new version. The publisher skips `npm publish` when
retrying a version already on npm.

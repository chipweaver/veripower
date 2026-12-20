# VeriPower on DeepSeek Harness

VeriPower installs as a DeepSeek Harness profile layer. The adapter registers
the shared skills through the native provider.

## Install

VeriPower requires DSH 0.2.2-rc.2 or later for `wait_agent` in the default subagent
tools. DSH checks the peer dependency ranges in [package.json](../package.json)
when installing and loading the bundle.

The CLI requires `pnpm` on `PATH`. Install and run VeriPower in the same profile.
The examples use `web`.

```bash
dsh plugin --profile web add @chipweaver/veripower
dsh web
```

For a working copy:

```bash
dsh plugin --profile web add /path/to/veripower
dsh web
```

`web` provides an interactive entry point. For SDK sessions, see the
[native SDK guide](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/sdk/server/README.md).

In the chosen profile, ask the agent to list VeriPower skills. With reviewed
requirements at `{workspace_dir}/intent/brainstorm.md`, run `design-flow` for the
workspace's absolute path. If requirements need discussion, use `brainstorm` in a
separate session first. See the [User Guide](../docs/USER-MANUAL.md) for the task
workflow and the [EDA environment guide](../docs/eda-env.md) for execution prerequisites.

The [bundle guide](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/develop/basic/publish.md)
and [CLI reference](https://github.com/deepseek-ai/deepseek-harness/blob/master/apps/cli/README.md)
describe profile installation and layer ordering.

## Runtime behavior

The [adapter](plugins/veripower.js) registers the installed skills, supplies native
tool mappings and adds scheduling context after a native subagent starts. Skill loading,
subagents, completion notifications and permissions use DSH's native mechanisms.
Use `wait_agent` while waiting and confirm executor exit from its native finished
notice; `job_output` waits for background command results.

## Update or remove

The CLI commands below manage the `web` profile used by `dsh web`.
DSH Desktop is outside this release's supported installation and validation scope.

Collect active task runs before updating or removing the plugin. These operations
can remove files still needed by an executor. After changes, start a new session
and check the loaded version, skills and adapter paths.

To update to the current published release, including a new minor or major version:

```bash
dsh plugin --profile web update @chipweaver/veripower --latest
```

Without `--latest`, pnpm keeps updates within the profile's saved version range.
To reproduce an experiment, install an exact package version.

To remove:

```bash
dsh plugin --profile web remove @chipweaver/veripower
```

If removal interrupted a flow, restore the bundle and resume the session to
collect the outstanding work.

Profiles with hot reload enabled apply watched configuration changes while
running. Follow DSH's restart prompt. Restart profiles without hot reload
after changes.

To disable the adapter, add this entry to the profile's `cordis.patch.yml` list:

```yaml
- id: veripower-dsh
  disabled: true
```

Remove that patch entry to re-enable it.

## Check the integration

```bash
dsh --profile web --dump-config
```

The composed configuration should include `veripower-dsh`. In a running session,
check skill loading, background completion and DSH permissions. After uninstalling,
a new session should expose neither VeriPower skills nor its tool mapping.

To test a local checkout, see the [DeepSeek Harness checks](../tests/README.md#deepseek-harness).

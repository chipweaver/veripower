# Testing VeriPower

Choose tests by the behavior a change could affect. Contribution guidance lives in
[CONTRIBUTING.md](../CONTRIBUTING.md#development-and-validation).
The [adapter guide](../docs/ADAPTERS.md) connects these checks
to the adapter implementations and shared workflow responsibilities.

| Location | Purpose |
|---|---|
| `unit/` | Code behavior, including CLI and adapter integration tests |
| `contracts/` | Consistency across declarations, files and documented commands |

Contract checks may invoke code, for example to verify a documented CLI command.
Prefer exercising the shipped producer over reproducing its logic in a test. Review
prose quality directly; assertions about wording do not establish agent behavior.

## Run

Run `npm ci` first for the JavaScript adapter dependencies.

```bash
python -m pytest tests/unit/ tests/contracts/
pre-commit run --all-files
```

Task composition is exercised by `unit/test_workflow.py` through the shipped
engine, task schemas and publisher, including real CLI subprocesses. Existing
full-pipeline scenarios explicitly select all tasks through `workflow_helpers.py`;
the production engine has no implicit full-flow configuration.

`unit/test_model_observations.py` checks completion from successful kernel replies,
including repeated queries, evidence reuse and redispatch.

Other tests may also require optional local tools; inspect skips when interpreting
a run.

## Native runtime checks

These opt-in checks exercise agent harnesses through installed CLIs or runtime
packages. See the [release guide](../docs/RELEASING.md) for the validation baseline.

For Codex:

```bash
VERIPOWER_CODEX_TESTS=1 python -m pytest -q tests/unit/test_codex_runtime.py
```

These use a local Codex app-server and a scripted Responses endpoint. Permission
probes use fixture hooks. The installed-plugin probe loads the generated distribution through its native
marketplace and checks that installation leaves hooks untrusted. Hook trust bypass
is limited to the test session. See [Codex setup](../.codex-plugin/README.md) for
the adapter's verification scope.

OpenCode 2 native checks use a packed plugin and a scripted localhost provider:

```bash
VERIPOWER_OPENCODE_TESTS=1 python -m pytest -q tests/unit/test_harness_runtime.py -k opencode
```

Set `VERIPOWER_OPENCODE_BIN` when using a separate OpenCode 2 binary. These checks
cover installed skills, fresh child context, background completion and scheduling
reminders. They verify that OpenCode enforces its shell permission rules.

DeepSeek Harness native checks use the published 0.3.0-rc.4 packages.
Set `VERIPOWER_DSH_NODE_MODULES` to their `node_modules` directory and run the same
file with `-k dsh`. They cover skill registration, scoped prompt assembly and native
post-execution decisions through the native tool registry and execution pipeline.
The deferred context passes through the current session-format writer.

Claude Code uses a scripted localhost Messages endpoint to check parent/child
skill loading, explicit/default background launches, foreground completion,
failed launches, scheduling reminders and streaming-session lifetime. The denial
case verifies that Claude Code blocks commands when Bash access is denied.

```bash
VERIPOWER_CLAUDE_TESTS=1 python -m pytest -q tests/unit/test_harness_runtime.py -k claude
```

## Distribution and installation checks

`unit/test_release.py` exercises the actual Git and npm archives, reproducible
generation from a selected commit, installed CLI execution outside the checkout,
immutable Git release refs and partial-publication retries. Native installation
and lifecycle checks require all four harness CLIs and pnpm, and are opt-in:

```bash
VERIPOWER_INSTALL_TESTS=1 python -m pytest -q tests/unit/test_release.py
```

Shared fixtures build current tracked files into both distributions. Set
`VERIPOWER_RELEASE_OUTPUT` to check an already-built release instead. Native runtime
tests use those archives and trees, with skill expectations derived from the
packaged directories.

Before publication, Claude Code and Codex install from a local Git server with
the full source on its default branch and the generated payload on `release`.
This exercises branch selection and actual marketplace upgrades. Payload checks
distinguish published files from Git and installation metadata managed by the harness.

DSH and OpenCode install real tarballs from a local npm protocol
endpoint. Their lifecycle checks advertise later patch and version-range-breaking
releases and verify the installed version and payload. DSH gets a fresh test
metadata cache between simulated releases; its profile stays installed. For each
harness, the tests check updates, disablement, re-enablement, removal and
reinstallation by inspecting registrations and installed revisions. After publication, public CLI checks use
`VERIPOWER_PUBLIC_INSTALL=1`; see the [release guide](../docs/RELEASING.md) for the
full command.

## Experiments

Model and EDA experiments are manual checks outside the default pytest run.
Scripted providers exercise harness behavior. Use separate experiments for model
judgment and EDA quality. Verify each harness directly and report unrun checks.

Add targeted checks for affected behavior that existing tests do not exercise.
Execution and recovery checks may involve concurrent tasks, delegated review,
restart recovery or controlled failures.

## Helpers and fixtures

Shared helpers live in `skills_source.py`; shared release fixtures live in
`conftest.py`. Test-specific fixtures live beside their tests.

Report parser fixtures isolate tool syntax and measurement semantics. They do not
encode a benchmark design or set acceptance thresholds from its measurements.

Use controlled tool responses to test routing and error propagation through the
shipped entrypoints. Keep native report fragments needed for syntax and unit
handling; archive full design experiments separately.

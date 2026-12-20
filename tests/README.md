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

Run these opt-in checks from a checkout with the CLI or runtime packages installed.
The [release workflow](../.github/workflows/release.yml) pins the versions used for
release validation. The scripted providers run locally without model credentials.

### Claude Code

```bash
claude plugin validate . --strict
claude plugin validate .claude-plugin/plugin.json --strict
python -m pytest -q tests/unit/test_adapter_context.py tests/unit/test_dispatch_context.py
VERIPOWER_CLAUDE_TESTS=1 python -m pytest -q tests/unit/test_harness_runtime.py -k claude
```

The runtime probe loads the Git distribution with `--plugin-dir` and uses a scripted
Messages endpoint. It checks parent and child skills, explicit and default background
launches, foreground completion, failed launches, reminders, Bash denial and
streaming session lifetime.

### Codex

```bash
VERIPOWER_CODEX_TESTS=1 python -m pytest -q tests/unit/test_codex_runtime.py
```

A local Codex app-server and scripted Responses endpoint exercise independent child
context, launch reminders and parent waiting. Fixture hooks test command approvals
and denials under Codex's permission rules.
The marketplace test verifies that installing the plugin leaves its hooks untrusted.
The hook trust override applies only to the test session.

### OpenCode v2

```bash
node --check .opencode/plugins/veripower/server.js
VERIPOWER_OPENCODE_TESTS=1 python -m pytest -q tests/unit/test_harness_runtime.py -k opencode
```

Set `VERIPOWER_OPENCODE_BIN` to select a separate OpenCode 2 binary. An isolated
server loads the packed plugin and uses a scripted provider to check skills,
independent child context, background completion, reminders and shell permissions.

### DeepSeek Harness

Set `VERIPOWER_DSH_NODE_MODULES` to the `node_modules` directory of the DSH version
pinned in the release workflow. This example assumes a global npm installation.

```bash
node --check .dsh/plugins/veripower.js
VERIPOWER_DSH_NODE_MODULES="$(npm root --global)/@deepseek-ai/dsh/node_modules" \
  python -m pytest -q tests/unit/test_harness_runtime.py -k dsh
```

The component probe checks skill registration, scoped prompts, post-execution
decisions and session encoding of deferred context. It uses a fixture subagent
tool. Verify background execution and reload in a running [DSH profile](../.dsh/README.md).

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

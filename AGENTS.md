# VeriPower

VeriPower is a host-neutral IC design workflow plugin. This file guides development
of the plugin repository; installed skills and adapters carry their own execution instructions.

## Task references

- For repository changes, follow [CONTRIBUTING.md](CONTRIBUTING.md) for development and validation.
- For scheduling, artifact provenance or acceptance changes, consult
  [the architecture](docs/ARCHITECTURE.md) and [the framework guide](framework/README.md)
  for the runtime model and implementation entry points.
- For task changes, inspect `skills/<task>/SKILL.md`, its scripts and relevant references together.
  Shared machine interfaces live in `framework/references/schemas/`.
- For installation and platform integration, use [README.md](README.md) and the relevant adapter guide.

## Runtime boundaries

- `framework/scripts/kernel.py` owns the workspace's append-only `events.jsonl`, dispatch and
  outcome collection, and records decisions and signoff. Kernel commands, including queries,
  remove owner-write permission from `intent/` to protect source materials from incidental writes.
- `framework/scripts/rules.py` declares task inputs, directory roots and execution placement.
  These declarations define dependencies and legal repair owners, including the failed task.
- `skills/design-flow/SKILL.md` defines orchestration and applies the task's actual
  authorization to decisions. Platform adapters provide native tool integration and preserve
  host permissions.

`signoff` records acceptance when the task calls for it, after checking current proofs.
The record applies to the accepted evidence; readiness alone does not record acceptance.

## Task boundaries

Tasks own their workdir artifacts and close through their own CLI; `simulation-triage`
is a diagnosis task and does not establish a completion conclusion. The kernel publishes
the outputs declared in each run's `result.json`. The workspace's `intent/` tree contains the
original requirements and referenced authorities used to resolve discrepancies in derived documents.

Specification owns requirements, design choices and interface/clock boundaries. RTL design owns
the module split and implementation. Verification derives expected behavior from independent
requirements; implementation evidence may support diagnosis. Task owners assess review findings
and resolve demonstrated defects before acceptance.

`brainstorm` and `env-precheck` are pre-pipeline skills. They neither close tasks nor write
kernel events.

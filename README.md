<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-text-dark.png">
    <img alt="VeriPower" src="assets/logo-text-light.png" width="360">
  </picture>
</p>

<div align="center">
  <video src="https://github.com/user-attachments/assets/894a51d6-f9dd-4a8b-991b-8e9a916ea9ad" controls></video>
</div>

English | [中文](README.zh.md)

Paper: [VeriPower: A Spiral Approach to Agentic Chip Design and Verification](https://arxiv.org/abs/2612.01084).

Blog (in Chinese): [VeriPower：让 Coding agents 自主开发芯片](https://veripower.org/zh/blog/veripower/).

**VeriPower** is a chip front-end development method for coding agents, available
as an open-source plugin. Agents start with functional requirements and power,
performance and area (PPA) targets, then refine the implementation through cycles
of design, verification and evaluation.

Its **spiral approach** lets design and checking evolve together, with the original
requirements guiding every iteration:

1. An orchestrating agent and workflow engine coordinate design, verification and
   PPA evaluation. Independent tasks run in parallel, and their results feed back
   into the next round of development.
2. Agents explore candidate designs during specification, microarchitecture
   design and RTL development. They use feasibility analysis and experiments to
   move beyond the first plausible solution.
3. Agents turn the original chip requirements into executable checks and apply
   them throughout development. Each revision is checked against those
   requirements, helping agents stay on course during long runs.

## Getting started

### 1. Install and check tools

Install and enable VeriPower by following the guide for your agent harness
([Claude Code](.claude/README.md), [OpenCode v2](.opencode/README.md),
[OpenCode v1.19.0](https://github.com/chipweaver/veripower/blob/opencode-v1/.opencode/README.md),
[DeepSeek Harness](.dsh/README.md) or [Codex](.codex-plugin/README.md)).
Start a session and ask the agent to list the VeriPower skills to confirm that
the plugin loaded.

The agent's execution environment needs:

- Python 3.10 or later, with the packages in [requirements.txt](requirements.txt).
- For the full flow, Synopsys SpyGlass, VCS with UVM, Verdi,
  Design Compiler and PrimeTime, with the corresponding licenses and cell
  libraries. See [EDA Tool Environment](docs/eda-env.md) for setup.

The tools needed depend on your selected goals and their prerequisites. Use
`env-precheck` in a separate session to check tool availability and license
readiness before starting the affected work.

### 2. Provide requirements

Choose an engineering workspace, replacing `{workspace_dir}` below with its
absolute path. Provide your original requirements and references: ask the agent
to organize them under `{workspace_dir}/intent/`, or prepare `intent/brainstorm.md`
and its references yourself.

Use an existing specification if it covers the task. If you need to clarify the
requirements, use `brainstorm` in a separate session and review its output before
starting the flow.

### 3. Start the flow

Start a new session with VeriPower enabled and ask:

> Run the `design-flow` skill for `{workspace_dir}`, using the original requirements and references I provided. Complete functional verification and synthesis for this task.

The agent can create a declaration from your request, or use one you provide:

```yaml
# Engineering workspace for requirements, artifacts and run history.
# Choose a new directory or resume work in an existing one.
workspace: /path/to/workspace

# Requested outcomes. VeriPower schedules the work and includes
# prerequisite tasks and checks.
targets:
  - simulation
  - synthesis
```

Results are published under `Design/` and `Verification/` in the workspace.
Depending on your goals, these include specifications, RTL, UVM testbenches,
constraints and netlists, along with verification and analysis reports.

Work can resume across sessions, and you can set new goals after each delivery.
The [User Guide](docs/USER-MANUAL.md) covers configuration, resuming work and
extending a project.

### Import memory (optional)

Use [`memory-import`](docs/USER-MANUAL.md#import-memory-optional) to help your agent
remember content from existing documents for future tasks. You can also choose from
[engineering practices the VeriPower team recommends](docs/recommended-practices.md).

## Documentation

- [Run a chip design project](docs/USER-MANUAL.md)
- [Set up and troubleshoot EDA tools](docs/eda-env.md)
- [How VeriPower works](docs/ARCHITECTURE.md)
- [Develop and test VeriPower](CONTRIBUTING.md)
- [Maintain existing adapters or add support for a new agent harness](docs/ADAPTERS.md)

## Citation

```bibtex
@misc{ma2026veripower,
  title={VeriPower: A Spiral Approach to Agentic Chip Design and Verification},
  author={Haocheng Ma and Guanyuan Chen and Yier Jin},
  year={2026},
  eprint={2612.01084},
  archivePrefix={arXiv},
  primaryClass={cs.AR},
  url={https://arxiv.org/abs/2612.01084}
}
```

Version: v0.2.16 · [MIT License](LICENSE) · [Issues](https://github.com/chipweaver/veripower/issues)

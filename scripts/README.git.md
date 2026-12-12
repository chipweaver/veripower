# VeriPower

English | [中文](README.zh.md)

Give your coding agent a workflow for chip design and verification.

Version: v@VERSION@.

This distribution includes the complete Python runtime and native Git plugins for two agent harnesses.

- [Claude Code installation](.claude/README.md)
- [Codex installation](.codex-plugin/README.md)

Install the packages in [requirements.txt](requirements.txt) in the Python 3.10+
environment used by your agent. Prepare the tools, libraries and licenses described
in the [EDA environment guide](docs/eda-env.md).

Use [`memory-import`](docs/USER-MANUAL.md#import-memory-optional) to help your agent
remember content from existing documents for future tasks. You can also choose from
[engineering practices the VeriPower team recommends](docs/recommended-practices.md).

See the [User Guide](docs/USER-MANUAL.md) to start or resume a design project.
Source commit and version are recorded in [release.json](release.json).

[Source and other agent harnesses](https://github.com/chipweaver/veripower) · [MIT License](LICENSE)

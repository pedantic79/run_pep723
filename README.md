# `run_pep723`

`run_pep723` runs Python scripts and development tools in an isolated environment managed by [`uv`](https://docs.astral.sh/uv/). It scans PEP 723 inline script metadata, combines the declared dependencies, sources, and package indexes, and creates one temporary environment for the requested command.

The executable is a standalone, extensionless Python script. It does not create or modify a project `.venv` and does not require companion files after installation.

## Installation

Install [`uv`](https://docs.astral.sh/uv/getting-started/installation/), then copy the executable to a directory on `PATH`:

```bash
install -m 755 run_pep723 ~/.local/bin/run_pep723
```

The executable uses `#!/usr/bin/env -S`, as supported by current macOS and GNU/Linux environments. Its own Python 3.11+ runtime and small `tomli-w` dependency are managed by uv and may be downloaded on first use.

## Features

- Scans top-level `.py` files in the working directory by default.
- Supports explicit scan files and directories with `--scan` / `-s`.
- Supports deterministic recursive scanning with `--recursive` / `-R`.
- Automatically includes an executed Python script and existing `.py` command arguments.
- Merges PEP 723 dependencies, `[tool.uv.sources]`, and `[[tool.uv.index]]` entries.
- Resolves relative local sources and indexes from the script that declares them.
- Uses the executed script's `requires-python` constraint when selecting Python.
- Exposes installed dependency paths to static tools that do not process `.pth` files.
- Uses system temporary storage and works from a read-only working directory.
- Leaves existing projects and virtual environments untouched.

## Usage

```bash
run_pep723 [options] <script_or_tool> [args...]
```

Options must appear before the command:

- `-h, --help`: Show help and exit.
- `-R, --recursive`: Recursively scan directories, excluding common cache and build directories.
- `-s, --scan <path>`: Scan a specific file or directory; repeat to add paths.
- `--no-scan`: Disable wrapper-managed metadata scanning.
- `--with <package>`: Add a package or tool to the environment; repeat as needed.
- `--with-verbose-uv`: Show wrapper diagnostics and normal uv output.

## Metadata behavior

Every discovered PEP 723 script contributes its dependencies, uv sources, and uv indexes. Duplicate declarations are removed. Conflicting source definitions, conflicting same-name indexes, and multiple default indexes produce an error that names the declaring scripts.

Only a script that `run_pep723` actually executes controls the environment's Python version. This includes a direct `.py` command and the script operand in invocations such as `python script.py`. Files found only through directory scanning can target other Python versions without preventing tools such as Ruff from analyzing them together.

Relative `path` sources and local index URLs are resolved against the declaring script before the temporary project is created. Other `tool.uv` settings are not merged and produce a warning when encountered; unrelated tool namespaces are ignored.

`--no-scan` delegates a direct script to native `uv run`, so that script's own inline metadata still works. With an explicit interpreter command, such as `run_pep723 --no-scan python script.py`, metadata scanning is fully disabled.

## Examples

Run a script with inline dependencies:

```python
# /// script
# requires-python = ">=3.11"
# dependencies = ["requests"]
# ///
import requests

print(requests.get("https://example.com").status_code)
```

```bash
run_pep723 script.py
```

Run a tool with dependencies collected from local scripts:

```bash
run_pep723 --with ruff ruff check .
```

Scan selected locations:

```bash
run_pep723 --scan scripts --scan tools/helper.py --with pytest pytest
```

Recursively scan the working directory:

```bash
run_pep723 --recursive --with ty ty check
```

## Development

The project uses [`just`](https://github.com/casey/just) for development commands:

- `just test`: Run the pytest suite.
- `just lint`: Run Ruff lint and formatting checks.
- `just typecheck`: Run ty against the implementation and tests.
- `just`: Run all checks.

The test suite uses local wheel fixtures for dependency-resolution tests, keeping routine execution independent of third-party test packages such as Rich or Requests.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

# `run_pep723`

`run_pep723` is a wrapper script designed to run tools or execute Python scripts using [`uv`](https://github.com/astral-sh/uv)'s native isolated execution.

It automatically detects Python scripts in the current directory containing [PEP 723](https://peps.python.org/pep-0723/) metadata (inline script metadata), merges their declared dependencies, and passes them to `uv run` using the `--with-requirements` flag. This allows you to run scripts and development tools in a fully isolated, ephemeral environment without creating, maintaining, or cleaning up a local `.venv` directory.

## Features

- **[PEP 723](https://peps.python.org/pep-0723/) Inline Metadata Support**: Automatically scans all `.py` files in the current working directory (or specific paths if `--scan` is used), as well as the target script being run and any Python scripts passed as command-line arguments. It extracts dependencies from any files using PEP 723 format (supporting optional leading/trailing whitespace around delimiters like `# /// script` as permitted by the specification) and registers them as requirement inputs.
- **Custom Scan Paths**: Scan custom target files or directories using `--scan <path>` or `-s <path>`.
- **Recursive Scanning**: Scan subdirectories recursively for PEP 723 metadata when `--recursive` or `-R` is passed, automatically ignoring standard directories (e.g., `.git`, `.venv`, `.tox`, etc.) to prevent performance degradation.
- **Batch Grep Performance Optimization**: Queries all Python files in target directories in a single batch using a pipeline of `find` and `xargs grep` instead of running `grep` in a loop once per file. This significantly improves scan times and minimizes system process overhead.
- **Disable Scanning entirely**: Suppress all automatic scanning with `--no-scan` when running simple commands that require no local dependencies.
- **No Local `.venv` Clutter**: Runs commands in an isolated environment managed directly inside `uv`'s central cache. No `.venv` directory is created, modified, or deleted in your workspace.
- **Unified Dependency Context**: Merges dependencies from *all* scanned PEP 723 scripts so that analysis tools (like `pytest`, `ruff`, or `mypy`) can execute in a single, comprehensive environment.
- **Requirements Deduplication**: Automatically deduplicates requirements files based on their absolute paths before processing, preventing duplicate dependencies and options being passed when scanning or targeting scripts multiple times.
- **Custom Tool Execution**: Run any specific script or CLI tool within the environment, and optionally pre-install other tools using the `--with` flag (e.g., `ruff`, `black`).
- **Workspace Friendly**: Safe to run anywhere, including inside folders with existing `pyproject.toml` or `.venv` configurations, without interfering with local setups.
- **Quiet Execution by Default**: Suppresses diagnostic logs and `uv` setup/progress output so that only the output of the executed script or tool is displayed on success. Use `--with-verbose-uv` to force verbose output.

## Prerequisites

- [uv](https://github.com/astral-sh/uv) (fast Python package installer and resolver) must be installed and available in your `PATH`. A pre-flight check is run upon script execution, and the script exits with an error if `uv` is not present.

## Usage

```bash
run_pep723 [options] <script_or_tool> [args...]
```

### Options

- `-h, --help`: Show the help message and exit.
- `-R, --recursive`: Scan subdirectories recursively (ignores standard directories like `.git`, `.venv`, etc.).
- `-s, --scan <path>`: Specify files or directories to scan (can be specified multiple times).
- `--no-scan`: Disable automatic scanning entirely.
- `--with <tool>`: Install and run the specified tool (can be specified multiple times).
- `--with-verbose-uv`: Show verbose output from `uv` commands and the wrapper script.

### Behavior

1. **Dependency Scanning**: Locates matching `.py` scripts that declare inline PEP 723 metadata. By default, it scans the current working directory. If one or more `--scan` / `-s` options are specified, it scans only those paths instead. If `--no-scan` is not set, it also automatically scans the target script being run (if it's a Python script) and any command-line arguments that are existing Python scripts. If `--no-scan` is set, scanning is skipped entirely.
2. **Command Assembly**: Compiles a list of `--with-requirements <file>` arguments for each matching script found.
3. **Execution**: Executes the specified script or tool using `uv run --isolated`, appending the compiled requirements and any `--with <tool>` choices.

## Examples

### Running a script with [PEP 723](https://peps.python.org/pep-0723/) metadata
If you have a script `script.py` with inline metadata:
```python
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "requests",
# ]
# ///
import requests
print("Hello World!")
```
Run it like this:
```bash
run_pep723 script.py arg1 arg2
```

### Running tools without installing them globally
You can run tools like `ruff` or `black` on your files using the `--with` flag:
```bash
run_pep723 --with ruff ruff check script.py
```

Using multiple tools together:
```bash
run_pep723 --with black --with ruff black --check script.py
```

## Development and Testing

A command runner and automated test suite are provided to verify script behavior:

- **Run tests**: `just test` (executes the pytest suite in [test_run_pep723.py](test_run_pep723.py))
- **Lint script**: `just lint` (runs `shellcheck` on `run_pep723`)
- **Typecheck tests**: `just typecheck` (runs `ty check` on the tests)
- **Run all**: `just`

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "pytest>=8,<10",
# ]
# ///
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest


SCRIPT_PATH = Path(__file__).parent / "run_pep723"


@pytest.fixture(scope="module")
def implementation() -> ModuleType:
    loader = importlib.machinery.SourceFileLoader("run_pep723_impl", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def run_wrapper(
    args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 90,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT_PATH), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def create_wheel(
    directory: Path,
    *,
    distribution: str,
    module: str,
    value: str,
    version: str = "1.0.0",
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    normalized = distribution.replace("-", "_")
    wheel = directory / f"{normalized}-{version}-py3-none-any.whl"
    dist_info = f"{normalized}-{version}.dist-info"
    files = {
        f"{module}.py": f"VALUE = {value!r}\n",
        f"{dist_info}/METADATA": (
            f"Metadata-Version: 2.1\nName: {distribution}\nVersion: {version}\n"
        ),
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\n"
            "Generator: run-pep723-tests\n"
            "Root-Is-Purelib: true\n"
            "Tag: py3-none-any\n"
        ),
    }
    record_lines = [f"{name},," for name in files]
    record_lines.append(f"{dist_info}/RECORD,,")
    files[f"{dist_info}/RECORD"] = "\n".join(record_lines) + "\n"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
    return wheel


def metadata_script(
    *,
    dependencies: list[str] | None = None,
    requires_python: str | None = None,
    extra_metadata: str = "",
    body: str = "",
    whitespace: bool = False,
) -> str:
    dependencies = dependencies or []
    opening = "  #   ///   script  " if whitespace else "# /// script"
    lines = [opening]
    if requires_python is not None:
        lines.append(f'# requires-python = "{requires_python}"')
    lines.append("# dependencies = [")
    lines.extend(f'#   "{dependency}",' for dependency in dependencies)
    lines.append("# ]")
    if extra_metadata:
        lines.extend(
            f"# {line}" if line else "#" for line in extra_metadata.splitlines()
        )
    lines.append("# ///")
    if body:
        lines.append(body.rstrip("\n"))
    return "\n".join(lines) + "\n"


def test_help() -> None:
    result = run_wrapper(["--help"])
    assert result.returncode == 0
    assert "Usage:" in result.stdout
    assert "--with" in result.stdout


def test_no_command_is_an_error() -> None:
    result = run_wrapper([])
    assert result.returncode == 1
    assert "No script or tool specified" in result.stderr


def test_run_simple_command(tmp_path: Path) -> None:
    result = run_wrapper(["python", "-c", "print('hello')"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "hello"


def test_relative_local_source_and_executed_python_constraint(tmp_path: Path) -> None:
    wheel = create_wheel(
        tmp_path / "wheels",
        distribution="pep723-demo",
        module="pep723_demo",
        value="loaded locally",
    )
    script = tmp_path / "nested" / "script.py"
    script.parent.mkdir()
    script.write_text(
        metadata_script(
            dependencies=["pep723-demo"],
            requires_python=">=3.13",
            extra_metadata=(
                "[tool.uv.sources]\n"
                f'pep723-demo = {{ path = "../wheels/{wheel.name}" }}'
            ),
            body=(
                "import sys\n"
                "import pep723_demo\n"
                "print(sys.version_info[:2])\n"
                "print(pep723_demo.VALUE)"
            ),
        )
    )

    result = run_wrapper(["python", str(script)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "(3, 13)" in result.stdout or "(3, 14)" in result.stdout
    assert "loaded locally" in result.stdout


def test_cross_version_execution_does_not_inject_bootstrap_stdlib(
    tmp_path: Path,
) -> None:
    script = tmp_path / "requires_new_python.py"
    script.write_text(
        metadata_script(
            requires_python=">=3.14",
            body="import pathlib, sys\nprint(sys.version_info[:2])\nprint(pathlib.__file__)",
        )
    )

    result = run_wrapper([str(script)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "(3, 14)" in result.stdout
    assert "python3.9" not in result.stdout
    assert "SRE module mismatch" not in result.stderr


def test_internal_launcher_runs_under_older_target_python(tmp_path: Path) -> None:
    script = tmp_path / "requires_python39.py"
    script.write_text(
        metadata_script(
            requires_python="==3.9.*",
            body="import sys\nprint(sys.version_info[:2])",
        )
    )

    result = run_wrapper(["python", str(script)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "(3, 9)"


def test_whitespace_tolerant_metadata(tmp_path: Path) -> None:
    script = tmp_path / "whitespace.py"
    script.write_text(
        metadata_script(whitespace=True, body="print('whitespace works')")
    )
    result = run_wrapper(["python", str(script)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "whitespace works"


def test_no_scan_delegates_direct_script_metadata_to_uv(tmp_path: Path) -> None:
    wheel = create_wheel(
        tmp_path / "wheels",
        distribution="native-demo",
        module="native_demo",
        value="native metadata",
    )
    script = tmp_path / "native.py"
    script.write_text(
        metadata_script(
            dependencies=["native-demo"],
            extra_metadata=(
                f'[tool.uv.sources]\nnative-demo = {{ path = "./wheels/{wheel.name}" }}'
            ),
            body="import native_demo\nprint(native_demo.VALUE)",
        )
    )

    direct = run_wrapper(["--no-scan", str(script)], cwd=tmp_path)
    assert direct.returncode == 0, direct.stderr
    assert direct.stdout.strip() == "native metadata"

    through_python = run_wrapper(["--no-scan", "python", str(script)], cwd=tmp_path)
    assert through_python.returncode != 0
    assert "ModuleNotFoundError" in through_python.stderr


def test_specific_and_multiple_scan_paths(tmp_path: Path) -> None:
    first_wheel = create_wheel(
        tmp_path / "wheels",
        distribution="first-demo",
        module="first_demo",
        value="first",
    )
    second_wheel = create_wheel(
        tmp_path / "wheels",
        distribution="second-demo",
        module="second_demo",
        value="second",
    )
    first = tmp_path / "first.py"
    first.write_text(
        metadata_script(dependencies=[f"first-demo @ {first_wheel.resolve().as_uri()}"])
    )
    scan_directory = tmp_path / "scan"
    scan_directory.mkdir()
    second = scan_directory / "second.py"
    second.write_text(
        metadata_script(
            dependencies=[f"second-demo @ {second_wheel.resolve().as_uri()}"]
        )
    )
    runner = tmp_path / "runner.py"
    runner.write_text(
        "import first_demo, second_demo\nprint(first_demo.VALUE, second_demo.VALUE)\n"
    )

    result = run_wrapper(
        ["-s", str(first), "-s", str(scan_directory), "python", str(runner)],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "first second"


def test_recursive_scanning_and_ignored_directories(tmp_path: Path) -> None:
    wheel = create_wheel(
        tmp_path / "wheels",
        distribution="recursive-demo",
        module="recursive_demo",
        value="recursive",
    )
    nested = tmp_path / "sub" / "nested"
    nested.mkdir(parents=True)
    (nested / "metadata.py").write_text(
        metadata_script(dependencies=[f"recursive-demo @ {wheel.resolve().as_uri()}"])
    )
    ignored = tmp_path / ".venv"
    ignored.mkdir()
    (ignored / "bad.py").write_text(
        metadata_script(dependencies=["definitely-does-not-exist-run-pep723"])
    )
    runner = tmp_path / "runner.py"
    runner.write_text("import recursive_demo\nprint(recursive_demo.VALUE)\n")

    without_recursive = run_wrapper(["python", str(runner)], cwd=tmp_path)
    assert without_recursive.returncode != 0

    recursive = run_wrapper(["--recursive", "python", str(runner)], cwd=tmp_path)
    assert recursive.returncode == 0, recursive.stderr
    assert recursive.stdout.strip() == "recursive"


def test_read_only_working_directory(tmp_path: Path) -> None:
    script = tmp_path / "main.py"
    script.write_text(metadata_script(body="print('read only works')"))
    tmp_path.chmod(0o555)
    try:
        result = run_wrapper(["python", "main.py"], cwd=tmp_path)
    finally:
        tmp_path.chmod(0o755)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "read only works"
    assert not list(tmp_path.glob("pep723_tmp_*"))


def test_temporary_project_is_cleaned_after_command_failure(tmp_path: Path) -> None:
    temporary_root = tmp_path / "temporary"
    working_directory = tmp_path / "working"
    temporary_root.mkdir()
    working_directory.mkdir()
    environment = os.environ.copy()
    environment["TMPDIR"] = str(temporary_root)

    result = run_wrapper(
        ["python", "-c", "raise SystemExit(7)"],
        cwd=working_directory,
        env=environment,
    )
    assert result.returncode == 7
    assert not list(temporary_root.glob("run_pep723-*"))


def test_unreadable_scan_file_is_reported(tmp_path: Path) -> None:
    script = tmp_path / "unreadable.py"
    script.write_text(metadata_script())
    script.chmod(0)
    if os.access(script, os.R_OK):
        script.chmod(0o644)
        pytest.skip("The current user can read mode-000 files")
    try:
        result = run_wrapper(["--scan", str(script), "python", "-c", "pass"])
    finally:
        script.chmod(0o644)
    assert result.returncode == 1
    assert "Could not read" in result.stderr


def test_filename_with_spaces(tmp_path: Path) -> None:
    script = tmp_path / "script with spaces.py"
    script.write_text(metadata_script(body="print('spaces work')"))
    result = run_wrapper(["python", str(script)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "spaces work"


def test_unsupported_uv_keys_warn(tmp_path: Path) -> None:
    script = tmp_path / "unsupported.py"
    script.write_text(
        metadata_script(
            extra_metadata='[tool.uv]\nexclude-newer = "2025-01-01T00:00:00Z"',
            body="print('ran')",
        )
    )
    result = run_wrapper(["python", str(script)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Ignoring unsupported tool.uv keys" in result.stderr
    assert "exclude-newer" in result.stderr


def test_static_tool_receives_dependency_paths(tmp_path: Path) -> None:
    wheel = create_wheel(
        tmp_path / "wheels",
        distribution="static-demo",
        module="static_demo",
        value="available",
    )
    (tmp_path / "metadata.py").write_text(
        metadata_script(dependencies=[f"static-demo @ {wheel.resolve().as_uri()}"])
    )
    tool = tmp_path / "path-checker"
    tool.write_text(
        "#!/bin/sh\n"
        "old_ifs=$IFS\n"
        "IFS=:\n"
        "for entry in $PYTHONPATH; do\n"
        '  if [ -f "$entry/static_demo.py" ]; then echo found; exit 0; fi\n'
        "done\n"
        "IFS=$old_ifs\n"
        "exit 1\n"
    )
    tool.chmod(0o755)
    result = run_wrapper([str(tool)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "found"


def test_standalone_copy_needs_no_sibling_files(tmp_path: Path) -> None:
    bin_directory = tmp_path / "bin"
    work_directory = tmp_path / "work"
    bin_directory.mkdir()
    work_directory.mkdir()
    installed = bin_directory / "run_pep723"
    shutil.copy2(SCRIPT_PATH, installed)
    installed.chmod(0o755)

    result = subprocess.run(
        [str(installed), "--no-scan", "python", "-c", "print('standalone')"],
        cwd=work_directory,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "standalone"
    assert list(bin_directory.iterdir()) == [installed]
    assert list(work_directory.iterdir()) == []


def test_help_does_not_require_uv_on_path() -> None:
    uv_path = shutil.which("uv")
    assert uv_path is not None
    uv_directory = str(Path(uv_path).parent.resolve())
    paths = [
        path
        for path in os.environ.get("PATH", "").split(os.pathsep)
        if str(Path(path).resolve()) != uv_directory
    ]
    environment = os.environ.copy()
    environment["PATH"] = os.pathsep.join(paths)
    result = run_wrapper(["--help"], env=environment)
    assert result.returncode == 0
    assert "Usage:" in result.stdout


def test_executable_has_no_inline_dependencies() -> None:
    lines = SCRIPT_PATH.read_text().splitlines()
    assert lines[0] == "#!/usr/bin/env python3"
    assert "# /// script" not in lines[:10]


def test_temporary_project_uses_builtin_toml_writer(
    tmp_path: Path, implementation: ModuleType
) -> None:
    import tomllib

    merged = implementation.MergedMetadata(
        dependencies=['demo[extra]>=1; python_version < "3.14"'],
        requires_python=[">=3.11"],
        sources={
            "demo.package": {
                "path": "/tmp/path with spaces/demo.whl",
                "editable": True,
            }
        },
        indexes=[
            {
                "name": "private",
                "url": "https://example.test/simple",
                "explicit": True,
            }
        ],
    )
    project = tmp_path / "pyproject.toml"
    implementation.write_project(project, merged)

    parsed = tomllib.loads(project.read_text())
    assert parsed["project"]["dependencies"] == merged.dependencies
    assert parsed["project"]["requires-python"] == ">=3.11"
    assert parsed["tool"]["uv"]["sources"] == merged.sources
    assert parsed["tool"]["uv"]["index"] == merged.indexes


def test_python_script_operand_parser(implementation: ModuleType) -> None:
    parser = implementation.python_script_operand
    assert parser(["script.py", "arg"]) == Path("script.py")
    assert parser(["-I", "-X", "dev", "--", "script.py"]) == Path("script.py")
    assert parser(["-c", "print('x')", "script.py"]) is None
    assert parser(["-m", "pytest", "script.py"]) is None
    assert parser(["-"]) is None


def test_metadata_parser_rebases_sources_and_indexes(
    tmp_path: Path, implementation: ModuleType
) -> None:
    script = tmp_path / "nested" / "metadata.py"
    script.parent.mkdir()
    script.write_text(
        metadata_script(
            dependencies=["demo"],
            extra_metadata=(
                "[tool.uv.sources]\n"
                'demo = { path = "../packages/demo.whl" }\n'
                "[[tool.uv.index]]\n"
                'name = "local"\n'
                'url = "../index"'
            ),
        )
    )
    candidate = implementation.Candidate(script.resolve(), str(script))
    parsed = implementation.parse_script_metadata(candidate)
    assert parsed is not None
    assert parsed.sources["demo"]["path"] == str(
        (tmp_path / "packages" / "demo.whl").resolve()
    )
    assert parsed.indexes[0]["url"] == (tmp_path / "index").resolve().as_uri()


def make_record(implementation: ModuleType, path: Path, **changes: Any) -> Any:
    values: dict[str, Any] = {
        "path": path,
        "display_path": str(path),
        "dependencies": [],
        "requires_python": None,
        "sources": {},
        "indexes": [],
        "unsupported_uv_keys": (),
    }
    values.update(changes)
    return implementation.ScriptMetadata(**values)


def test_merge_applies_only_executed_constraint(
    tmp_path: Path, implementation: ModuleType
) -> None:
    executed = (tmp_path / "executed.py").resolve()
    scanned = (tmp_path / "scanned.py").resolve()
    records = [
        make_record(
            implementation,
            executed,
            dependencies=["first"],
            requires_python=">=3.13",
        ),
        make_record(
            implementation,
            scanned,
            dependencies=["second", "first"],
            requires_python="<3.10",
        ),
    ]
    merged = implementation.merge_metadata(records, executed)
    assert merged.dependencies == ["first", "second"]
    assert merged.requires_python == [">=3.13"]


def test_merge_rejects_source_and_index_conflicts(
    tmp_path: Path, implementation: ModuleType
) -> None:
    first = (tmp_path / "first.py").resolve()
    second = (tmp_path / "second.py").resolve()
    records = [
        make_record(
            implementation,
            first,
            sources={"demo": {"path": "/first"}},
        ),
        make_record(
            implementation,
            second,
            sources={"demo": {"path": "/second"}},
        ),
    ]
    with pytest.raises(implementation.RunPep723Error, match="Conflicting source"):
        implementation.merge_metadata(records, None)

    index_records = [
        make_record(
            implementation,
            first,
            indexes=[{"name": "private", "url": "https://one.example/simple"}],
        ),
        make_record(
            implementation,
            second,
            indexes=[{"name": "private", "url": "https://two.example/simple"}],
        ),
    ]
    with pytest.raises(implementation.RunPep723Error, match="Conflicting index"):
        implementation.merge_metadata(index_records, None)


def test_malformed_and_duplicate_blocks_fail(
    tmp_path: Path, implementation: ModuleType
) -> None:
    malformed = tmp_path / "malformed.py"
    malformed.write_text("# /// script\n# dependencies = []\n")
    with pytest.raises(implementation.RunPep723Error, match="Unterminated"):
        implementation.extract_script_block(malformed)

    duplicate = tmp_path / "duplicate.py"
    duplicate.write_text(
        "# /// script\n# dependencies = []\n# ///\n"
        "# /// script\n# dependencies = []\n# ///\n"
    )
    with pytest.raises(implementation.RunPep723Error, match="Multiple"):
        implementation.extract_script_block(duplicate)

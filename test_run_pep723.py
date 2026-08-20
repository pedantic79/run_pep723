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


def raw_metadata_script(metadata: str) -> str:
    lines = ["# /// script"]
    lines.extend(f"# {line}" if line else "#" for line in metadata.splitlines())
    lines.append("# ///")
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


def test_parse_options_supports_all_wrapper_flags(implementation: ModuleType) -> None:
    options = implementation.parse_options(
        [
            "--with-verbose-uv",
            "--with",
            "first",
            "--with",
            "second",
            "--recursive",
            "--scan",
            "metadata.py",
            "--no-scan",
            "tool",
            "argument",
        ]
    )

    assert options.with_packages == ["first", "second"]
    assert options.scan_paths == ["metadata.py"]
    assert options.recursive is True
    assert options.no_scan is True
    assert options.verbose is True
    assert options.command == "tool"
    assert options.command_args == ["argument"]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--with"], "--with option requires an argument"),
        (["--scan"], "--scan option requires an argument"),
    ],
)
def test_parse_options_rejects_missing_option_values(
    arguments: list[str], message: str, implementation: ModuleType
) -> None:
    with pytest.raises(implementation.RunPep723Error, match=message):
        implementation.parse_options(arguments)


def test_missing_scan_path_warns_and_continues(tmp_path: Path) -> None:
    result = run_wrapper(
        ["--scan", "missing", "python", "-c", "print('continued')"],
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "continued"
    assert "Scan path 'missing' does not exist" in result.stderr


def test_nested_and_non_comment_metadata_lines_fail(
    tmp_path: Path, implementation: ModuleType
) -> None:
    nested = tmp_path / "nested.py"
    nested.write_text("# /// script\n# dependencies = []\n# /// script\n# ///\n")
    with pytest.raises(implementation.RunPep723Error, match="Nested"):
        implementation.extract_script_block(nested)

    uncommented = tmp_path / "uncommented.py"
    uncommented.write_text("# /// script\ndependencies = []\n# ///\n")
    with pytest.raises(implementation.RunPep723Error, match="not a comment"):
        implementation.extract_script_block(uncommented)


@pytest.mark.parametrize(
    ("metadata", "message"),
    [
        ("dependencies = [", "Invalid PEP 723 metadata"),
        ("", "string-list 'dependencies'"),
        ("dependencies = []\nrequires-python = 3", "must be a string"),
        ("dependencies = []\ntool = 1", "'tool' metadata"),
        ("dependencies = []\n[tool]\nuv = 1", "'tool.uv' metadata"),
        ("dependencies = []\n[tool.uv]\nsources = []", "'tool.uv.sources'"),
        ("dependencies = []\n[tool.uv]\nindex = {}", "'tool.uv.index'"),
    ],
)
def test_metadata_parser_rejects_invalid_shapes(
    tmp_path: Path,
    implementation: ModuleType,
    metadata: str,
    message: str,
) -> None:
    script = tmp_path / "invalid.py"
    script.write_text(raw_metadata_script(metadata))
    candidate = implementation.Candidate(script, str(script))

    with pytest.raises(implementation.RunPep723Error, match=message):
        implementation.parse_script_metadata(candidate)


def test_merge_validates_indexes_and_deduplicates_identical_ones(
    tmp_path: Path, implementation: ModuleType
) -> None:
    first = (tmp_path / "first.py").resolve()
    second = (tmp_path / "second.py").resolve()

    invalid_name = make_record(
        implementation,
        first,
        indexes=[{"name": 1, "url": "https://example.test/simple"}],
    )
    with pytest.raises(implementation.RunPep723Error, match="Index name"):
        implementation.merge_metadata([invalid_name], None)

    missing_url = make_record(
        implementation,
        first,
        indexes=[{"name": "private"}],
    )
    with pytest.raises(implementation.RunPep723Error, match="string URL"):
        implementation.merge_metadata([missing_url], None)

    first_default = {"name": "first", "url": "https://one.test", "default": True}
    second_default = {"name": "second", "url": "https://two.test", "default": True}
    default_records = [
        make_record(implementation, first, indexes=[first_default]),
        make_record(implementation, second, indexes=[second_default]),
    ]
    with pytest.raises(implementation.RunPep723Error, match="Multiple default"):
        implementation.merge_metadata(default_records, None)

    shared_index = {"url": "https://shared.test/simple"}
    duplicate_records = [
        make_record(implementation, first, indexes=[shared_index]),
        make_record(implementation, second, indexes=[shared_index.copy()]),
    ]
    merged = implementation.merge_metadata(duplicate_records, None)
    assert merged.indexes == [shared_index]


def test_toml_writer_handles_scalars_and_rejects_unsupported_values(
    implementation: ModuleType,
) -> None:
    assert implementation.toml_string("control:\x01") == '"control:\\u0001"'
    assert implementation.toml_value(3) == "3"
    assert implementation.toml_value(1.5) == "1.5"
    assert implementation.toml_value(implementation.date(2026, 8, 19)) == "2026-08-19"

    with pytest.raises(implementation.RunPep723Error, match="keys must be strings"):
        implementation.toml_value({1: "value"})
    with pytest.raises(implementation.RunPep723Error, match="Cannot write value"):
        implementation.toml_value(object())


def test_dependency_paths_filters_and_deduplicates_entries(
    tmp_path: Path, implementation: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    ordinary = tmp_path / "ordinary"
    site_packages = tmp_path / "lib" / "site-packages"
    dist_packages = tmp_path / "lib" / "dist-packages"
    ordinary.mkdir()
    site_packages.mkdir(parents=True)
    dist_packages.mkdir()
    monkeypatch.setattr(
        implementation.sys,
        "path",
        ["", str(ordinary), str(site_packages), str(site_packages), str(dist_packages)],
    )

    assert implementation.dependency_paths().split(os.pathsep) == [
        str(site_packages.resolve()),
        str(dist_packages.resolve()),
    ]


def test_internal_launcher_reports_missing_command(
    implementation: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert implementation.internal_launch([]) == 2
    assert "received no command" in capsys.readouterr().err


def test_internal_launcher_handles_script_and_python_failures(
    tmp_path: Path,
    implementation: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = tmp_path / "script.py"
    script.write_text("pass\n")
    monkeypatch.setenv("PYTHONPATH", "/inherited")
    monkeypatch.setenv(implementation.INTERNAL_ENV, "1")
    calls: list[tuple[str, list[str], dict[str, str]]] = []

    def permission_denied(
        command: str, arguments: list[str], environment: dict[str, str]
    ) -> Any:
        calls.append((command, arguments, environment))
        raise PermissionError

    monkeypatch.setattr(implementation.os, "execvpe", permission_denied)
    assert implementation.internal_launch([str(script), "argument"]) == 126
    command, arguments, environment = calls.pop()
    assert command == implementation.sys.executable
    assert arguments == [implementation.sys.executable, str(script), "argument"]
    assert "PYTHONPATH" not in environment
    assert implementation.INTERNAL_ENV not in environment
    assert "not executable" in capsys.readouterr().err

    def not_found(
        command: str, arguments: list[str], environment: dict[str, str]
    ) -> Any:
        calls.append((command, arguments, environment))
        raise FileNotFoundError

    monkeypatch.setattr(implementation.os, "execvpe", not_found)
    assert implementation.internal_launch(["python", "-c", "pass"]) == 127
    command, arguments, environment = calls.pop()
    assert command == "python"
    assert arguments == ["python", "-c", "pass"]
    assert "PYTHONPATH" not in environment
    assert "not found" in capsys.readouterr().err


@pytest.mark.parametrize(("paths", "expected"), [("/deps", "/deps"), ("", None)])
def test_internal_launcher_configures_non_python_dependency_paths(
    implementation: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    paths: str,
    expected: str | None,
) -> None:
    class ExecAttempt(Exception):
        pass

    captured_environment: dict[str, str] = {}

    def stop_exec(
        _command: str, _arguments: list[str], environment: dict[str, str]
    ) -> Any:
        captured_environment.update(environment)
        raise ExecAttempt

    monkeypatch.setenv("PYTHONPATH", "/inherited")
    monkeypatch.setattr(implementation, "dependency_paths", lambda: paths)
    monkeypatch.setattr(implementation.os, "execvpe", stop_exec)

    with pytest.raises(ExecAttempt):
        implementation.internal_launch(["tool"])

    assert captured_environment.get("PYTHONPATH") == expected


def test_main_dispatches_internal_launcher(
    implementation: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(implementation.INTERNAL_ENV, "1")
    monkeypatch.setattr(
        implementation, "internal_launch", lambda arguments: 40 + len(arguments)
    )

    assert implementation.main([implementation.INTERNAL_FLAG, "tool", "arg"]) == 42


def test_verbose_execution_modes(tmp_path: Path) -> None:
    script = tmp_path / "verbose.py"
    script.write_text(metadata_script(body="print('verbose script')"))

    native = run_wrapper(["--with-verbose-uv", "--no-scan", str(script)], cwd=tmp_path)
    assert native.returncode == 0, native.stderr
    assert "Scanning is disabled." in native.stdout
    assert "Running:" in native.stdout
    assert "verbose script" in native.stdout

    no_scan = run_wrapper(
        [
            "--with-verbose-uv",
            "--no-scan",
            "python",
            "-c",
            "print('verbose command')",
        ],
        cwd=tmp_path,
    )
    assert no_scan.returncode == 0, no_scan.stderr
    assert "Scanning is disabled." in no_scan.stdout
    assert "Running:" in no_scan.stdout
    assert "verbose command" in no_scan.stdout

    merged = run_wrapper(["--with-verbose-uv", str(script)], cwd=tmp_path)
    assert merged.returncode == 0, merged.stderr
    assert "Found Python scripts with PEP 723 metadata:" in merged.stdout
    assert "Running:" in merged.stdout

    empty = tmp_path / "empty"
    empty.mkdir()
    no_metadata = run_wrapper(["--with-verbose-uv", "python", "-c", "pass"], cwd=empty)
    assert no_metadata.returncode == 0, no_metadata.stderr
    assert "No Python scripts with PEP 723 metadata found." in no_metadata.stdout

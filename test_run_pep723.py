# /// script
# dependencies = [
#   "pytest",
# ]
# ///
import os
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional
import pytest

SCRIPT_PATH: Path = Path(__file__).parent / "run_pep723"


def run_script(
    args: List[str], cwd: Optional[Path] = None
) -> subprocess.CompletedProcess[str]:
    res: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", str(SCRIPT_PATH)] + args, cwd=cwd, capture_output=True, text=True
    )
    return res


def test_help() -> None:
    res: subprocess.CompletedProcess[str] = run_script(["-h"])
    assert res.returncode == 0
    assert "Usage:" in res.stdout
    assert "--with" in res.stdout


def test_run_simple_command() -> None:
    res: subprocess.CompletedProcess[str] = run_script(
        ["python", "-c", "print('hello')"]
    )
    assert res.returncode == 0
    assert res.stdout.strip() == "hello"


def test_run_pep723_script() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        # Create a script with pep723 metadata requiring 'rich'
        script: Path = tmp_path / "dummy.py"
        script.write_text(
            "# /// script\n"
            "# dependencies = ['rich']\n"
            "# ///\n"
            "import rich\n"
            "print('loaded rich')\n"
        )

        # Run run_pep723 inside that directory pointing to the script
        # Since it runs in tmpdir, it will scan for pep723 files in tmpdir.
        res: subprocess.CompletedProcess[str] = run_script(
            ["python", "dummy.py"], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "loaded rich" in res.stdout

        # Verify no local .venv was created
        assert not (tmp_path / ".venv").exists()


def test_run_pep723_script_with_whitespace() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        # Create a script with pep723 metadata requiring 'rich' and having whitespace in the block header
        script: Path = tmp_path / "dummy.py"
        script.write_text(
            "  #   ///   script  \n"
            "# dependencies = ['rich']\n"
            "# ///\n"
            "import rich\n"
            "print('loaded rich with whitespace')\n"
        )

        res: subprocess.CompletedProcess[str] = run_script(
            ["python", "dummy.py"], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "loaded rich with whitespace" in res.stdout

        # Verify no local .venv was created
        assert not (tmp_path / ".venv").exists()


def test_run_in_pyproject_dir() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        # Create pyproject.toml
        (tmp_path / "pyproject.toml").write_text(
            "[project]\nname = 'test'\nversion = '0.1.0'\n"
        )

        res: subprocess.CompletedProcess[str] = run_script(
            ["python", "-c", "print('inside project')"], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "inside project" in res.stdout


def test_run_does_not_mutate_existing_venv() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        # Create an empty .venv folder
        venv_dir: Path = tmp_path / ".venv"
        venv_dir.mkdir()

        # Create a script with pep723 metadata requiring 'rich'
        script: Path = tmp_path / "dummy.py"
        script.write_text(
            "# /// script\n"
            "# dependencies = ['rich']\n"
            "# ///\n"
            "import rich\n"
            "print('loaded rich')\n"
        )

        res: subprocess.CompletedProcess[str] = run_script(["dummy.py"], cwd=tmp_path)
        assert res.returncode == 0
        assert "loaded rich" in res.stdout

        # Verify .venv is still empty (no bin, lib, etc. created by us)
        # Note: a normal venv would have bin/lib directories.
        # Since we only created a blank directory, it should remain empty.
        contents: List[Path] = list(venv_dir.iterdir())
        assert len(contents) == 0


def test_uv_not_in_path() -> None:
    import shutil

    uv_path: Optional[str] = shutil.which("uv")
    assert uv_path is not None
    uv_dir: str = os.path.dirname(uv_path)

    # Construct a new PATH excluding the uv directory
    current_path: str = os.environ.get("PATH", "")
    paths: List[str] = current_path.split(os.pathsep)
    new_paths: List[str] = [
        p for p in paths if os.path.normpath(p) != os.path.normpath(uv_dir)
    ]
    new_path: str = os.pathsep.join(new_paths)

    # Run the script with the modified PATH
    env: dict[str, str] = os.environ.copy()
    env["PATH"] = new_path

    res: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", str(SCRIPT_PATH), "python", "-c", "print('hello')"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert res.returncode == 1
    assert "Error: 'uv' is not installed or not in PATH." in res.stderr


def test_array_contains() -> None:
    cmd: str = (
        "source ./run_pep723 && "
        "arr=('a' 'b' 'c') && "
        "array_contains 'b' \"${arr[@]}\" && "
        "! array_contains 'd' \"${arr[@]}\""
    )
    res: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", "-c", cmd], capture_output=True, text=True
    )
    assert res.returncode == 0


def test_get_absolute_path_normalization() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir).resolve()
        dummy_file: Path = tmp_path / "dummy.py"
        dummy_file.write_text("print('hello')")

        # Test that various relative/absolute notations resolve to the same path
        cmd: str = (
            f"source ./run_pep723 && "
            f"cd {tmp_path} && "
            f"get_absolute_path 'dummy.py' && "
            f"get_absolute_path './dummy.py' && "
            f"get_absolute_path '{tmp_path}/dummy.py'"
        )
        res: subprocess.CompletedProcess[str] = subprocess.run(
            ["bash", "-c", cmd], capture_output=True, text=True
        )
        assert res.returncode == 0
        lines: List[str] = res.stdout.strip().split("\n")
        assert len(lines) == 3
        assert lines[0] == lines[1] == lines[2]
        assert Path(lines[0]) == dummy_file


def test_no_scan() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        script: Path = tmp_path / "dummy.py"
        script.write_text(
            "# /// script\n"
            "# dependencies = ['rich']\n"
            "# ///\n"
            "import rich\n"
            "print('loaded rich')\n"
        )

        # Run with --no-scan (should fail since 'rich' is not installed without scanning)
        res: subprocess.CompletedProcess[str] = run_script(
            ["--no-scan", "python", "dummy.py"], cwd=tmp_path
        )
        assert res.returncode != 0
        assert "ModuleNotFoundError" in res.stderr or "ImportError" in res.stderr


def test_scan_specific_file() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        (tmp_path / "dummy1.py").write_text(
            "# /// script\n# dependencies = ['rich']\n# ///\nimport rich\n"
        )
        (tmp_path / "dummy2.py").write_text(
            "# /// script\n# dependencies = ['requests']\n# ///\nimport requests\n"
        )
        runner: Path = tmp_path / "runner.py"
        runner.write_text(
            "import rich\n"
            "print('loaded rich')\n"
            "import requests\n"
            "print('loaded requests')\n"
        )

        # Run scanning only dummy1.py: rich should be loaded, requests should fail
        res: subprocess.CompletedProcess[str] = run_script(
            ["--scan", "dummy1.py", "python", "runner.py"], cwd=tmp_path
        )
        assert "loaded rich" in res.stdout
        assert "ModuleNotFoundError" in res.stderr or "ImportError" in res.stderr
        assert res.returncode != 0


def test_scan_specific_dir() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        sub: Path = tmp_path / "subdir"
        sub.mkdir()
        (sub / "dummy.py").write_text(
            "# /// script\n# dependencies = ['rich']\n# ///\n"
        )
        runner: Path = tmp_path / "runner.py"
        runner.write_text("import rich\nprint('loaded rich')\n")

        # Run with --scan subdir (should succeed)
        res: subprocess.CompletedProcess[str] = run_script(
            ["--scan", "subdir", "python", "runner.py"], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "loaded rich" in res.stdout

        # Run without --scan subdir (should fail because subdir is not scanned by default)
        res_fail: subprocess.CompletedProcess[str] = run_script(
            ["python", "runner.py"], cwd=tmp_path
        )
        assert res_fail.returncode != 0
        assert (
            "ModuleNotFoundError" in res_fail.stderr or "ImportError" in res_fail.stderr
        )


def test_scan_multiple_paths() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        sub: Path = tmp_path / "subdir"
        sub.mkdir()
        (tmp_path / "dummy1.py").write_text(
            "# /// script\n# dependencies = ['rich']\n# ///\n"
        )
        (sub / "dummy2.py").write_text(
            "# /// script\n# dependencies = ['requests']\n# ///\n"
        )
        runner: Path = tmp_path / "runner.py"
        runner.write_text("import rich\nimport requests\nprint('loaded both')\n")

        # Run with multiple --scan options
        res: subprocess.CompletedProcess[str] = run_script(
            ["-s", "dummy1.py", "-s", "subdir", "python", "runner.py"], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "loaded both" in res.stdout


def test_recursive_scanning() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        sub: Path = tmp_path / "subdir"
        sub.mkdir()
        nested: Path = sub / "nested"
        nested.mkdir()

        # Create a nested script with pep723 metadata requiring 'rich'
        (nested / "dummy.py").write_text(
            "# /// script\n# dependencies = ['rich']\n# ///\n"
        )

        runner: Path = tmp_path / "runner.py"
        runner.write_text("import rich\nprint('loaded rich recursively')\n")

        # Run without recursive flag (should fail because nested is not scanned)
        res_fail: subprocess.CompletedProcess[str] = run_script(
            ["python", "runner.py"], cwd=tmp_path
        )
        assert res_fail.returncode != 0
        assert (
            "ModuleNotFoundError" in res_fail.stderr or "ImportError" in res_fail.stderr
        )

        # Run with --recursive flag (should succeed)
        res_success1: subprocess.CompletedProcess[str] = run_script(
            ["--recursive", "python", "runner.py"], cwd=tmp_path
        )
        assert res_success1.returncode == 0
        assert "loaded rich recursively" in res_success1.stdout

        # Run with -R flag (should succeed)
        res_success2: subprocess.CompletedProcess[str] = run_script(
            ["-R", "python", "runner.py"], cwd=tmp_path
        )
        assert res_success2.returncode == 0
        assert "loaded rich recursively" in res_success2.stdout


def test_recursive_scanning_excludes_ignored_directories() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)

        # Create ignored directories and put PEP 723 files there
        for ignored_name in [
            ".git",
            ".venv",
            ".tox",
            ".mypy_cache",
            ".ruff_cache",
            ".pytest_cache",
            "__pycache__",
            "build",
            "dist",
        ]:
            ignored_dir: Path = tmp_path / ignored_name
            ignored_dir.mkdir(exist_ok=True)
            (ignored_dir / "dummy.py").write_text(
                "# /// script\n# dependencies = ['rich']\n# ///\n"
            )

        runner: Path = tmp_path / "runner.py"
        runner.write_text("import rich\nprint('loaded rich from ignored')\n")

        # Run with recursive flag (should fail because ignored directories are pruned/ignored)
        res: subprocess.CompletedProcess[str] = run_script(
            ["--recursive", "python", "runner.py"], cwd=tmp_path
        )
        assert res.returncode != 0
        assert "ModuleNotFoundError" in res.stderr or "ImportError" in res.stderr


def test_auto_scan_target_script() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        # Create a target script that has pep723 metadata requiring 'rich'
        script: Path = tmp_path / "dummy.py"
        script.write_text(
            "# /// script\n"
            "# dependencies = ['rich']\n"
            "# ///\n"
            "import rich\n"
            "print('loaded rich in target')\n"
        )

        # Run with --no-scan (should succeed but verbose output says scanning is disabled)
        res_noscan: subprocess.CompletedProcess[str] = run_script(
            ["--no-scan", "--with-verbose-uv", str(script)], cwd=tmp_path
        )
        assert res_noscan.returncode == 0
        assert "Scanning is disabled." in res_noscan.stdout
        assert "loaded rich in target" in res_noscan.stdout

        # Run normally (should succeed and verbose output shows it scanned the target script)
        res: subprocess.CompletedProcess[str] = run_script(
            ["--with-verbose-uv", str(script)], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "Found Python scripts with PEP 723 metadata:" in res.stdout
        assert "dummy.py" in res.stdout
        assert "loaded rich in target" in res.stdout


def test_auto_scan_command_args() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        # Create a python script passed as argument with pep723 metadata requiring 'rich'
        script: Path = tmp_path / "arg_script.py"
        script.write_text(
            "# /// script\n"
            "# dependencies = ['rich']\n"
            "# ///\n"
            "import rich\n"
            "print('loaded rich in arg')\n"
        )

        # Run python with arg_script.py as argument and --no-scan (should fail because python needs the dependency)
        res_noscan: subprocess.CompletedProcess[str] = run_script(
            ["--no-scan", "python", str(script)], cwd=tmp_path
        )
        assert res_noscan.returncode != 0
        assert (
            "ModuleNotFoundError" in res_noscan.stderr
            or "ImportError" in res_noscan.stderr
        )

        # Run normally with --with-verbose-uv (should succeed because arg_script.py is auto-scanned, and show verbose info)
        res: subprocess.CompletedProcess[str] = run_script(
            ["--with-verbose-uv", "python", str(script)], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "Found Python scripts with PEP 723 metadata:" in res.stdout
        assert "arg_script.py" in res.stdout
        assert "loaded rich in arg" in res.stdout


def test_no_pep723_files_in_directory() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path: Path = Path(tmpdir)
        # Create a python script with NO pep723 metadata
        script: Path = tmp_path / "dummy.py"
        script.write_text("print('no metadata')\n")

        # Run run_pep723 inside that directory pointing to the script
        # Since it runs in tmpdir, it will scan for pep723 files in tmpdir.
        # It should succeed without any issues even though grep will return 1 (no files match).
        res: subprocess.CompletedProcess[str] = run_script(
            ["python", "dummy.py"], cwd=tmp_path
        )
        assert res.returncode == 0
        assert "no metadata" in res.stdout

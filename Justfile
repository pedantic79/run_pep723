default: test lint typecheck

# Run the pytest test suite
test:
    ./run_pep723 --with pytest pytest test_run_pep723.py

# Lint the run_pep723 bash script
lint:
    shellcheck ./run_pep723

# Verify Python type safety in the test suite
typecheck:
    uv venv --quiet .tmp_venv
    uv pip install --quiet --python .tmp_venv pytest
    ty check --python .tmp_venv test_run_pep723.py
    rm -rf .tmp_venv

# Clean up temporary directories and cache files
clean:
    rm -rf .pytest_cache .tmp_venv .mypy_cache .ruff_cache
    find . -type d -name "__pycache__" -exec rm -rf {} +
    find . -type f -name "*.py[cod]" -delete


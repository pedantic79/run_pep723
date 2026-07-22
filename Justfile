default: test lint typecheck

# Run the pytest suite under the wrapper's minimum Python version
test:
    uv run --isolated --python ">=3.11" --with-requirements test_run_pep723.py pytest test_run_pep723.py

# Lint and verify formatting for the Python implementation and tests
lint:
    uv run --isolated --with ruff ruff check run_pep723 test_run_pep723.py
    uv run --isolated --with ruff ruff format --check run_pep723 test_run_pep723.py

# Verify Python type safety
typecheck:
    ./run_pep723 --with ty ty check run_pep723 test_run_pep723.py

# Clean local test and tool caches
clean:
    rm -rf .pytest_cache .mypy_cache .ruff_cache .tmp_venv
    find . -type d -name "__pycache__" -exec rm -rf {} +
    find . -type f -name "*.py[cod]" -delete

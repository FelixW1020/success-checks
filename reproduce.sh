#!/bin/bash
# Rebuild and check everything that costs nothing.
#   ./reproduce.sh --free   write the task lists and Harbor folders, verify every folder, run the unit tests
# Takes about 10 minutes on a laptop. Needs Python 3.9+ and, for the tests, pytest (`python3 -m pip install pytest`) or uv.
# The paid steps (the base model's eval on River, then training) are run by hand for now: see README.md.
set -euo pipefail
cd "$(dirname "$0")"
python3 build.py
python3 verify_local.py curriculum/eval curriculum/training curriculum/transfer-reworded curriculum/transfer-novel \
  curriculum/test curriculum/test-reworded curriculum/test-novel
if python3 -c "import pytest" 2>/dev/null; then python3 -m pytest -q tests/
elif command -v uv >/dev/null 2>&1; then uv run --quiet --no-project --with pytest python -m pytest -q tests/  # borrow a pytest through uv
else echo "The lists and folders are built and verified. The unit tests need pytest: python3 -m pip install pytest" >&2; exit 1; fi
echo "Free steps passed."

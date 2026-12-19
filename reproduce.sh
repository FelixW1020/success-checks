#!/bin/bash
# Rebuild and check everything that costs nothing.
#   ./reproduce.sh --free   write the task lists and Harbor folders, verify every folder, run the unit tests
# Needs Python 3.9+ and, for the tests, pytest (`pip install -r requirements.txt`) or uv.
# The paid steps (the base model's eval on River, then training) are run by hand for now: see README.md.
set -euo pipefail
cd "$(dirname "$0")"
python3 build.py
python3 verify_local.py curriculum/eval curriculum/training curriculum/transfer-reworded curriculum/transfer-novel \
  curriculum/test curriculum/test-reworded curriculum/test-novel
if python3 -c "import pytest" 2>/dev/null; then python3 -m pytest -q tests/
else uv run --quiet --no-project --with pytest python -m pytest -q tests/; fi  # no pytest for python3: borrow one through uv
echo "Free steps passed."

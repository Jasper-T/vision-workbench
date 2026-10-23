#!/usr/bin/env bash
# Replace the pinned upstream dependency with an editable sibling checkout.
set -euo pipefail
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dsetkit_repo="${1:-$project_root/../dsetkit}"
python_bin="${VISION_WORKBENCH_PYTHON:-$project_root/.venv/bin/python}"
if [[ ! -f "$dsetkit_repo/src/dsetkit/partitions.py" || ! -f "$dsetkit_repo/src/dsetkit/discovery.py" || ! -f "$dsetkit_repo/src/dsetkit/inventory.py" ]]; then
  echo "The dsetkit checkout must contain the collection, layout and inventory APIs." >&2
  exit 1
fi
uv pip install --python "$python_bin" --no-deps --editable "$dsetkit_repo"
"$python_bin" -c 'import dsetkit; from dsetkit import inventory, partitions, open_dataset, discover_parts; print("Using dsetkit:", dsetkit.__file__)'

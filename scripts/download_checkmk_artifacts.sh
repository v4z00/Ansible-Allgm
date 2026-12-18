#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec "${CONTROLLER_PYTHON:-python3}" scripts/checkmk_artifacts.py "$@"

#!/bin/bash
# ============================================
# CCR3 - Chinese Chess Robot Setup
# ============================================

set -e

echo "========================================"
echo "  CCR3 - Chinese Chess Robot Setup"
echo "========================================"

python3 --version || { echo "Python 3 is required!"; exit 1; }

python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

if command -v git-lfs >/dev/null 2>&1; then
    git lfs pull || true
fi

if [ ! -f "pikafish" ] && [ ! -f "pikafish.exe" ]; then
    echo "Note: Download Pikafish binary from https://github.com/official-pikafish/Pikafish"
    echo "Place pikafish / pikafish.exe + pikafish.nnue at the repository root."
fi

echo "Setup complete! Run: ./scripts/run.sh --mode play"

#!/bin/bash
# ============================================
# CCR3 - Chinese Chess Robot
# Run Script - Khoi chay he thong
# ============================================

set -e

echo "========================================"
echo "  CCR3 - Chinese Chess Robot"
echo "  Starting system..."
echo "========================================"

if [ -d ".venv" ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
else
    echo "Virtual environment not found. Run ./scripts/setup.sh first!"
    exit 1
fi

python3 -m software.game_manager.main "$@"

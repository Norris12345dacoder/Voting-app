#!/usr/bin/env bash
set -euo pipefail

ANCHOR_NAME="voting_app"

echo "Removing PF rules for ${ANCHOR_NAME} (requires sudo)..."
sudo pfctl -a "${ANCHOR_NAME}" -F all

echo "Done. Local redirect from 5000 to 5001 is removed."

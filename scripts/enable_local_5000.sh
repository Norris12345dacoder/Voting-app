#!/usr/bin/env bash
set -euo pipefail

ANCHOR_NAME="voting_app"
ANCHOR_FILE="/etc/pf.anchors/${ANCHOR_NAME}"
RULE="rdr pass on lo0 inet proto tcp from any to 127.0.0.1 port 5000 -> 127.0.0.1 port 5001"

if ! command -v pfctl >/dev/null 2>&1; then
  echo "pfctl not found on this system."
  exit 1
fi

echo "Writing PF rule to ${ANCHOR_FILE} (requires sudo)..."
echo "${RULE}" | sudo tee "${ANCHOR_FILE}" >/dev/null

echo "Loading PF anchor ${ANCHOR_NAME} (requires sudo)..."
sudo pfctl -a "${ANCHOR_NAME}" -f "${ANCHOR_FILE}"

if ! sudo pfctl -s info | grep -q "Status: Enabled"; then
  echo "Enabling packet filter (requires sudo)..."
  sudo pfctl -e
fi

echo "Done. Requests to http://127.0.0.1:5000 will be redirected to 127.0.0.1:5001."

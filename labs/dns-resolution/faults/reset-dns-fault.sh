#!/bin/sh
# REPAIR helper (instructor/debug use): puts the correct DNS server back.
# This is NOT the student "Reset Lab" button. That one returns the lab to its
# broken starting state and is done by inject-dns-fault.sh.
set -e
cd "$(dirname "$0")/.."

RESOLV="${DNE_RESOLV_FILE:-$(pwd)/.runtime/resolv.conf}"
mkdir -p "$(dirname "$RESOLV")"
echo "nameserver 10.10.2.53" > "$RESOLV"
export DNE_RESOLV_FILE="$RESOLV"

docker compose up -d --force-recreate client

echo "DNS configuration restored."
echo "Client DNS server is now 10.10.2.53"

#!/bin/sh
# Put the DNS lab into its original broken state: the client points at a dead DNS server.
# Used by the Scenario Manager for "reset"; can also be run by hand from anywhere.
# The resolver file lives under .runtime/ (or $DNE_RESOLV_FILE), never in tracked files.
set -e
cd "$(dirname "$0")/.."

RESOLV="${DNE_RESOLV_FILE:-$(pwd)/.runtime/resolv.conf}"
mkdir -p "$(dirname "$RESOLV")"
echo "nameserver 10.10.2.99" > "$RESOLV"
export DNE_RESOLV_FILE="$RESOLV"

docker compose up -d --force-recreate client

echo "DNS fault injected."
echo "Client DNS server is now 10.10.2.99"

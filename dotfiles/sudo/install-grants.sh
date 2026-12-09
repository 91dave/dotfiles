#!/bin/bash
# Run with sudo. Copies the helpers root-owned rather than symlinking, so an agent editing the repo cannot change what runs as root.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Run with sudo: sudo $0 [--uninstall]" >&2; exit 1; }
USER_NAME=${SUDO_USER:?run through sudo so the invoking user is known}
SOURCE_DIR="$(cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")" && pwd)"
SUDOERS=/etc/sudoers.d/claude-grants

if [[ ${1:-} == --uninstall ]]; then
    rm -f /usr/local/sbin/claude-grant /usr/local/sbin/claude-grant-revoke "$SUDOERS"
    rm -rf /etc/claude-grants
    echo "Removed claude-grant helpers, sudoers rule and grants"
    exit 0
fi

install -o root -g root -m 0755 "$SOURCE_DIR/claude-grant" /usr/local/sbin/claude-grant
install -o root -g root -m 0755 "$SOURCE_DIR/claude-grant-revoke" /usr/local/sbin/claude-grant-revoke
install -d -o root -g root -m 0755 /etc/claude-grants

staging=$(mktemp)
trap 'rm -f "$staging"' EXIT
cat >"$staging" <<EOF
Defaults!/usr/local/sbin/claude-grant timestamp_timeout=0
$USER_NAME ALL=(root) NOPASSWD: /usr/local/sbin/claude-grant-revoke
EOF
visudo -cqf "$staging"
install -o root -g root -m 0440 "$staging" "$SUDOERS"

echo "Installed /usr/local/sbin/claude-grant (password every time), /usr/local/sbin/claude-grant-revoke (no password), /etc/claude-grants and $SUDOERS"

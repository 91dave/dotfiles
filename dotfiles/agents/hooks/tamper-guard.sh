#!/usr/bin/env bash
command -v jq >/dev/null 2>&1 || exit 0

SELF_DIR="$(cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")" && pwd)"
DOTFILES_ROOT="$(cd "$SELF_DIR/../../.." && pwd)"
source "$SELF_DIR/grants.sh"

TARGET=$(jq -r '.tool_input.file_path // .tool_input.notebook_path // empty' 2>/dev/null)
[[ -z $TARGET ]] && exit 0

is_protected_path "$DOTFILES_ROOT" "$TARGET" || exit 0
grants_dir_trusted "$GRANTS_DIR" && hooks_grant_active "$GRANTS_DIR" && exit 0

echo "REJECTED: $TARGET is protected: hook scripts, the grant tooling (bin/grant, dotfiles/sudo) and tmux.conf can only be changed by an agent while the user has granted hook edits. Do not try another route to change it. Ask the user to run 'grant hooks' (lasts until the next git commit) or 'grant hooks always', then retry." >&2
exit 2

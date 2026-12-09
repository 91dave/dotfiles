#!/bin/bash

set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SELF_DIR/../../.." && pwd)"
SUT="$SELF_DIR/tamper-guard.sh"

source "$SELF_DIR/grants.sh"

PASS=0
FAIL=0

guard() {  # guard <tool> <path>
    local key=file_path
    [[ $1 == NotebookEdit ]] && key=notebook_path
    jq -n --arg t "$1" --arg k "$key" --arg p "$2" '{tool_name: $t, tool_input: {($k): $p}}' | bash "$SUT" 2>&1
    echo "exit=$?"
}

expect() {  # expect <name> <needle> <tool> <path>
    local actual
    actual=$(guard "$3" "$4")
    if [[ "$actual" == *"$2"* ]]; then
        PASS=$((PASS + 1))
        printf '  ok   %s\n' "$1"
    else
        FAIL=$((FAIL + 1))
        printf '  FAIL %s\n       %q not found in: %q\n' "$1" "$2" "$actual"
    fi
}

DENIED="protected"

if grants_dir_trusted "$GRANTS_DIR" && hooks_grant_active "$GRANTS_DIR"; then
    echo "  (a hooks grant is active, so denial cases are skipped)"
else
    echo "protected files"
    expect "edit hook script" "$DENIED" Edit "$REPO_ROOT/dotfiles/agents/hooks/command-guard.sh"
    expect "write new hook" "$DENIED" Write "$REPO_ROOT/dotfiles/agents/hooks/new-guard.sh"
    expect "edit root helper source" "$DENIED" MultiEdit "$REPO_ROOT/dotfiles/sudo/claude-grant"
    expect "edit grant CLI" "$DENIED" Edit "$REPO_ROOT/dotfiles/bin/grant"
    expect "edit tmux.conf" "$DENIED" Edit "$REPO_ROOT/dotfiles/tmux.conf"
    expect "notebook in hooks dir" "$DENIED" NotebookEdit "$REPO_ROOT/dotfiles/agents/hooks/x.ipynb"
    if [[ -L $HOME/.tmux.conf ]]; then
        expect "edit tmux.conf through home symlink" "$DENIED" Edit "$HOME/.tmux.conf"
    fi
fi

echo "unprotected files"
expect "edit other bin script" "exit=0" Edit "$REPO_ROOT/dotfiles/bin/winbrowser"
expect "edit settings.json" "exit=0" Edit "$REPO_ROOT/dotfiles/claude/settings.json"
expect "edit project file" "exit=0" Write "/home/x/project/src/app.py"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[[ $FAIL -eq 0 ]]

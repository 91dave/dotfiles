#!/bin/bash

set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SELF_DIR/../../.." && pwd)"
GRANT="$REPO_ROOT/dotfiles/sudo/claude-grant"
REVOKE="$REPO_ROOT/dotfiles/sudo/claude-grant-revoke"

source "$SELF_DIR/grants.sh"

PASS=0
FAIL=0

check() {  # check <name> <command...>
    local name=$1
    shift
    if "$@"; then
        PASS=$((PASS + 1))
        printf '  ok   %s\n' "$name"
    else
        FAIL=$((FAIL + 1))
        printf '  FAIL %s\n' "$name"
    fi
}

refute() { ! "$@"; }

fresh_dir() {
    DIR=$(mktemp -d)
    export CLAUDE_GRANTS_DIR=$DIR
}

grant() { "$GRANT" "$@" >/dev/null; }

fake_revoke() { CLAUDE_GRANTS_DIR=$DIR "$REVOKE" "$@"; }

failing_revoke() { return 1; }

decision() { push_grant_decision "$DIR" "$1" "${@:2}"; }

echo "keys"
check "global key is literal" [ "$(grant_key global)" = global ]
check "repo key is sha256 hex" eval '[[ $(grant_key /home/x/repo) =~ ^[0-9a-f]{64}$ ]]'
fresh_dir
grant push /home/x/repo once
check "root helper writes the key the gate computes" [ -f "$DIR/push-$(grant_key /home/x/repo).once" ]

echo "push decisions"
fresh_dir
check "no grant asks" refute decision /home/x/repo fake_revoke

fresh_dir
grant push /home/x/repo always
check "repo always allows" decision /home/x/repo fake_revoke
check "repo always survives use" [ -f "$DIR/push-$(grant_key /home/x/repo).always" ]
check "repo grant does not cover another repo" refute decision /home/x/other fake_revoke

fresh_dir
grant push global always
check "global always allows any repo" decision /home/x/other fake_revoke
check "global always allows outside a repo" decision "" fake_revoke

fresh_dir
grant push /home/x/repo once
check "repo once allows" decision /home/x/repo fake_revoke
check "repo once is used up" refute decision /home/x/repo fake_revoke

fresh_dir
grant push global once
check "global once allows" decision /home/x/repo fake_revoke
check "global once is used up" [ ! -e "$DIR/push-global.once" ]

fresh_dir
grant push /home/x/repo once
check "once asks when it cannot be used up" refute decision /home/x/repo failing_revoke
check "once survives a failed revoke" [ -f "$DIR/push-$(grant_key /home/x/repo).once" ]

fresh_dir
grant push /home/x/repo once
grant push global always
check "always is preferred over once" decision /home/x/repo fake_revoke
check "once kept when always applies" [ -f "$DIR/push-$(grant_key /home/x/repo).once" ]

fresh_dir
grant push /home/x/repo once
reason=$(decision /home/x/repo fake_revoke)
check "reason names mode and scope" eval '[[ $reason == *once* && $reason == */home/x/repo* ]]'

echo "hooks grants"
fresh_dir
check "no hooks grant" refute hooks_grant_active "$DIR"
grant hooks global once
check "hooks once active" hooks_grant_active "$DIR"
consume_hooks_once "$DIR" fake_revoke
check "hooks once used up by consume" refute hooks_grant_active "$DIR"
grant hooks global always
consume_hooks_once "$DIR" fake_revoke
check "hooks always survives consume" hooks_grant_active "$DIR"

echo "trust"
fresh_dir
check "user-owned grants dir is not trusted" refute grants_dir_trusted "$DIR"
check "missing grants dir is not trusted" refute grants_dir_trusted "$DIR/missing"

echo "root helpers validate input"
fresh_dir
check "unknown kind rejected" refute grant nonsense global once
check "relative repo path rejected" refute grant push relative/path once
check "unknown mode rejected" refute grant push global forever
check "hooks only global" refute grant hooks /home/x/repo once
check "revoke rejects a non-key" refute fake_revoke push ../../etc/passwd once
check "revoke rejects unknown mode" refute fake_revoke push global sometimes
grant push global always
fake_revoke --all >/dev/null
check "revoke --all clears everything" [ -z "$(ls -A "$DIR")" ]

echo "protected paths"
ROOT=$(mktemp -d)
mkdir -p "$ROOT/dotfiles/agents/hooks" "$ROOT/dotfiles/sudo" "$ROOT/dotfiles/bin" "$ROOT/home"
touch "$ROOT/dotfiles/agents/hooks/command-guard.sh" "$ROOT/dotfiles/sudo/claude-grant" \
    "$ROOT/dotfiles/bin/grant" "$ROOT/dotfiles/tmux.conf" "$ROOT/dotfiles/bin/other"
ln -s "$ROOT/dotfiles/tmux.conf" "$ROOT/home/.tmux.conf"
check "hook script protected" is_protected_path "$ROOT" "$ROOT/dotfiles/agents/hooks/command-guard.sh"
check "new file in hooks dir protected" is_protected_path "$ROOT" "$ROOT/dotfiles/agents/hooks/new.sh"
check "root helper source protected" is_protected_path "$ROOT" "$ROOT/dotfiles/sudo/claude-grant"
check "grant CLI protected" is_protected_path "$ROOT" "$ROOT/dotfiles/bin/grant"
check "symlink to tmux.conf protected" is_protected_path "$ROOT" "$ROOT/home/.tmux.conf"
check "dot-dot route protected" is_protected_path "$ROOT" "$ROOT/dotfiles/bin/../agents/hooks/x"
check "other bin script not protected" refute is_protected_path "$ROOT" "$ROOT/dotfiles/bin/other"

echo "commands touching protected paths"
check "names hooks dir" command_touches_protected "$ROOT" /work "echo x > dotfiles/agents/hooks/x"
check "names a hook by file name" command_touches_protected "$ROOT" /work "sed -i s/a/b/ command-guard.sh"
check "names tmux.conf" command_touches_protected "$ROOT" /work "echo bind >> ~/.tmux.conf"
check "runs inside hooks dir" command_touches_protected "$ROOT" "$ROOT/dotfiles/agents/hooks" "echo x > y"
check "unrelated command" refute command_touches_protected "$ROOT" /work "echo x > src/app.py"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[[ $FAIL -eq 0 ]]

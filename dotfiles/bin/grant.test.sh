#!/bin/bash

set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUT="$SELF_DIR/grant"
source "$SELF_DIR/../agents/hooks/grants.sh"

PASS=0
FAIL=0
WORK=$(mktemp -d)
CALLS=$WORK/calls
REPO=$WORK/repo
git init -q "$REPO"
REPO=$(git -C "$REPO" rev-parse --show-toplevel)

printf '#!/bin/bash\necho "grant $*" >> %q\n' "$CALLS" >"$WORK/fake-grant"
printf '#!/bin/bash\necho "revoke $*" >> %q\n' "$CALLS" >"$WORK/fake-revoke"
chmod +x "$WORK/fake-grant" "$WORK/fake-revoke"

mkdir -p "$WORK/no-sudo"
printf '#!/bin/bash\necho "real sudo reached: $*" >> %q\nexit 1\n' "$CALLS" >"$WORK/no-sudo/sudo"
chmod +x "$WORK/no-sudo/sudo"
export PATH="$WORK/no-sudo:$PATH"

run() {  # run <dir> <args...>
    local dir=$1
    shift
    : >"$CALLS"
    (cd "$dir" && CLAUDE_GRANT_HELPER="$WORK/fake-grant" CLAUDE_GRANT_REVOKE_HELPER="$WORK/fake-revoke" \
        CLAUDE_GRANTS_DIR="$WORK/grants" bash "$SUT" "$@") >"$WORK/out" 2>&1
    echo "exit=$?" >>"$WORK/out"
}

expect_call() {  # expect_call <name> <expected call line>
    if [[ "$(cat "$CALLS")" == "$2" ]]; then
        PASS=$((PASS + 1))
        printf '  ok   %s\n' "$1"
    else
        FAIL=$((FAIL + 1))
        printf '  FAIL %s\n       expected %q got %q (%s)\n' "$1" "$2" "$(cat "$CALLS")" "$(tr '\n' ' ' <"$WORK/out")"
    fi
}

expect_output() {  # expect_output <name> <needle>
    if [[ "$(cat "$WORK/out")" == *"$2"* ]]; then
        PASS=$((PASS + 1))
        printf '  ok   %s\n' "$1"
    else
        FAIL=$((FAIL + 1))
        printf '  FAIL %s\n       %q not in %q\n' "$1" "$2" "$(cat "$WORK/out")"
    fi
}

KEY=$(grant_key "$REPO")
mkdir -p "$REPO/src"

echo "grants"
run "$REPO" push
expect_call "push defaults to this repo's next push" "grant push $REPO once"
run "$REPO/src" push always
expect_call "always from a subdirectory uses the repo root" "grant push $REPO always"
run "$WORK" push once "$REPO/src"
expect_call "explicit path" "grant push $REPO once"
run "$REPO" push --global
expect_call "global defaults to once" "grant push global once"
run "$REPO" push always --global
expect_call "global always" "grant push global always"
run "$REPO" push --global always
expect_call "flag before mode" "grant push global always"
run "$REPO" hooks
expect_call "hooks defaults to once" "grant hooks global once"
run "$REPO" hooks always
expect_call "hooks always" "grant hooks global always"
run "$REPO" hooks always --global
expect_call "hooks accepts --global" "grant hooks global always"

echo "revokes"
run "$REPO" revoke
expect_call "revoke this repo" "revoke push $KEY all"
run "$REPO" revoke --global
expect_call "revoke global" "revoke push global all"
run "$REPO" revoke hooks
expect_call "revoke hooks" "revoke hooks global all"
run "$REPO" revoke --all
expect_call "revoke everything" "revoke --all"

echo "errors"
run "$WORK" push
expect_output "outside a repo needs --global" "not in a git repo"
run "$REPO" push sometimes
expect_output "unknown argument rejected" "usage"
run "$REPO" once
expect_output "mode without a kind rejected" "usage"
run "$REPO"
expect_output "no args shows usage" "usage: grant push"

echo "status"
mkdir -p "$WORK/grants"
printf '%s\n' "$REPO" >"$WORK/grants/push-$KEY.once"
printf 'global\n' >"$WORK/grants/hooks-global.always"
run "$REPO" status
expect_output "status lists repo grant" "push  once    $REPO"
expect_output "status lists hooks grant" "hooks always  global"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[[ $FAIL -eq 0 ]]

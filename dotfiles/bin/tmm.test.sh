#!/bin/bash

set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKDIR="$(mktemp -d)"
SOCKET="$WORKDIR/socket"

PASS=0
FAIL=0

cleanup() {
    command tmux -S "$SOCKET" kill-server 2>/dev/null
    TMUX= command tmux kill-server 2>/dev/null
    rm -rf "$WORKDIR"
}
trap cleanup EXIT

check() {  # check <name> <expected> <actual>
    if [[ "$2" == "$3" ]]; then
        PASS=$((PASS + 1))
        printf '  ok   %s\n' "$1"
    else
        FAIL=$((FAIL + 1))
        printf '  FAIL %s\n       expected: %q\n       actual:   %q\n' "$1" "$2" "$3"
    fi
}

bash_debug() { :; }
source "$SELF_DIR/../lib/dev.sh"

unset TMUX TMUX_PANE
export TMUX_TMPDIR="$WORKDIR"
mkdir -p "$WORKDIR"/{start,alpha,beta,dot.ted,"with space","ha#{sh}"}
tmux -S "$SOCKET" -f /dev/null new-session -d -s cc-start -c "$WORKDIR/start" 'cat'
tmux -S "$SOCKET" new-session -d -s cc-beta -c "$WORKDIR/start" 'cat'
ID="$(tmux -S "$SOCKET" display-message -p -t '=cc-start:' '#{session_id}')"
INSIDE="$SOCKET,1,${ID#\$}"

state() { tmux -S "$SOCKET" display-message -p -t "$ID:" '#{session_name} #{session_path}'; }
rename() { tmux -S "$SOCKET" rename-session -t "$ID" "$1"; }

echo "errors"

before="$(state)"
cd "$WORKDIR/alpha"
out="$(TMUX="$WORKDIR/gone,1,0" tmm 2>&1)"; check "a dead tmux server fails" 1 $?

export TMUX="$INSIDE"
for bad in "$WORKDIR/missing" --bogus -x - ""; do
    tmm "$bad" >/dev/null 2>&1; check "rejects '${bad##*/}'" 1 $?
done
touch "$WORKDIR/file"
tmm "$WORKDIR/file" >/dev/null 2>&1; check "rejects a file" 1 $?
tmm "$WORKDIR/alpha" "$WORKDIR/beta" >/dev/null 2>&1; check "rejects two folders" 1 $?
check "errors leave the session alone" "$before" "$(state)"
check "errors leave the shell alone" "$WORKDIR/alpha" "$PWD"

echo "help"

out="$(TMUX= tmm --help)"; check "help works outside tmux" 0 $?
check "help shows usage" 1 "$(rg -c '^Usage' <<<"$out")"

echo "moving"

tmm >/dev/null; check "no args succeeds" 0 $?
check "no args moves to PWD" "cc-alpha $WORKDIR/alpha" "$(state)"
tmm >/dev/null
check "repeating keeps the name" "cc-alpha $WORKDIR/alpha" "$(state)"

tmm ../beta >/dev/null
check "a taken name gets the next free suffix" "cc-beta-2 $WORKDIR/beta" "$(state)"
check "the shell follows a folder argument" "$WORKDIR/beta" "$PWD"
tmm >/dev/null
check "repeating keeps the suffix" "cc-beta-2 $WORKDIR/beta" "$(state)"

rename pi-thing
tmm "$WORKDIR/alpha" >/dev/null
check "the pi prefix is kept" "pi-alpha $WORKDIR/alpha" "$(state)"
rename 0
tmm "$WORKDIR/alpha/" >/dev/null
check "a session with no agent prefix takes the bare folder name" "alpha $WORKDIR/alpha" "$(state)"

rename cc-x
tmm "$WORKDIR/dot.ted" >/dev/null
check "characters tmux forbids become underscores" "cc-dot_ted $WORKDIR/dot.ted" "$(state)"
tmm "$WORKDIR/with space" >/dev/null
check "spaces survive" "cc-with space $WORKDIR/with space" "$(state)"
tmm "$WORKDIR/ha#{sh}" >/dev/null
check "tmux formats in the path are literal" "$WORKDIR/ha#{sh}" \
    "$(tmux -S "$SOCKET" display-message -p -t "$ID:" '#{session_path}')"

tmm "$WORKDIR/alpha" >/dev/null
tmux -S "$SOCKET" run-shell -t "$ID:" -C 'new-window -d -n fresh cat'
check "new windows open in the new folder" "$WORKDIR/alpha" \
    "$(tmux -S "$SOCKET" display-message -p -t "$ID:fresh" '#{pane_start_path}')"
check "no client is left attached" "" "$(tmux -S "$SOCKET" list-clients)"

echo "outside tmux"

unset TMUX
tmux() {
    if [[ "$1" == new-session ]]; then
        shift
        command tmux -f /dev/null new-session -d "$@"
    else
        command tmux "$@"
    fi
}
sessions() { tmux list-sessions -F '#{session_name} #{session_path}' 2>/dev/null; }

tmm "$WORKDIR/missing" >/dev/null 2>&1; check "a missing folder fails" 1 $?
check "a missing folder opens nothing" "" "$(sessions)"

cd "$WORKDIR/alpha"
tmm; check "no args succeeds" 0 $?
check "no args opens a session in PWD" "alpha $WORKDIR/alpha" "$(sessions)"
tmm
check "a taken name opens the next free suffix" "alpha-2 $WORKDIR/alpha" "$(sessions | rg '^alpha-2 ')"
tmm ../dot.ted
check "a folder argument opens there" "dot_ted $WORKDIR/dot.ted" "$(sessions | rg '^dot_ted ')"
check "the outer shell stays put" "$WORKDIR/alpha" "$PWD"
tmm "$WORKDIR/ha#{sh}"
check "tmux formats are literal in a new session" "ha#{sh} $WORKDIR/ha#{sh}" "$(sessions | rg '^ha')"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
(( FAIL == 0 ))

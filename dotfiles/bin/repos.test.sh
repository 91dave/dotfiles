#!/bin/bash

set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d)"

PASS=0
FAIL=0

cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

export REPO_HOME="$WORK/home"
export WSL_ROOT="$WORK/wsl"
export REPO_ROOTS="wsl=$WSL_ROOT win=$REPO_HOME"
export REPO_PREFER=wsl
export REPO_PREFER_WINDOWS_APPS=win
export REPO_CACHE="$WORK/repos-cache.lst"
export REPO_STATUS="$WORK/repos-status.json"
export REPO_READONLY="$WORK/repos-readonly.lst"
export REPO_IGNORE="$WORK/.reposignore"
export GIT_CONFIG_GLOBAL="$WORK/gitconfig"
export GIT_CONFIG_NOSYSTEM=1

git config --global user.email "me@example.com"
git config --global user.name "Me"
git config --global init.defaultBranch main
git config --global advice.detachedHead false

source "$SELF_DIR/../lib/repos-core.bash"

check() {  # check <name> <expected> <actual>
    if [[ "$2" == "$3" ]]; then
        PASS=$((PASS + 1))
        printf '  ok   %s\n' "$1"
    else
        FAIL=$((FAIL + 1))
        printf '  FAIL %s\n       expected: %q\n       actual:   %q\n' "$1" "$2" "$3"
    fi
}

contains() {  # contains <name> <needle> <haystack>
    if [[ "$3" == *"$2"* ]]; then
        PASS=$((PASS + 1))
        printf '  ok   %s\n' "$1"
    else
        FAIL=$((FAIL + 1))
        printf '  FAIL %s\n       %q not found in: %q\n' "$1" "$2" "$3"
    fi
}

# Fresh origin + clone at $REPO_HOME/$1, with one commit on main
make_repo() {
    local name="$1"
    rm -rf "$WORK/origin-$name.git" "$REPO_HOME/$name"
    git init -q --bare "$WORK/origin-$name.git"
    git clone -q "$WORK/origin-$name.git" "$REPO_HOME/$name" 2>/dev/null
    (
        cd "$REPO_HOME/$name"
        echo base > base.txt
        git add base.txt
        git commit -q -m base
        git push -q origin main 2>/dev/null
    )
    _repos_cache_build >/dev/null
}

# Second clone of an existing origin at $WSL_ROOT/$2 (defaults to the same name)
clone_into_wsl() {
    local name="$1" rel="${2:-$1}"
    git clone -q "$WORK/origin-$name.git" "$WSL_ROOT/$rel" 2>/dev/null
    _repos_cache_build >/dev/null
}

# Push a commit to origin/main from a second clone so the local clone is behind
advance_origin() {
    local name="$1" other="$WORK/other-$1"
    rm -rf "$other"
    git clone -q "$WORK/origin-$name.git" "$other" 2>/dev/null
    (cd "$other" && echo upstream > upstream.txt && git add . && git commit -q -m upstream && git push -q origin main 2>/dev/null)
}

branch_of() { git -C "$REPO_HOME/$1" branch --show-current; }
has_branch() { git -C "$REPO_HOME/$1" show-ref --verify --quiet "refs/heads/$2" && echo yes || echo no; }
porcelain() { git -C "$REPO_HOME/$1" status --porcelain; }

mkdir -p "$REPO_HOME" "$WSL_ROOT"
: > "$REPO_CACHE"

echo "reset . discards uncommitted changes on main and pulls"
make_repo alpha
advance_origin alpha
(cd "$REPO_HOME/alpha" && echo dirty >> base.txt && echo junk > untracked.txt)
out=$(cd "$REPO_HOME/alpha" && _repos_dispatch reset . </dev/null 2>&1)
check "working tree clean" "" "$(porcelain alpha)"
check "on main" "main" "$(branch_of alpha)"
check "pulled upstream commit" "yes" "$([[ -f "$REPO_HOME/alpha/upstream.txt" ]] && echo yes || echo no)"

echo "reset . on a merged branch switches to main, pulls and deletes it"
make_repo beta
(cd "$REPO_HOME/beta" && git checkout -q -b feature && echo wip > wip.txt)
advance_origin beta
out=$(cd "$REPO_HOME/beta" && _repos_dispatch reset . </dev/null 2>&1)
check "on main" "main" "$(branch_of beta)"
check "branch deleted" "no" "$(has_branch beta feature)"
check "working tree clean" "" "$(porcelain beta)"
check "pulled upstream commit" "yes" "$([[ -f "$REPO_HOME/beta/upstream.txt" ]] && echo yes || echo no)"

echo "reset . with unmerged commits deletes the branch when confirmed"
make_repo gamma
(cd "$REPO_HOME/gamma" && git checkout -q -b feature && echo c > c.txt && git add . && git commit -q -m unmerged)
out=$(cd "$REPO_HOME/gamma" && _repos_dispatch reset . <<< "y" 2>&1)
contains "prompts about unmerged commits" "unmerged" "$out"
check "on main" "main" "$(branch_of gamma)"
check "branch deleted" "no" "$(has_branch gamma feature)"

echo "reset . with unmerged commits keeps the branch when declined"
make_repo delta
(cd "$REPO_HOME/delta" && git checkout -q -b feature && echo c > c.txt && git add . && git commit -q -m unmerged)
out=$(cd "$REPO_HOME/delta" && _repos_dispatch reset . <<< "n" 2>&1)
check "on main" "main" "$(branch_of delta)"
check "branch kept" "yes" "$(has_branch delta feature)"
contains "reports branch kept" "Kept" "$out"

echo "reset . with unmerged commits keeps the branch with no answer"
make_repo epsilon
(cd "$REPO_HOME/epsilon" && git checkout -q -b feature && echo c > c.txt && git add . && git commit -q -m unmerged)
out=$(cd "$REPO_HOME/epsilon" && _repos_dispatch reset . </dev/null 2>&1)
check "branch kept" "yes" "$(has_branch epsilon feature)"

echo "reset <term> targets the matching repo from elsewhere"
make_repo zeta-service
(cd "$REPO_HOME/zeta-service" && git checkout -q -b feature && echo dirty >> base.txt)
out=$(cd "$WORK" && _repos_dispatch reset zeta </dev/null 2>&1)
check "on main" "main" "$(branch_of zeta-service)"
check "branch deleted" "no" "$(has_branch zeta-service feature)"
check "working tree clean" "" "$(porcelain zeta-service)"

echo "reset . outside a git repo fails"
out=$(cd "$WORK" && _repos_dispatch reset . </dev/null 2>&1); rc=$?
check "non-zero exit" "1" "$rc"
contains "explains" "not inside a git repo" "$out"

echo "reset <term> with no match fails"
out=$(cd "$WORK" && _repos_dispatch reset nomatch </dev/null 2>&1); rc=$?
check "non-zero exit" "1" "$rc"

echo "cache indexes every root and links copies of the same repo"
make_repo omega
clone_into_wsl omega
make_repo omega-barrels
mkdir -p "$REPO_HOME/nested"
make_repo nested/theta
clone_into_wsl nested/theta theta
check "win copy cached" "1" "$(awk -F'\t' -v p="$REPO_HOME/omega" '$1 == "win" && $4 == p' "$REPO_CACHE" | wc -l)"
check "wsl copy cached" "1" "$(awk -F'\t' -v p="$WSL_ROOT/omega" '$1 == "wsl" && $4 == p' "$REPO_CACHE" | wc -l)"
check "copies share an id" "1" "$(awk -F'\t' '$2 == "omega"' "$REPO_CACHE" | cut -f3 | sort -u | wc -l)"

echo "resolve prefers the wsl copy and warns about the other"
out=$(_repos_dispatch resolve omega 2>"$WORK/err"); err=$(cat "$WORK/err")
check "wsl path" "$WSL_ROOT/omega" "$out"
contains "warns about win copy" "[win] $REPO_HOME/omega" "$err"

echo "resolve matches copies at different relative paths"
out=$(_repos_dispatch resolve theta 2>/dev/null)
check "wsl path" "$WSL_ROOT/theta" "$out"

echo "resolve with a root prefix picks that copy without warning"
out=$(_repos_dispatch resolve win:omega 2>"$WORK/err")
check "win path" "$REPO_HOME/omega" "$out"
check "no warning" "" "$(cat "$WORK/err")"

echo "Windows apps prefer the win copy"
check "win path" "$REPO_HOME/omega" "$(_repos_target_path omega "$REPO_PREFER_WINDOWS_APPS" 2>/dev/null)"

echo "a term ambiguous between different repos fails"
out=$(_repos_dispatch resolve omeg 2>&1); rc=$?
check "non-zero exit" "1" "$rc"
contains "lists candidates" "omega-barrels" "$out"

echo "find prints absolute paths of every copy"
check "both copies" "$REPO_HOME/omega
$WSL_ROOT/omega" "$(_repos_dispatch find '^omega$' | sort)"

echo "ls tags the root and marks repos with several copies"
out=$(_repos_dispatch ls omega)
contains "wsl copy marked" "[wsl] omega ⇄" "$out"
contains "win copy marked" "[win] omega ⇄" "$out"
contains "single copy unmarked" "[win] omega-barrels"$'\n' "$out"$'\n'
check "sorted by name, copies together" "omega omega omega-barrels" "$(awk '{print $3}' <<< "$out" | paste -sd' ')"

echo "status reports each copy and records its root"
(cd "$WSL_ROOT/omega" && echo dirty >> base.txt)
(cd "$REPO_HOME/omega" && git checkout -q -b feature)
out=$(_repos_dispatch status 2>&1)
contains "dirty wsl copy" "[wsl] omega (main, 1 file(s))" "$out"
contains "win copy on branch" "[win] omega (feature)" "$out"
check "status json abs paths" "$REPO_HOME/omega
$WSL_ROOT/omega" "$(jq -r '.repos[] | select(.name == "omega") | .abs_path' "$REPO_STATUS" | sort)"
check "status json roots" "$WSL_ROOT" "$(jq -r '.roots.wsl' "$REPO_STATUS")"

# Put a gh on PATH that answers from $WORK/gh-prs.json, or fails when that file is absent
fake_gh() {
    mkdir -p "$WORK/bin"
    cat > "$WORK/bin/gh" <<EOF
#!/bin/bash
echo "\$*" >> "$WORK/gh-calls"
cat "$WORK/gh-prs.json" 2>/dev/null
EOF
    chmod +x "$WORK/bin/gh"
}

# Run status with gh returning the PR list in $1, or failing when it is empty
status_with_prs() {
    rm -f "$WORK/gh-prs.json" "$WORK/gh-calls"
    [[ -n "$1" ]] && echo "$1" > "$WORK/gh-prs.json"
    PATH="$WORK/bin:$PATH" _repos_dispatch status 2>&1
}
pr_in_snapshot() { jq -c '.repos[] | select(.name == "sigma") | .pr' "$REPO_STATUS"; }

fake_gh
make_repo sigma
(cd "$REPO_HOME/sigma" && git checkout -q -b work/thing && echo x > x.txt && git add . && git commit -q -m thing)
git -C "$REPO_HOME/sigma" config remote.origin.url https://github.com/acme/sigma.git
git config --global "url.$WORK/origin-sigma.git.insteadOf" https://github.com/acme/sigma.git

echo "status shows the open PR for a branch"
out=$(status_with_prs '[{"number":9,"state":"MERGED","title":"Title 9","isDraft":false,"url":"u9","isCrossRepository":false},{"number":7,"state":"OPEN","title":"Title 7","isDraft":false,"url":"u7","isCrossRepository":false}]')
contains "open PR preferred" "sigma (work/thing #7) 💻 ⚠️ 1 unmerged" "$out"
check "PR in snapshot" '{"number":7,"title":"Title 7","state":"OPEN","is_draft":false,"can_merge":false,"url":"u7"}' "$(pr_in_snapshot)"
contains "queried by repo and branch" "-R acme/sigma --head work/thing" "$(cat "$WORK/gh-calls")"
check "only github repos queried" "1" "$(wc -l < "$WORK/gh-calls")"

echo "status snapshot splits commits into sha, date and subject"
check "commit fields" "$(git -C "$REPO_HOME/sigma" log -1 --format='%h|%ad|%s' --date=short)" \
    "$(jq -r '.repos[] | select(.name == "sigma") | .commits[] | "\(.sha)|\(.date)|\(.subject)"' "$REPO_STATUS")"

echo "status records whether an open PR can be merged"
can_merge_when() {  # can_merge_when <mergeStateStatus> <reviewDecision> [isDraft]
    status_with_prs "[{\"number\":7,\"title\":\"t\",\"state\":\"OPEN\",\"isDraft\":${3:-false},\"mergeStateStatus\":\"$1\",\"reviewDecision\":\"$2\",\"url\":\"u\",\"isCrossRepository\":false}]" >/dev/null
    pr_in_snapshot | jq .can_merge
}
check "approved and clean" "true" "$(can_merge_when CLEAN APPROVED)"
check "no review required" "true" "$(can_merge_when CLEAN "")"
check "only optional checks failing" "true" "$(can_merge_when UNSTABLE APPROVED)"
check "review outstanding" "false" "$(can_merge_when BLOCKED REVIEW_REQUIRED)"
check "approved but blocked by a check" "false" "$(can_merge_when BLOCKED APPROVED)"
check "approved but conflicting" "false" "$(can_merge_when DIRTY APPROVED)"
check "changes requested" "false" "$(can_merge_when CLEAN CHANGES_REQUESTED)"
check "draft" "false" "$(can_merge_when CLEAN APPROVED true)"
check "approval decides while GitHub is still working it out" "true" "$(can_merge_when UNKNOWN APPROVED)"
check "unapproved while GitHub is still working it out" "false" "$(can_merge_when UNKNOWN "")"

echo "status labels a PR that is no longer open"
out=$(status_with_prs '[{"number":3,"state":"MERGED","title":"Title 3","isDraft":false,"url":"u3","isCrossRepository":false},{"number":5,"state":"CLOSED","title":"Title 5","isDraft":false,"url":"u5","isCrossRepository":false}]')
contains "latest PR with state" "sigma (work/thing #5 closed)" "$out"

echo "status omits the PR when the branch has none"
out=$(status_with_prs '[{"number":8,"state":"OPEN","title":"Title 8","isDraft":false,"url":"u8","isCrossRepository":true}]')
contains "fork PR with same branch name ignored" "sigma (work/thing) 💻 ⚠️" "$out"
check "null in snapshot" "null" "$(pr_in_snapshot)"
check "no lookup warning" "no" "$([[ "$out" == *"PR lookup failed"* ]] && echo yes || echo no)"

echo "status still reports when the PR lookup fails"
out=$(status_with_prs "")
contains "branch reported" "sigma (work/thing) 💻 ⚠️" "$out"
contains "failure reported" "PR lookup failed for 1 repo(s)" "$out"

echo "status only marks branches missing from the remote"
git -C "$REPO_HOME/sigma" push -q origin work/thing 2>/dev/null
out=$(status_with_prs '[]')
contains "pushed branch unmarked" "sigma (work/thing) ⚠️ 1 unmerged" "$out"
mv "$WORK/origin-sigma.git" "$WORK/offline-sigma.git"
out=$(status_with_prs '[]')
contains "tracking ref used when remote unreachable" "sigma (work/thing) ⚠️ 1 unmerged" "$out"
mv "$WORK/offline-sigma.git" "$WORK/origin-sigma.git"
git -C "$WORK/origin-sigma.git" update-ref -d refs/heads/work/thing
out=$(status_with_prs '[]')
contains "branch deleted on remote marked despite stale tracking ref" "sigma (work/thing) 💻 ⚠️ 1 unmerged" "$out"

echo "status skips the PR lookup on a detached HEAD"
git -C "$REPO_HOME/sigma" checkout -q --detach
out=$(status_with_prs '[]')
contains "detached reported" "sigma (detached HEAD) ⚠️" "$out"
check "gh not called" "no" "$([[ -f "$WORK/gh-calls" ]] && echo yes || echo no)"

echo "prs lists each PR in the snapshot without querying GitHub"
cat > "$REPO_STATUS" <<'JSON'
{"generated": "2026-01-02T03:04:05Z", "repos": [
  {"name": "zeta", "root": "win", "branch": "b1", "unmerged_commits": 2, "pr": {"number": 1, "title": "Open one", "state": "OPEN", "is_draft": false, "can_merge": true, "url": "u1"}},
  {"name": "beta", "root": "wsl", "branch": "b2", "unmerged_commits": 0, "pr": {"number": 2, "title": "Merged one", "state": "MERGED", "is_draft": false, "url": "u2"}},
  {"name": "draft", "root": "win", "branch": "b3", "unmerged_commits": 1, "pr": {"number": 3, "title": "Draft one", "state": "OPEN", "is_draft": true, "url": "u3"}},
  {"name": "shut", "root": "win", "branch": "b4", "unmerged_commits": 1, "pr": {"number": 4, "title": "Closed one", "state": "CLOSED", "is_draft": true, "url": "u4"}},
  {"name": "wait", "root": "win", "branch": "b6", "unmerged_commits": 1, "pr": {"number": 6, "title": "Waiting one", "state": "OPEN", "is_draft": false, "can_merge": false, "url": "u6"}},
  {"name": "nopr", "root": "win", "branch": "b5", "unmerged_commits": 1, "pr": null}
]}
JSON
rm -f "$WORK/gh-calls"
out=$(PATH="$WORK/bin:$PATH" _repos_dispatch prs 2>&1)
contains "open PR" "📁 [win] zeta
  🟢 Open one
  🔗 u1
  🌿 b1 - 2 unmerged commit(s)" "$out"
contains "merged PR" "📁 [wsl] beta
  🟣 Merged one
  🔗 u2
  🌿 b2 - ✅ merged" "$out"
contains "open PR that cannot merge yet" "🟡 Waiting one" "$out"
contains "draft PR" "⚪ Draft one" "$out"
contains "closed draft shown as closed" "🔴 Closed one" "$out"
contains "snapshot time shown" "2026-01-02T03:04:05Z" "$out"
check "sorted by name, repos without a PR omitted" "beta draft shut wait zeta" "$(awk '/^📁/{print $3}' <<< "$out" | paste -sd' ')"
check "gh not called" "no" "$([[ -f "$WORK/gh-calls" ]] && echo yes || echo no)"

echo "prs says so when the snapshot has no PRs"
echo '{"generated": "x", "repos": []}' > "$REPO_STATUS"
contains "empty message" "No PRs" "$(_repos_dispatch prs 2>&1)"

echo "prs fails when there is no snapshot"
rm -f "$REPO_STATUS"
out=$(_repos_dispatch prs 2>&1); rc=$?
check "non-zero exit" "1" "$rc"
contains "points at repos status" "Run 'repos status'" "$out"

# Stand-in for git.exe whose first $1 calls lose output to a WSL interop drop, as seen under concurrency
make_flaky_git_exe() {
    local drops="$1" fake="$WORK/flaky-git.exe"
    echo 0 > "$WORK/flaky-calls"
    cat > "$fake" <<EOF
#!/bin/bash
calls=\$(( \$(cat "$WORK/flaky-calls") + 1 )); echo "\$calls" > "$WORK/flaky-calls"
if (( calls <= $drops )); then
    echo "<3>WSL (123 - ) ERROR: UtilAcceptVsock:281: accept4 failed 110" >&2
    exit 0
fi
exec git "\$@"
EOF
    chmod +x "$fake"
    echo "$fake"
}

echo "windows git retries a call dropped by WSL interop"
make_repo iota
_REPOS_GIT_EXE=$(make_flaky_git_exe 2)
out=$(cd "$REPO_HOME/iota" && _repos_git_windows branch --show-current 2>"$WORK/err")
check "branch reported" "main" "$out"
check "interop noise hidden" "" "$(cat "$WORK/err")"

echo "windows git falls back to linux git when interop keeps failing"
_REPOS_GIT_EXE=$(make_flaky_git_exe 99)
out=$(cd "$REPO_HOME/iota" && _repos_git_windows branch --show-current 2>/dev/null)
check "branch reported" "main" "$out"

echo "windows git passes through genuine errors and exit codes"
_REPOS_GIT_EXE=$(make_flaky_git_exe 0)
out=$(cd "$REPO_HOME/iota" && _repos_git_windows rev-parse --verify refs/heads/nope 2>"$WORK/err"); rc=$?
check "non-zero exit" "128" "$rc"
contains "stderr kept" "Needed a single revision" "$(cat "$WORK/err")"
_REPOS_GIT_EXE=""

echo "clear on a detached HEAD switches to main without deleting a branch"
make_repo kappa
(cd "$REPO_HOME/kappa" && git checkout -q --detach)
out=$(_repos_dispatch clear 2>&1)
check "on main" "main" "$(branch_of kappa)"
contains "reports detached HEAD" "detached HEAD → main" "$out"
check "no delete attempted" "no" "$([[ "$out" == *"Failed to delete"* ]] && echo yes || echo no)"

echo
echo "$PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]

#!/usr/bin/env bash
# Sourced by command-guard.sh, tamper-guard.sh and the grant CLI. Grants live in a root-owned directory so an agent cannot forge or restore one.

GRANTS_DIR=/etc/claude-grants
GRANT_REVOKE=(sudo -n /usr/local/sbin/claude-grant-revoke)

grant_key() {
    if [[ $1 == global ]]; then
        echo global
    else
        printf '%s' "$1" | sha256sum | cut -c1-64
    fi
}

grants_dir_trusted() {
    [[ -d $1 && $(stat -c '%u %a' "$1" 2>/dev/null) == "0 755" ]]
}

revoke_once() {  # revoke_once <dir> <kind> <key> <revoke command...>
    local dir=$1 kind=$2 key=$3
    shift 3
    "$@" "$kind" "$key" once >/dev/null 2>&1 || return 1
    [[ ! -e $dir/$kind-$key.once ]]
}

push_grant_decision() {  # push_grant_decision <dir> <repo toplevel or ''> <revoke command...>
    local dir=$1 repo=$2 mode scope key
    shift 2
    local scopes=(global)
    [[ -n $repo ]] && scopes=("$repo" global)
    for mode in always once; do
        for scope in "${scopes[@]}"; do
            key=$(grant_key "$scope")
            [[ -f $dir/push-$key.$mode ]] || continue
            if [[ $mode == once ]] && ! revoke_once "$dir" push "$key" "$@"; then
                continue
            fi
            echo "Pre-approved push ($mode, ${scope/#global/all repos}) via grant push"
            return 0
        done
    done
    return 1
}

hooks_grant_active() {
    [[ -f $1/hooks-global.once || -f $1/hooks-global.always ]]
}

consume_hooks_once() {  # consume_hooks_once <dir> <revoke command...>
    local dir=$1
    shift
    [[ -f $dir/hooks-global.once ]] || return 0
    revoke_once "$dir" hooks global "$@"
}

protected_paths() {
    printf '%s\n' "$1/dotfiles/agents/hooks" "$1/dotfiles/sudo" "$1/dotfiles/bin/grant" "$1/dotfiles/tmux.conf"
}

is_protected_path() {  # is_protected_path <dotfiles root> <path>
    local target protected
    target=$(realpath -m -- "$2")
    while IFS= read -r protected; do
        [[ $target == "$protected" || $target == "$protected"/* ]] && return 0
    done < <(protected_paths "$1")
    return 1
}

protected_fragments() {
    printf '%s\n' agents/hooks dotfiles/sudo bin/grant tmux.conf claude-grant
    local file
    for file in "$1"/dotfiles/agents/hooks/* "$1"/dotfiles/sudo/*; do
        [[ -f $file ]] && basename "$file"
    done
}

command_touches_protected() {  # command_touches_protected <dotfiles root> <cwd> <command text>
    local fragment
    [[ -n $2 ]] && is_protected_path "$1" "$2" && return 0
    while IFS= read -r fragment; do
        [[ $3 == *"$fragment"* ]] && return 0
    done < <(protected_fragments "$1")
    return 1
}

#!/bin/bash
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DF="$REPO_DIR/dotfiles"

REMOVE_BAK=false
for arg in "$@"; do
    case "$arg" in
        --remove-bak) REMOVE_BAK=true ;;
        *)
            echo "Unknown option: $arg" >&2
            echo "Usage: ./install.sh [--remove-bak]" >&2
            exit 2
            ;;
    esac
done

LINKED=()

link() {
    local src="$DF/$1"
    local dest="$2"
    if [ ! -e "$src" ]; then
        echo "  skip (not in repo): $1"
        return
    fi
    mkdir -p "$(dirname "$dest")"
    if [ -L "$dest" ]; then
        rm -f "$dest"
    elif [ -e "$dest" ]; then
        mv "$dest" "$dest.bak"
        echo "  backed up $dest -> $dest.bak"
    fi
    ln -s "$src" "$dest"
    LINKED+=("$dest")
    echo "  linked $dest"
}

echo "Shell config..."
link bash.sh   "$HOME/.bash_prefs"
link dircolors "$HOME/.dircolors"
link screenrc  "$HOME/.screenrc"
link vimrc     "$HOME/.vimrc"
link tmux.conf "$HOME/.tmux.conf"

echo "Lib scripts..."
link lib "$HOME/.dotfiles"

if ! grep -qF "# Settings imported from https://github.com/91dave/dotfiles" "$HOME/.bashrc" 2>/dev/null; then
    echo '# Settings imported from https://github.com/91dave/dotfiles' >> "$HOME/.bashrc"
    echo 'source ~/.bash_prefs' >> "$HOME/.bashrc"
fi

echo "Git config..."
link git/config         "$HOME/.gitconfig"
link git/config-windows "$HOME/.gitconfig-windows"
link git/ignore         "$HOME/.config/git/ignore"

echo "pi agent config..."
while IFS= read -r -d '' f; do
    rel="${f#"$DF"/pi/}"
    case "$rel" in auth.json) continue ;; esac
    link "pi/$rel" "$HOME/.pi/agent/$rel"
done < <(find "$DF/pi" -type f -print0)

echo "claude settings (leaves include/rules/skills/CLAUDE.md untouched)..."
link claude/settings.json "$HOME/.claude/settings.json"
link claude/statusline-detailed.sh "$HOME/.claude/statusline-detailed.sh"

echo "Building agent instruction files + skills..."
bash "$DF/agents/sync-agents.sh"

echo "bin scripts..."
link bin/repos           "$HOME/.local/bin/repos"
link bin/web             "$HOME/.local/bin/web"
link bin/pi-sessions     "$HOME/.local/bin/pi-sessions"
link bin/tmux-sessions   "$HOME/.local/bin/tmux-sessions"
link bin/tmux-windows    "$HOME/.local/bin/tmux-windows"
link bin/tmux-pick       "$HOME/.local/bin/tmux-pick"
link bin/agent-state     "$HOME/.local/bin/agent-state"
link bin/mdserve         "$HOME/.local/bin/mdserve"
link bin/winbrowser      "$HOME/.local/bin/winbrowser"
link bin/eks-token       "$HOME/.local/bin/eks-token"
link bin/grant           "$HOME/.local/bin/grant"

echo "kubeconfig EKS credentials (SSO login on expiry via eks-token)..."
if command -v kubectl >/dev/null && command -v jq >/dev/null && [ -f "${KUBECONFIG:-$HOME/.kube/config}" ]; then
    "$HOME/.local/bin/eks-token" --patch-kubeconfig
else
    echo "  skip (kubectl, jq or kubeconfig missing)"
fi

PLAYWRIGHT_VERSION=1.65.2
PLAYWRIGHT_HOME="$HOME/.local/lib/playwright"
echo "playwright $PLAYWRIGHT_VERSION + chromium ($PLAYWRIGHT_HOME)..."
NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
if [ -s "$NVM_DIR/nvm.sh" ]; then
    set +u
    . "$NVM_DIR/nvm.sh"
    nvm use --silent default >/dev/null
    set -u
fi
LINUX_NPM="$(command -v npm || true)"
if [ -z "$LINUX_NPM" ] || [[ "$LINUX_NPM" == /mnt/* ]]; then
    echo "  skip (no Linux npm; install Node 22 via nvm and re-run ./install.sh)"
elif npm install --silent --no-fund --no-audit --prefix "$PLAYWRIGHT_HOME" "playwright@$PLAYWRIGHT_VERSION" \
    && PLAYWRIGHT_BROWSERS_PATH="$PLAYWRIGHT_HOME/browsers" "$PLAYWRIGHT_HOME/node_modules/.bin/playwright" install chromium \
    | sed 's/^/  /'; then
    :
else
    echo "  could not install playwright; check node/npm and re-run ./install.sh"
fi

echo "claude-sessions (latest release of github.com/91dave/claude-sessions)..."
link claude-sessions/config.json "$HOME/.config/claude-sessions/config.json"
[ -L "$HOME/.local/bin/claude-sessions" ] && rm -f "$HOME/.local/bin/claude-sessions"
if curl -fsSL https://raw.githubusercontent.com/91dave/claude-sessions/main/install.sh \
    | CLAUDE_SESSIONS_INSTALL_DIR="$HOME/.local/bin" sh | sed 's/^/  /'; then
    :
else
    echo "  could not install claude-sessions; re-run ./install.sh once GitHub is reachable"
fi

if $REMOVE_BAK; then
    echo "Removing backups..."
    removed=0
    for dest in "${LINKED[@]}"; do
        if [ -e "$dest.bak" ]; then
            rm -rf "$dest.bak"
            echo "  removed $dest.bak"
            removed=$((removed + 1))
        fi
    done
    echo "  $removed backup(s) removed"
fi

echo "Done. Run 'exec bash' (or open a new shell) to pick up the changes."

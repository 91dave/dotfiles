# Git & Worktree Management

Opinionated helpers for managing multiple git repositories and git worktrees in a Windows/WSL2 environment.

## Configuration

```bash
# Windows paths
REPO_HOME_WIN='C:\Code'
WORKTREE_HOME_WIN='C:\Code\workspace'

# Converted WSL paths (automatically set)
REPO_HOME=$(wslpath $REPO_HOME_WIN)
WORKTREE_HOME=$(wslpath $WORKTREE_HOME_WIN)
WORKSPACE_HOME=$(wslpath $WORKSPACE_HOME_WIN)

# Named roots scanned by repos cache, as name=path; list order breaks ties
REPO_ROOTS="wsl=$HOME/repos win=$REPO_HOME"

# Root used when a repo has copies in several roots (cd, resolve, claude, code, cmd)
REPO_PREFER=wsl

# Root used by Windows GUI apps (ide, view, work), which are slow or broken over \\wsl$
REPO_PREFER_WINDOWS_APPS=win

# State files live in WSL, outside every root
REPO_STATE=$HOME/.local/state/repos

# Repository cache file
REPO_CACHE=$REPO_STATE/repos-cache.lst

# WIP status snapshot (written by repos status)
REPO_STATUS=$REPO_STATE/repos-status.json

# Archived/readonly repos (written by repos cache)
REPO_READONLY=$REPO_STATE/repos-readonly.lst

# Repository ignore file (optional)
REPO_IGNORE=$REPO_STATE/.reposignore

# Repository groups file (for gwt gadd)
REPO_GROUPS=$REPO_STATE/repos-groups.cfg
```

### Roots and copies

`repos` manages repos across several roots: by default Windows (`/mnt/c/Code`, where Windows IDEs work well) and WSL native (`~/repos`, where WSL tools avoid the slow WSL to Windows filesystem bridge). The same repo can be cloned in both.

- **Cache format.** Each cache line is `root<TAB>relpath<TAB>id<TAB>abspath`. The `id` is the `owner/name` from the origin remote (the folder name when there is no remote), so copies are linked even when their relative paths differ.
- **Search terms** match the relative path only. Prefix a term with a root name to pick that copy: `repos cc win:documents`.
- **Copies.** When a term matches one repo with copies in several roots, the `REPO_PREFER` copy is used and a warning listing the other copies goes to stderr, so `cd "$(repos resolve x)"` still works. Windows GUI commands use `REPO_PREFER_WINDOWS_APPS` instead.
- **Exact names win.** When a term matches several repos but equals one repo's relative path or folder name exactly, that repo is chosen (`am-ui-applications` beats `am-ui-applications-barrels`).
- **Bulk commands** (`fetch`, `clear`, `status`, `main`, `reset`) treat every copy as its own clone and tag output with the root, e.g. `📁 [wsl] am-ui-applications`.
- Worktrees (folders whose `.git` is a file) are not cached in any root.
- **Windows git for Windows repos.** Bulk commands run `git.exe` (when installed) for repos under `/mnt/<drive>`, because Linux git over the WSL 9P bridge is around 50x slower on large repos. Set `REPOS_WINDOWS_GIT=0` to use Linux git throughout. Linux and Windows git record different file metadata in the index, so the first command after switching between them in a repo is slow while the index is refreshed.

### .reposignore

Create a `.reposignore` file in `REPO_STATE` to exclude repositories from the cache. Patterns are matched against each repo's path relative to its root.

**Pattern syntax:**
```bash
# Substring match - excludes any repo path containing the pattern
.bak
_backup
archived/

# Exact basename match - use = prefix
=eve          # Only excludes repo named exactly "eve"
=old-project  # Only excludes repo named exactly "old-project"

# Comments start with #
# Empty lines are ignored
```

**Example `.reposignore`:**
```bash
# Backup folders
.bak
_backup

# Archived repos
=legacy-api
=deprecated-frontend
```

## Repository Management

### is_repo

Checks if the current directory is a git repository.

```bash
is_repo
```

**Returns:**
- `true` if current directory is a git repo
- `false` otherwise

**Example:**
```bash
if [ "$(is_repo)" = "true" ]; then
    echo "This is a git repository"
fi
```

### find_git_repos

Recursively finds all git repositories within a folder.

```bash
find_git_repos [folder] [max_depth]
```

**Parameters:**
- `folder` - Directory to search (default: current directory)
- `max_depth` - Maximum depth to search (default: 3)

**Example:**
```bash
# Find repos in C:\Code with depth 4
find_git_repos "/mnt/c/Code" 4

# Find repos in current directory
find_git_repos
```

### repos

Multi-purpose command for managing all repositories in the cache. `repos` is an executable on `PATH` (so agents and non-interactive shells can call it), with an interactive shell function of the same name that additionally lets `repos cd` change the current shell's directory.

```bash
repos [subcommand]
# or
repo [subcommand]  # alias
```

**Subcommands:**

#### repos reset

Runs fetch, clear, and status in sequence — a one-command daily refresh.

```bash
repos reset
```

With a target, resets a single repo instead: discards all uncommitted changes (tracked edits and untracked files; ignored files are kept), switches back to main/master, pulls, and deletes the branch it was on. If that branch holds unmerged commits they are listed and you are asked before it is deleted; anything but `y` keeps it.

```bash
repos reset .            # the repo you are in
repos reset my-service   # the repo matching the search term, from anywhere
```

#### repos cache

Scans every root in `REPO_ROOTS` for repositories and updates the cache file. A missing root is skipped with a warning.

```bash
repos cache
```

**Example:**
```bash
repos cache
# Output:
# 🔍 Scanning wsl (/home/dave/repos)...
# 🔍 Scanning win (/mnt/c/Code)...
# ✅ Found 125 repos (2 with copies in several roots), cache updated
# 🔍 Checking GitHub for archived repos...
# 🔒 2 archived (readonly) repo(s) recorded
```

After rebuilding the cache, `repos cache` queries GitHub (via `gh`) for repos that are **archived** across every owner it finds among your cloned repos, and records their `owner/name` ids in `repos-readonly.lst`, so every copy of an archived repo is covered. Archived repos are treated as read-only: `repos ls` marks them with 🔒 and `repos cd` warns when you enter one. If `gh` is unavailable the readonly list is left untouched.

**Note:** The cache respects patterns in your `.reposignore` file. See [.reposignore](#reposignore) for configuration.

#### repos fetch

Fetches updates for all cached repositories and auto-pulls when safe.

Repos are fetched concurrently (16 workers by default; override with `REPOS_FETCH_JOBS`), since each is I/O and network-bound.

```bash
repos fetch                      # fetch + safe auto-pull
REPOS_FETCH_JOBS=24 repos fetch  # more concurrency
```

**How it works:**
1. Reads repositories from the cache file
2. For each repository:
   - Fetches from origin (tries `main`, then `master`)
   - Counts new commits (skips repos with no new commits)
   - Auto-pulls if:
     - Current branch is `main` or `master`
     - Working directory is clean (no uncommitted changes)
   - Otherwise, categorizes why pull was skipped
3. Provides summary of skipped repos grouped by reason

**Example output:**
```
🔄 myapp
   📥 3 new commit(s)
   ✅ Pulled
🔄 another-project
   📥 1 new commit(s)

⏭️  Skipped pull for 2 repo(s):

   Uncommitted changes:
      work-in-progress

   Different branch:
      another-project (feature-branch)
```

#### repos ls

Lists repositories from the cache, one per line, with a status emoji.

```bash
repos ls [search] [flags]
```

**Emoji:** 🔒 readonly (archived on GitHub), 📝 modified (uncommitted changes), 🌿 on a branch (other work in progress), 📁 otherwise. Modified/branch state is read from the last `repos status` snapshot (`repos-status.json`). Each line is tagged with its root, and ⇄ marks a repo cloned in more than one root.

**Parameters:**
- `search` - optional term; lists only repos whose path matches (case-insensitive)

**Flags:**
- `-r`, `--readonly` - only archived/readonly repos
- `-m`, `--modified` - only repos with uncommitted changes
- `-a`, `--active` - only repos with work in progress (per the status snapshot)

**Example:**
```bash
repos ls terraform
# 🔒 [win] archive/terraform-legacy
# 📁 [win] infra/terraform-modules ⇄
# 📁 [wsl] terraform-modules ⇄
```

#### repos find

Prints the absolute path of every cached copy whose relative path matches the term (a regex, case-insensitive, optional `wsl:`/`win:` prefix), with no emoji and no cross-check against the status or readonly files. With no term it prints every cached repo. This is the plain, script-friendly counterpart to `repos ls`.

```bash
repos find [search]
```

**Example:**
```bash
repos find terraform
# /mnt/c/Code/infra/terraform-modules
# /mnt/c/Code/archive/terraform-legacy
# /home/dave/repos/terraform-modules
```

#### repos status

Checks status of all cached repositories. Writes the `repos-status.json` WIP snapshot consumed by `repos ls` and the `wip` skill.

Repos are inspected concurrently because each check is I/O-bound on the WSL to Windows filesystem boundary. Concurrency defaults to 16 workers; override with `REPOS_STATUS_JOBS`.

```bash
repos status                      # current state, fast
repos status --all                # also scan every local branch for merged ones to clear
REPOS_STATUS_JOBS=24 repos status # more concurrency
```

**Shows:**
- Repos not on main/master branch, with the branch's PR: `#46` when open, otherwise `#46 merged` or `#46 closed`. An open PR wins over older ones. Needs `gh`; if GitHub cannot be reached the status still prints, with a warning.
- `💻` after a branch that does not exist on the remote (never pushed, or deleted there). Checks the remote, falling back to local tracking refs when it is unreachable.
- Repos with uncommitted changes (on main they get their own section; off main the branch line gets a `📝 N file(s)` marker, which is why `repos clear` kept it)
- With `--all`, repos with merged branches that can be cleared (each branch needs a `git cherry`, so it is opt-in). Pairs with `repos clear --all`.
- Merge status indicators for branches (uses `git cherry` for accurate squash/rebase merge detection)

**Example output (`--all`):**
```
🔍 Checking repo status...

🌿 Not on main (3):
   📁 myapp (feature-branch) ✅ merged
   📁 scratch (work/tweak #12 merged) 💻 ✅ merged 📝 1 file(s)
   📁 another-project (hotfix #46) ⚠️ 3 unmerged commit(s)

📝 Uncommitted changes (1):
   📁 work-in-progress (main, 3 file(s))

🧹 Merged branches to clear (2) — run 'repos clear --all':
   📁 myapp (2 branch(es))
   📁 old-project (1 branch(es))
```

#### repos prs

Lists the PR for each repo in the last `repos status` snapshot. It reads the snapshot only, so it is instant but as old as the time in the heading; run `repos status` to refresh. Repos on their default branch or without a PR are left out.

**Emoji:** 🟢 GitHub would allow the merge now (approved where approval is required, no conflicts, no blocking checks), 🟡 open but not mergeable yet, ⚪ draft, 🟣 merged, 🔴 closed. Optional checks that are failing or still running do not hold back 🟢.

```
🔀 PRs in snapshot from 2026-01-02T03:04:05Z (1):

📁 [win] another-project
  🟢 Fix the login redirect
  🔗 https://github.com/owner/another-project/pull/46
  🌿 hotfix - 3 unmerged commit(s)
```

#### repos main

Switches all repositories to their main branch (main or master).

```bash
repos main
```

**Safety features:**
- Only switches repos not currently on main
- Skips repos with uncommitted changes
- Skips repos with unmerged commits (detected via `git cherry`)
- Shows summary of switched and skipped repos

**Example output:**
```
🔄 Switching repos to main branch...

✅ myapp: feature-branch → main
✅ another-project: develop → main

✅ Switched 2 repo(s) to main

⏭️  Skipped 2 repo(s):

   Uncommitted changes:
      work-in-progress (feature-x)

   Unmerged commits:
      new-feature (feature-y, 3 commit(s))
```

#### repos clear

Cleans up the branch each repo is currently on. Repos already sitting on main/master are skipped immediately, so the pass stays fast on large repos with many stale branches. Uses `git cherry` to detect merges, which correctly handles squash and rebase merges (not just fast-forward merges).

For a repo on a non-default branch, if that branch has no uncommitted tracked changes and no unmerged work authored by you, it switches to main, deletes the branch, and pulls. Other local branches are left untouched — clear only ever acts on the current branch.

Repos are processed concurrently (16 workers by default; override with `REPOS_CLEAR_JOBS`), since each acts only on its own working tree.

```bash
repos clear                      # current branch only (fast, default)
repos clear --all                # also sweep every other local branch in every repo
REPOS_CLEAR_JOBS=24 repos clear  # more concurrency
```

Pass `--all` to restore the full sweep: repos already on main are no longer skipped, and after handling the current branch it deletes every other merged local branch too. This is slower on large repos with many branches, which is why it is opt-in.

**Safety features:**
- Never deletes main or master branches
- Only deletes a branch when it holds no unmerged work of yours (detected via `git cherry`)
- Without `--all`, skips repos already on the default branch without inspecting any branches
- Skips repos with uncommitted tracked changes rather than switching away from them
- Says why each off-main branch was kept (uncommitted changes, or unmerged commits of yours)

**Example output:**
```
🗑️  Clearing the current branch where it holds no unmerged work of yours...

📁 myapp
   🔄 Switched: feature/old-feature → main
   ✅ Deleted: feature/old-feature (merged)
📁 scratch
   ⏭️  Kept: work/tweak (uncommitted changes)
📁 another-project
   ⏭️  Kept: hotfix (unmerged commits of yours)

✅ Deleted 1 branch(es)
```

#### repos help

Displays help information for the repos command.

```bash
repos help
```

### Tab Completion

The `repos` command supports fzf-powered tab completion:

```bash
# Complete subcommands
repos <TAB>
# Shows: ls, find, status, fetch, main, clear, reset, code, edit, ide, cmd, cd, resolve, claude, view, work, cache, help

# Fuzzy-find repo for ls/find/code/edit/ide/cmd/cd/resolve/claude/view commands
repos code <TAB>
# Opens fzf picker with directory preview; completes to root:relpath, e.g. wsl:am-ui-applications
```

#### repos code

Opens VS Code in a matching repository.

```bash
repos code [search]
```

**Parameters:**
- `search` - Repository name or partial match; omit (or pass `.`) to open the repo you are in

**Example:**
```bash
repos code myapp
# Opens VS Code in the matching repository
```

A Windows copy opens in Windows VS Code; a WSL copy opens through the WSL `code` launcher (Remote - WSL).

#### repos ide

Opens a matching repository's solution file in Visual Studio. `repos vs` is an alias. Prefers the `REPO_PREFER_WINDOWS_APPS` copy.

```bash
repos ide [search]
```

**Parameters:**
- `search` - Repository name or partial match; omit (or pass `.`) to open the repo you are in

**Example:**
```bash
repos ide documents
# 🏗️  Opening Quartex.Documents.Service.sln in Visual Studio...
```

**Solution discovery:**
- Looks for `*.sln` and `*.slnx` in the repository root first
- If the root has none, searches up to three levels deep, which covers repos such as `qts-assets` and `qts-clients` that nest their solution
- Reports the candidates and exits if more than one solution matches, or if the repository has none

**Requirements:**
- Visual Studio must be installed. The IDE is located with `vswhere.exe -latest -prerelease`, so the newest install wins, including a prerelease or Insiders build. Where `vswhere.exe` is missing, the solution is opened via its Windows file association instead.

**Notes:**
- The launch is backgrounded so the shell returns immediately, but deliberately not fully detached: `setsid` tears down the WSL interop relay and Windows kills `devenv.exe` along with it.

#### repos cmd

Opens a WSL window in a matching repository (via `wsl.exe --cd`, so WSL copies work too).

```bash
repos cmd [search]
```

**Parameters:**
- `search` - Repository name or partial match

**Example:**
```bash
repos cmd myapp
# Opens WSL window in the matching repository
```

#### repos view

Opens a matching repository in GitHub Desktop. Prefers the `REPO_PREFER_WINDOWS_APPS` copy; `repos work` does the same for its VS Code window.

```bash
repos view [search]
```

**Parameters:**
- `search` - Repository name or partial match; omit (or pass `.`) to open the repo you are in

**Example:**
```bash
repos view myapp
# Opens the matching repository in GitHub Desktop

repos view
# Opens the current repository (from any subfolder) in GitHub Desktop
```

**Requirements:**
- GitHub Desktop must be installed
- The repository must have a remote configured

**Use cases:**
- Quick access to GitHub Desktop for PR reviews
- Viewing commit history and diffs visually
- Managing branches through a GUI

#### repos cd

Changes directory (pushd) into a matching repository. In an interactive shell this changes the current directory; when run from the `repos` executable (non-interactive) it prints the resolved path instead. Entering an archived repo prints a 🔒 readonly warning.

```bash
repos cd [search]
```

**Example:**
```bash
repos cd myapp
# 📂 [win] quartex-services/myapp   (pushd into the matching repository)
```

#### repos resolve

Prints the absolute path of the single repository matching a search term, for use in command substitution. When nothing matches locally it falls back to a GitHub search across the configured owners.

```bash
repos resolve [search]
```

**Example:**
```bash
cd "$(repos resolve myapp)"
# → /mnt/c/Code/quartex-services/myapp
```

#### repos claude

Opens Claude Code in a matching repository via the `cc` shell function, so it gets the same tmux handling: a new `cc-<folder>` session outside tmux, the current pane inside it. `repos cc` is an alias. Needs an interactive shell, since `cc` is a shell function.

```bash
repos claude [search]
```

**Parameters:**
- `search` - Repository name or partial match; omit (or pass `.`) to open the repo you are in

**Example:**
```bash
repos claude myapp
# Opens Claude Code in the matching repository
```

#### repos work

Opens both VS Code and GitHub Desktop for a matching repository.

```bash
repos work [search]
```

**Example:**
```bash
repos work myapp
# Opens GitHub Desktop and VS Code for the matching repository
```

## Git Worktree Management

Git worktrees allow you to have multiple working directories for a single repository, making it easy to work on multiple branches simultaneously.

### gwt_usage

Displays usage information for git worktree commands.

```bash
gwt_usage
# or
gwt help
```

### gwt

Main command for managing git worktrees.

```bash
gwt [cmd] [branch]
gwt [cmd] [repo] [branch]
```

**Commands:**

#### List current worktrees
```bash
gwt
```
Shows all worktrees for the current repository.

#### Change to worktree home directory
```bash
gwt cd
```
Changes directory to `$WORKTREE_HOME`.

#### List all worktrees in workspace
```bash
gwt ls
```
Shows all worktrees across all repositories in your workspace.

**Note:** Folders prefixed with `_` are excluded from listing.

**Example output:**
```
📂 Worktrees in /mnt/c/Code/workspace:
  📁 myapp-feature-123
     └─ 🔗 myapp  🌿 feature/ticket-123
  📁 myapp-hotfix
     └─ 🔗 myapp  🌿 hotfix/critical-bug
```

#### Create worktree
```bash
gwt add [branch]           # Default (uses repo name as folder)
gwt add -b [branch]        # Tagged (uses repo-branch as folder)
```
Creates a new worktree for the specified branch.

**Folder naming:**
- Without `-b`: Uses repo name only (e.g., `myapp`)
- With `-b`: Uses repo-branch format (e.g., `myapp-new-feature`)
- If a worktree already exists for that branch, automatically uses tagged format

**Auto-fetch:**
Before creating a worktree, the command automatically fetches and pulls latest changes from the remote.

**Auto-switching:**
If the main repo is currently on the branch you're creating a worktree for (with uncommitted changes), the command will fail and ask you to commit or stash first. If clean, it auto-switches the main repo to main/master.

**Example:**
```bash
# From within a repository
cd /mnt/c/Code/myapp
gwt add feature/new-feature
# Creates: /mnt/c/Code/workspace/myapp

gwt add -b feature/another-feature
# Creates: /mnt/c/Code/workspace/myapp-another-feature
```

**With repository search:**
```bash
# From anywhere
gwt add myapp feature/new-feature
gwt add myapp -b feature/another-feature
```

#### Dry-run worktree add
```bash
gwt hadd [branch]           # Preview the add command (default folder)
gwt hadd -b [branch]        # Preview the add command (tagged folder)
```
Prints the `git worktree add` command that would be executed, without actually creating the worktree. Useful for verifying paths and flags before committing to a worktree.

**With repository search:**
```bash
gwt hadd myapp feature/new-feature
gwt hadd myapp -b feature/another-feature
```

**Example output:**
```
🔍 Dry-run: would execute:
   git worktree prune
   git worktree add "C:\Code\workspace\myapp" feature/new-feature
```

#### Remove worktree
```bash
gwt rm              # Remove default worktree (repo name folder)
gwt rm [branch]     # Remove tagged worktree (repo-branch folder)
```
Deletes the specified worktree.

**Example:**
```bash
# From within a repository
gwt rm                    # Removes /workspace/myapp
gwt rm feature/old-feature  # Removes /workspace/myapp-old-feature

# From anywhere (with repo search)
gwt rm myapp             # Removes default worktree
gwt rm myapp old-feature # Removes tagged worktree
```

#### Open worktree in VS Code
```bash
gwt edit [branch]          # Open existing or create new worktree
gwt code [branch]          # Synonym for edit
```
Opens a worktree in VS Code. If a branch is specified and no worktree exists, creates one first.

**Example:**
```bash
# Open existing default worktree
gwt edit

# Create worktree for branch and open in VS Code
gwt edit feature/new-ui

# Same as above (code is a synonym for edit)
gwt code feature/new-ui
```


#### Create and open in Claude Code
```bash
gwt claude [branch]         # Default (uses repo name as folder)
gwt claude -b [branch]      # Tagged (uses repo-branch as folder)
```
Creates a worktree and immediately opens it in Claude Code.

**Example:**
```bash
gwt claude feature/refactor-api
# Creates worktree and runs: claude /mnt/c/Code/workspace/myapp

gwt claude -b feature/refactor-api
# Creates worktree and runs: claude /mnt/c/Code/workspace/myapp-refactor-api
```

#### Clear all worktrees
```bash
gwt clear
```
Removes all worktrees from the workspace directory.

**Example:**
```bash
gwt clear
# Output:
# 🗑️  Found 5 folder(s) in /mnt/c/Code/workspace:
# myapp-feature-1
# myapp-feature-2
# other-feature
#
# Remove all worktrees? [y/N] y
# 🔄 Processing: myapp-feature-1
#   ✅ Removing from: myapp
```

**Safety features:**
- Prompts for confirmation before removing
- Only removes valid git worktrees
- Skips non-worktree directories
- Folders prefixed with `_` are excluded from clearing

#### Group add worktrees
```bash
gwt gadd <group> <branch>        # Default folder naming
gwt gadd <group> <branch> -b     # Tagged folder naming (repo-branch)
```
Creates worktrees for all repositories in a named group.

**Example:**
```bash
gwt gadd platform feature/add-logging
# Creates worktrees for every repo in the "platform" group

gwt gadd platform feature/add-logging -b
# Same, but uses repo-branch folder naming
```

### Repo Groups Configuration

Groups are defined in `$REPO_GROUPS` (default: `~/.local/state/repos/repos-groups.cfg`).

**Format:**
```
group=repo1,repo2,repo3
```

**Example `repos-groups.cfg`:**
```
platform=api-gateway,auth-service,user-service
frontend=web-app,admin-panel,shared-components
```

## Worktree Naming Convention

Worktrees can be named in two ways:

### Default
```
{project}
```
Uses just the repository name as the folder name.

**Example:**
- Repo: `myapp` → Worktree: `myapp`

### Tagged (with -b flag)
```
{project}-{tag}
```
Uses repository name plus branch tag.

**Examples:**
- Repo: `myapp`, Branch: `feature/new-ui` → Worktree: `myapp-new-ui`
- Repo: `company-myapp`, Branch: `hotfix/bug-123` → Worktree: `myapp-bug-123`

**Note:** If a worktree already exists for that branch, the tagged format is used automatically.

Where:
- `project` is the repository name (shortened if it contains hyphens)
- `tag` is the last component of the branch name

## Workflow Examples

### Multi-feature development
```bash
# Start work on two features simultaneously
cd /mnt/c/Code/myapp
gwt add feature/user-auth
gwt add feature/admin-panel

# Work in both
cd /mnt/c/Code/workspace/myapp-user-auth
# ... make changes ...

cd /mnt/c/Code/workspace/myapp-admin-panel
# ... make changes ...
```

### Quick PR review
```bash
# Create worktree, open in editor
gwt code pr/review-changes

# When done reviewing
gwt rm pr/review-changes
```

### Maintenance workflow
```bash
# Update repository cache weekly
repos cache

# Fetch all repos daily
repos fetch

# Check repo status
repos status

# Switch all repos to main
repos main

# Clean up merged branches
repos clear   # Delete them

# Clean up old worktrees
gwt ls        # Review what's there
gwt clear     # Remove all if needed
```

## Usage Tips

1. **Repository Cache**: Run `repos cache` after adding new repositories
2. **Daily Updates**: Add `repos fetch` to your startup script for automatic updates
3. **Repository Management**: Use `repos status` to check all repos, `repos main` to switch to main branches
4. **Branch Cleanup**: Use `repos clear` to delete merged branches
5. **Worktree Cleanup**: Periodically run `gwt ls` to review and `gwt clear` to clean up
6. **Naming Strategy**: Use default worktrees for main work, tagged (-b) for multiple branches
7. **Branch Search**: When using `gwt add [repo] [branch]`, only one matching repo should exist
8. **Quick Access**: Use `gwt code` or `gwt claude` for immediate editor integration
9. **Daily Reset**: Use `repos reset` for a one-command fetch + clear + status
10. **Group Worktrees**: Define repo groups in `repos-groups.cfg` and use `gwt gadd` to create worktrees for all repos in a group at once

## Workspace Management

Workspaces are standalone directories in `$WORKSPACE_HOME` (default: `C:\Code\workspaces`). Unlike worktrees (which are linked to a git repo's working tree), workspaces are independent folders — useful for multi-repo projects, monorepos, or custom setups.

### gws

Main command for managing workspaces.

```bash
gws [cmd] [workspace]
```

**Commands:**

| Command | Description |
|---------|-------------|
| `gws cd <workspace>` | pushd into matching workspace |
| `gws cc <workspace>` | Open Claude Code in matching workspace via the `cc` shell function, so it gets the same tmux handling. `gws claude` is an alias. Needs an interactive shell |
| `gws edit <workspace>` | Open VS Code in matching workspace |
| `gws code <workspace>` | Synonym for `edit` |
| `gws cmd <workspace>` | Open WSL window in matching workspace |
| `gws help` | Show help message |

**Workspace matching:** Searches by partial name. Errors if zero or multiple matches are found.

**Example:**
```bash
gws cd platform
# pushd into the workspace matching "platform"

gws cc my-project
# Opens Claude Code in the matching workspace
```

### Tab Completion

The `gws` command supports fzf-powered tab completion:

```bash
# Complete subcommands
gws <TAB>
# Shows: ls, cd, cc, claude, edit, code, cmd, help

# Fuzzy-find workspace
gws cd <TAB>
# Opens fzf picker with directory preview
```

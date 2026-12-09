# Shared Agent Config

Configuration shared between **Claude Code** (`~/.claude`) and **pi-coding-agent**
(`~/.pi/agent`). Both agents are driven from one source of truth so their instructions
and skills stay in sync.

Anything specific to a single agent lives elsewhere:

- pi-only config (provider/model, extensions): [pi-coding-agent Setup](pi.md)
- Claude-only config: `dotfiles/claude/` (settings, commands)

## Layout

```
dotfiles/agents/
  sync-agents.sh    # builds both instruction files + links skills into both agents
  template.md       # the shared system-prompt source (with a {{HARNESS}} placeholder)
  skills/           # personal skills, symlinked into both agents
  hooks/            # PreToolUse guards, wired up in dotfiles/claude/settings.json
```

One directory per skill in [`dotfiles/agents/skills/`](../dotfiles/agents/skills). A skill is
discovered by being there, so the directory listing is the list.

## What `sync-agents.sh` does

Run it after editing `template.md`, or after adding/removing a personal skill:

```bash
bash agents/sync-agents.sh
```

It performs two jobs:

**1. Builds the per-agent instruction files** from `template.md`, expanding any
`@include.md` references and substituting the `{{HARNESS}}` placeholder per target:

| Output | `{{HARNESS}}` becomes |
|--------|-----------------------|
| `~/.claude/CLAUDE.md` | `Claude Code` |
| `~/.pi/agent/AGENTS.md` | `the pi-coding-agent harness` |

Both files are **auto-generated — never edit them directly.** Edit `template.md` (or the
shared work template, below) and rebuild.

**2. Symlinks skills** into both `~/.claude/skills/` and `~/.pi/agent/skills/`:

- every personal skill in `agents/skills/`, and
- every work skill in `$CLAUDE_ORG_REPO/skills/` (see below).

Personal skills are linked last, so a personal skill **overrides** a work skill of the
same name. Both agents auto-scan their home skills directory, so this is all that's
needed for a skill to be discovered (pi keeps its `skills` array in `settings.json` empty
and relies on the auto-scan).

## The shared work template

`template.md` ends with `@CLAUDE-template.md` — the AM-wide developer-experience
template, which lives in the separate **`docs-claude-helpers`** repo, not here.
`sync-agents.sh` resolves that include from `$CLAUDE_ORG_REPO` at build time, so the work
content is folded into both `CLAUDE.md` and `AGENTS.md`.

Any `@file.md` include line can take flags to tailor the included content:

```markdown
@CLAUDE-template.md --exclude "## Architecture" --swap "### Regression Testing" regression.md
```

- `--exclude "<heading>"` drops that section (heading plus everything up to the next
  heading at the same or higher level).
- `--swap "<heading>" <file.md>` replaces that section with the contents of `<file.md>`,
  which carries its own heading. The file resolves like any include (local, then
  `$CLAUDE_ORG_REPO`). If it's missing, the original section is kept with a warning.

Headings match the whole line exactly, `#` count included. Flags can repeat and mix.

> Work skills and `CLAUDE-template.md` belong to `docs-claude-helpers` and are out of
> scope for this repo — they are only *referenced*, never copied or committed here.

## Machine-specific path

One value at the top of `sync-agents.sh` is hard-coded to this machine and must be
updated on a fresh install:

- **`CLAUDE_ORG_REPO`** — the local path of your `docs-claude-helpers` clone
  (e.g. `/mnt/c/Code/_docs/docs-claude-helpers`). Provides `CLAUDE-template.md` and the
  work skills.

## Hooks

`hooks/` holds `PreToolUse` guards that stop an agent making the same mistakes repeatedly.
They are wired up per tool in `dotfiles/claude/settings.json`, and a guard rejects a call by
writing a message to stderr and exiting 2, which the agent sees in place of the tool result.
They are Claude Code hooks; pi does not run them.

| Hook | Tool | Guards against |
|------|------|----------------|
| `command-guard.sh` | `Bash` | `grep`, `find`, `docker`, `dotnet` and `pwsh` where a WSL-specific replacement is wanted, `rg -rn` (`-r` means `--replace`), `git commit` and `git push` chained in one command, unbounded `jest` runs that exhaust the VM, and any `git push` or `gh pr merge` running without approval |
| `no-comment-guard.py` | `Write`, `Edit`, `MultiEdit`, `Bash`, plus `Stop` and `SessionStart` | Claude-authored code comments. A copy of the shared guard in `docs-claude-helpers`, extended to check shell writes (see below) |
| `askuserquestion-preview-guard.sh` | `AskUserQuestion` | `preview` on an option, which swaps the free-text row for a notes field and stops the user answering in their own words |

`command-guard.sh` reads its patterns from the `RULES` array: a regex and the rejection
message, separated by a unit separator. Heredoc bodies are stripped before matching, so file
content that happens to contain `grep` does not trip a rule. Add a rule by appending to the
array. The message is the whole of the agent's feedback, so it needs to say what to run
instead, not just what was refused.

Pushes and pull request merges are not rejected but forced to an `ask` decision, so they
prompt for approval even in auto mode. The permission rule `Bash(git push:*)` only matches the
start of a command and misses `git -C <dir> push`, `git -c k=v push`, `env git push` and
chained forms; the hook matches `push` anywhere after `git`. `git stash push` is local and
is let through. `gh pr create` is let through too: the push is the review gate, so opening a
PR for already-pushed changes needs no further approval.

### Shell writes: block or check

`CLAUDE_SHELL_WRITES`, set in the `env` block of `dotfiles/claude/settings.json`, switches
how file writes made through Bash (redirection, heredocs, `tee`, `sed -i`, inline scripts)
are handled. Every hook stays registered and reads the variable, so this one value is the
whole switch. Restart Claude Code after changing it.

- **`block`** (also the behaviour when unset): `command-guard.sh` rejects shell writes outside
  `/tmp` and the scratchpad, so every write goes through `Write`/`Edit`, where the comment
  guard inspects it before it lands.
- **`check`**: shell writes run. When a command looks like a write, the comment guard's
  `PreToolUse` hook snapshots each affected git repo to a tree object, using a scratch index
  so the real index is untouched. `PostToolUse` compares the files the command changed
  against the snapshot and sends any newly added comment back to the agent. Comments that
  were already in the file don't count. `Stop` refuses to finish while a flagged comment
  remains (once only, so it cannot loop).

The `SessionStart` hook gives the agent the file-write rule for the active mode, which is why
`template.md` keeps that rule under a `### File Writes` heading that `sync-agents.sh` strips
from `CLAUDE.md`. pi has no such hooks and keeps the line.

In `check` mode, writes outside a git repo and writes by commands not recognised as writes
(builds, code generators, a script file run by name) are not checked. Snapshots add loose
objects to the repo's object store, which `git gc` cleans up.

The rejection messages and `template.md` say the same things, deliberately: the template tells
an agent the convention up front, the hook catches it when the instruction is missed.

## Install

`./install.sh` runs `sync-agents.sh` automatically after linking the
agent-specific config, so a normal install builds both instruction files and wires up all
skills. There is nothing to run by hand unless you edit `template.md` or a skill
afterwards.

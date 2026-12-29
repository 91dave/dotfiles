# Shell Preferences

Quick and easy way of adding some sensible default settings for the following programs, along with scripts and aliases for working with my preferred technologies.

- GNU Screen (Terminal Multiplexer)
- VIM (VI IMproved text editor)
- BASH (Bourne Again SHell)

## Overview

I'm a software engineer using a Windows machine, developing applications and pipelines. I use BASH on WSL2 as my primary shell, and work daily with the following technologies and providers:

- [.NET](https://dotnet.microsoft.com/)
- [Amazon Web Services](https://aws.amazon.com/)
- [GitHub](https://github.com/) and [GitHub Actions](https://docs.github.com/en/actions)
- [Kubernetes](https://kubernetes.io/)
- [Terraform](https://developer.hashicorp.com/terraform)
- [Telepresence](https://telepresence.io/)

The config files and scripts in `/dotfiles` are my basic BASH and terminal preferences. Each of the scripts in `/dotfiles/lib` provides opinionated functions and aliases for working with the associated technology in Windows.

These scripts make extensive use of natively calling `.exe` files from within WSL2, and assume the technologies are installed and configured in your windows environment. No need for things like `sudo apt install git` in WSL2 when you almost certainly have Git already installed in your windows environment!

## Getting started

These can be installed by running the following in a terminal:

```bash
cd
git clone https://github.com/91dave/bash-prefs.git
chmod +x install.sh
./install.sh
```

Additonally, you might like to use the very helpful [ANSI Code generator](https://github.com/fidian/ansi) to easily colourize output in your scripts.
```bash
curl -OL git.io/ansi
chmod 755 ansi
sudo mv ansi /usr/local/bin/
```

## Documentation

Comprehensive documentation for all helper functions and aliases is available in the [docs/](docs/) folder.

**Quick reference:**
- `aws_help` - AWS helpers
- `cc [args]` - Launch Claude Code in a dedicated tmux session named after the current folder (requires tmux). If the folder has an `AGENTS.md`, auto-creates a `CLAUDE.md` importing it (`@AGENTS.md`) and hides that bridge via the local git exclude so Claude reads the repo's agent instructions without dirtying the tree
- `agents` - Jump to any AI agent pane in any tmux session, waiting ones first. Agent hooks stamp their state onto their tmux pane, so the status bar shows which sessions need you and window tabs colour by agent state ([docs](docs/tmux.md))
- `ce <cmd>` - Container engine manager (check/fix/help)
- `dev_help` - Development helpers
- `gws <cmd>` - Workspace manager (cd/cc/edit/cmd)
- `khelp` - Kubernetes helpers
- `reload` - Reload all dotfiles without restarting shell
- `repos reset [repo|.]` - Daily refresh (fetch + clear + status), or with a target: discard changes, back to main, pull, delete branch
- `shell_help` - Shell, history and search helpers
- `tmm [folder]` - Move the current tmux session to a folder (default: the current one) and rename it to match, or open a new session there when not in tmux ([docs](docs/tmux.md#session-helpers))
- `todo <cmd>` - Simple todo list (add/done/rm/ls)
- `tphelp` - Telepresence helpers
- `tfhelp` - Terraform helpers
- `wsl_help` - WSL integration helpers
- `web <cmd>` - Web search and page fetching (search/fetch) for coding agents
- `wslexe <cmd>` - WSL interop manager (get/check/fix)
- `wsltop [-f|-q|-c]` - WSL resource overview: runtimes plus RAM and CPU, `-f` for the full report

**Configuration variables:**
- `BASH_DEBUG` - Set to enable debug output during shell loading
- `HISTORY_SEARCH` - CTRL+r interface: `default` or `fzf` (`shell_help` shows the current value)
- `SHOW_DAILY_TIPS=true` - Show daily tips on shell startup (default: true)
- `WARN_MISSING_HELPERS=true` - Warn about missing helper utilities (default: true)

See the [full documentation index](docs/README.md) for detailed guides, examples, and workflows.

## Environment

You are a model running in {{HARNESS}}, natively on Windows 11. I don't have admin rights on this machine.

- PowerShell is Windows PowerShell 5.1 (`powershell`)
- CLIs on `PATH`: `git`, `gh`, `aws` (v2), `az`, `azdo-cli`, `icepanel-cli`, `kubectl`, `dotnet`, `node`/`npm`, `python`/`pip`, `jq` and `claude-sessions`
- if a task needs a tool that isn't installed, tell me. Anything you install must work without admin rights, goes in `%LOCALAPPDATA%\Programs`, and needs my OK first
- always run `git commit` and `git push` as separate commands
- use `aws sso login` if AWS CLI commands fail with an SSO token error (it opens my browser). `AWS_PROFILE` defaults to `devops`
- the Twingate VPN is not installed, so VPC-only internal endpoints (such as `kibana-logs-query.quartex.uk`) are unreachable from this machine. For the `qtx-logs` skill, skip the local connectivity check and go straight to its curl pod fallback (`testing` kubectl context)

### Code and Commit Rules

- NEVER use comments of more than one line
- Commit message bodies are 2 lines max

### File Writes

- Always use your built-in tools for file writes and edits

@include/windows.md --exclude "## Windows-native environment"

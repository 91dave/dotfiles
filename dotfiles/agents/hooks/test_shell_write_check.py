"""Behaviour tests for the shell-write check in no-comment-guard.py. Run with: python3 test_shell_write_check.py"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-comment-guard.py")
FLAGS = ["--allow-single-line", "--no-azdo-refs"]
TWO_LINE_COMMENT = "# first comment line\n# second comment line\n"


WINDOWS_TEMP = (
    subprocess.run(["wslpath", "-u", os.environ["USERPROFILE_WIN"] + "/AppData/Local/Temp"], capture_output=True, text=True)
    .stdout.strip()
    if os.environ.get("USERPROFILE_WIN") and shutil.which("wslpath") and shutil.which("git.exe")
    else ""
)


class Session:
    def __init__(self, mode="check", root=None):
        self.state = tempfile.mkdtemp()
        self.repo = tempfile.mkdtemp(dir=root)
        self.mode = mode
        self.session_id = "session-1"
        self.calls = 0
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")

    def write(self, name, content):
        path = os.path.join(self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return path

    def commit(self, *names):
        git(self.repo, "add", *names)
        git(self.repo, "commit", "-qm", "init")

    def hook(self, event, **fields):
        payload = {"hook_event_name": event, "session_id": self.session_id, "cwd": self.repo, **fields}
        env = {**os.environ, "CLAUDE_SHELL_WRITES": self.mode, "TMPDIR": self.state}
        if self.mode is None:
            env.pop("CLAUDE_SHELL_WRITES")
        result = subprocess.run(
            [sys.executable, HOOK_PATH, *FLAGS], input=json.dumps(payload), capture_output=True, text=True, env=env
        )
        return result.stdout.strip()

    def run_bash(self, command):
        self.calls += 1
        tool_use_id = f"toolu_{self.calls}"
        tool = {"tool_name": "Bash", "tool_input": {"command": command}, "tool_use_id": tool_use_id}
        pre = self.hook("PreToolUse", **tool)
        subprocess.run(["bash", "-c", command], cwd=self.repo, check=True)
        post = self.hook("PostToolUse", **tool)
        return pre, post

    def stop(self, active=False):
        return self.hook("Stop", stop_hook_active=active)


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


def blocked(output):
    return bool(output) and json.loads(output).get("decision") == "block"


def heredoc_into(name, body):
    return f"cat > {name} <<'EOF'\n{body}EOF"


def test_heredoc_adding_multi_line_comment_is_flagged_after_the_command():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    _, post = session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
    assert blocked(post), post
    reason = json.loads(post)["reason"]
    assert "app.py" in reason and "first comment line" in reason


def test_pre_hook_never_blocks_a_shell_write_in_check_mode():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    pre, _ = session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
    assert pre == "", pre


def test_existing_comment_moved_by_sed_is_not_flagged():
    session = Session()
    session.write("app.py", TWO_LINE_COMMENT + "x = 1\n")
    session.commit("app.py")
    _, post = session.run_bash("sed -i 's/x = 1/y = 2/' app.py")
    assert post == "", post


def test_new_untracked_file_with_comment_is_flagged():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    _, post = session.run_bash(heredoc_into("new.py", "y = 2\n" + TWO_LINE_COMMENT))
    assert blocked(post), post


def test_comment_in_untracked_file_that_predates_the_command_is_not_flagged():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    session.write("draft.py", TWO_LINE_COMMENT + "z = 3\n")
    _, post = session.run_bash("echo 'w = 4' >> draft.py")
    assert post == "", post


def test_single_line_comment_is_allowed_by_flag():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    _, post = session.run_bash("echo '# one line' >> app.py")
    assert post == "", post


def test_prose_file_is_not_checked():
    session = Session()
    session.write("README.md", "hi\n")
    session.commit("README.md")
    _, post = session.run_bash(heredoc_into("README.md", "hi\n" + TWO_LINE_COMMENT))
    assert post == "", post


def test_command_that_writes_no_file_takes_no_snapshot():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    session.run_bash("ls; true")
    snapshot_root = os.path.join(session.state, "claude-shell-writes")
    snapshots = [name for _, _, files in os.walk(snapshot_root) for name in files if name.startswith("toolu_")]
    assert snapshots == [], snapshots


def test_writes_by_a_command_not_detected_as_a_write_are_not_checked():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.write("gen.sh", "printf 'y = 2\\n# a\\n# b\\n' > generated.py\n")
    session.commit("app.py", "gen.sh")
    _, post = session.run_bash("bash gen.sh")
    assert post == "", post


def test_block_mode_leaves_bash_to_the_command_guard():
    session = Session(mode="block")
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    pre, post = session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
    assert pre == "" and post == "", (pre, post)
    assert session.stop() == ""


def test_unset_mode_behaves_as_block():
    session = Session(mode=None)
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    pre, post = session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
    assert pre == "" and post == "", (pre, post)


def test_stop_blocks_while_flagged_comment_remains():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
    output = session.stop()
    assert blocked(output), output
    assert "app.py" in json.loads(output)["reason"]


def test_stop_passes_once_flagged_comment_is_removed():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
    session.write("app.py", "x = 1\n")
    assert session.stop() == ""


def test_stop_does_not_loop_when_already_continuing_from_a_stop_hook():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
    assert session.stop(active=True) == ""


def test_outside_a_git_repo_fails_open():
    session = Session()
    plain = tempfile.mkdtemp()
    session.repo = plain
    pre, post = session.run_bash(heredoc_into("app.py", TWO_LINE_COMMENT))
    assert pre == "" and post == "", (pre, post)


def test_write_in_repo_reached_by_cd_is_checked():
    session = Session()
    session.write("app.py", "x = 1\n")
    session.commit("app.py")
    target = session.repo
    session.repo = tempfile.mkdtemp()
    command = f"cd {target} && " + heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT)
    _, post = session.run_bash(command)
    assert blocked(post), post


def test_windows_drive_repos_use_windows_git_whose_index_stat_cache_matches():
    if not WINDOWS_TEMP:
        print("  (skipped: no git.exe)")
        return
    import importlib.util

    spec = importlib.util.spec_from_file_location("guard", HOOK_PATH)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    assert guard.git_command("/mnt/c/Code/repo")[0] == "git.exe"
    assert guard.git_command("/home/dave/repos/x")[0] == "git"


def test_repo_on_windows_drive_is_checked_with_windows_git():
    if not WINDOWS_TEMP or not os.path.isdir(WINDOWS_TEMP):
        print("  (skipped: no Windows drive or git.exe)")
        return
    session = Session(root=WINDOWS_TEMP)
    try:
        session.write("app.py", "x = 1\n")
        session.commit("app.py")
        subprocess.run(["git.exe", "status"], cwd=session.repo, capture_output=True)
        _, post = session.run_bash(heredoc_into("app.py", "x = 1\n" + TWO_LINE_COMMENT))
        assert blocked(post), post
        git_dir = os.path.join(session.repo, ".git")
        leftovers = [name for name in os.listdir(git_dir) if name.startswith("shell-writes-index-")]
        assert leftovers == [], leftovers
    finally:
        shutil.rmtree(session.repo, ignore_errors=True)


def test_session_start_instruction_follows_mode():
    check = json.loads(Session(mode="check").hook("SessionStart"))
    block = json.loads(Session(mode="block").hook("SessionStart"))
    check_text = check["hookSpecificOutput"]["additionalContext"]
    block_text = block["hookSpecificOutput"]["additionalContext"]
    assert "allowed" in check_text, check_text
    assert "Write" in block_text and check_text != block_text, block_text


def test_write_tool_check_is_unchanged_in_check_mode():
    session = Session()
    path = session.write("app.py", "x = 1\n")
    output = session.hook(
        "PreToolUse", tool_name="Write", tool_input={"file_path": path, "content": "x = 1\n" + TWO_LINE_COMMENT}
    )
    assert json.loads(output)["hookSpecificOutput"]["permissionDecision"] == "deny", output


def main():
    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_") and callable(fn)]
    failures = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as error:
            failures += 1
            print(f"FAIL {name}: {error!r}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()

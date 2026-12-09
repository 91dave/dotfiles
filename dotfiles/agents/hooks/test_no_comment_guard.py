"""Behaviour tests for no-comment-guard.py. Run with: python3 hooks/test_no_comment_guard.py"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HOOK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-comment-guard.py")

os.environ["CLAUDE_SHELL_WRITES"] = "block"


def load_guard():
    spec = importlib.util.spec_from_file_location("guard", HOOK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load_guard()


def on_write(file_path, content):
    return guard.added_comments("Write", {"file_path": file_path, "content": content})


def on_edit(file_path, old_string, new_string):
    return guard.added_comments("Edit", {"file_path": file_path, "old_string": old_string, "new_string": new_string})


def on_multi_edit(file_path, edits):
    return guard.added_comments("MultiEdit", {"file_path": file_path, "edits": edits})


def on_edit_allow_single(file_path, old_string, new_string):
    return guard.added_comments(
        "Edit", {"file_path": file_path, "old_string": old_string, "new_string": new_string}, allow_single_line=True
    )


def on_write_allow_single(file_path, content):
    return guard.added_comments("Write", {"file_path": file_path, "content": content}, allow_single_line=True)


def on_edit_no_azdo(file_path, old_string, new_string):
    return guard.added_comments(
        "Edit",
        {"file_path": file_path, "old_string": old_string, "new_string": new_string},
        no_azdo_refs=True,
    )


def on_write_no_azdo(file_path, content):
    return guard.added_comments("Write", {"file_path": file_path, "content": content}, no_azdo_refs=True)


def on_edit_no_azdo_allow_single(file_path, old_string, new_string):
    return guard.added_comments(
        "Edit",
        {"file_path": file_path, "old_string": old_string, "new_string": new_string},
        allow_single_line=True,
        no_azdo_refs=True,
    )


results = []


def expect(name, condition):
    results.append((name, bool(condition)))


expect("c_style_line_comment_flagged", on_edit("Service.cs", "", "// explain the thing") )
expect("c_style_block_comment_flagged", on_write("Service.cs", "/* header */\nint x = 1;"))
expect("c_style_code_only_allowed", not on_edit("Service.cs", "", "var total = orders.Count;"))
expect("c_style_trailing_comment_allowed", not on_edit("Service.cs", "", "DoWork(); // trailing not full line"))
expect("c_style_backlog_ref_allowed", not on_edit("Service.cs", "", "// AB#12345 workaround for upstream defect"))
expect("c_style_moved_comment_allowed", not on_edit("Service.cs", "// kept note", "// kept note\nDoWork();"))
expect("c_style_hash_directive_not_allowed", on_edit("Service.cs", "", "// type: coerced to int here"))

expect("yaml_hash_comment_flagged", on_edit("ci.yml", "", "# run the unit tests before packaging"))
expect("yaml_code_only_allowed", not on_edit("ci.yml", "", "runs-on: ubuntu-latest"))
expect("yaml_backlog_ref_allowed", not on_edit("ci.yml", "", "# AB#999 pin until action is fixed"))
expect("yaml_doc_separator_allowed", not on_edit("values.yaml", "", "---"))

expect("python_hash_comment_flagged", on_edit("build.py", "", "# increment the counter"))
expect("python_shebang_allowed", not on_edit("deploy.sh", "", "#!/usr/bin/env bash"))
expect("python_noqa_allowed", not on_edit("build.py", "", "import os  # noqa"))
expect("python_coding_allowed", not on_edit("build.py", "", "# -*- coding: utf-8 -*-"))
expect("python_type_directive_allowed", not on_edit("build.py", "", "# type: ignore"))

expect("terraform_hash_comment_flagged", on_edit("main.tf", "", "# provision the bucket"))
expect("terraform_c_line_comment_flagged", on_edit("main.tf", "", "// provision the bucket"))
expect("terraform_c_block_comment_flagged", on_write("main.tf", "/* provision */\nbucket = \"x\""))
expect("terraform_backlog_ref_allowed", not on_edit("main.tf", "", "# AB#123 workaround for provider bug"))
expect("toml_hash_comment_flagged", on_edit("pyproject.toml", "", "# tooling config"))

expect("markdown_not_guarded", not on_edit("README.md", "", "# Heading\n<!-- note -->"))
expect("unknown_extension_not_guarded", not on_edit("data.csv", "", "# not code"))

expect("multi_edit_flags_comment_in_any_edit", on_multi_edit("Service.cs", [
    {"old_string": "", "new_string": "var a = 1;"},
    {"old_string": "", "new_string": "// sneaky comment"},
]))

expect("allow_single_permits_lone_line_comment", not on_edit_allow_single("Service.cs", "", "// explain the thing"))
expect("allow_single_permits_lone_hash_comment", not on_edit_allow_single("build.py", "", "# explain the thing"))
expect("allow_single_blocks_stacked_line_comments", on_edit_allow_single("Service.cs", "", "// line one\n// line two"))
expect("allow_single_blocks_block_comment", on_write_allow_single("Service.cs", "/* header */\n* body\nint x = 1;"))
expect("allow_single_permits_separated_singles", not on_write_allow_single(
    "Service.cs", "// first\nint a = 1;\n// second\nint b = 2;"))
expect("allow_single_still_flags_multiline_run", on_write_allow_single(
    "Service.cs", "// ok single\nint a = 1;\n// run start\n// run end"))

BLOCK = "/* this comment\n   spans several\n   lines */\nint x = 1;"
expect("block_continuation_lines_counted", len(on_write("Service.cs", BLOCK)) == 3)
expect("block_reports_continuation_text", "spans several" in on_write("Service.cs", BLOCK))
expect("allow_single_blocks_multiline_block", on_write_allow_single("Service.cs", BLOCK))
expect("single_line_block_not_treated_as_run", len(on_write("Service.cs", "/* one liner */\nint x = 1;")) == 1)
expect("allow_single_permits_single_line_block", not on_write_allow_single("Service.cs", "/* one liner */\nint x = 1;"))
expect("code_after_block_close_not_flagged", len(on_write(
    "Service.cs", "/* open\n close */\nDoWork(); // trailing")) == 2)


expect("no_azdo_blocks_c_line_comment_ref", on_edit_no_azdo("Service.cs", "", "// AB#12345 workaround"))
expect("no_azdo_blocks_hash_comment_ref", on_edit_no_azdo("ci.yml", "", "# AB#999 pin until fixed"))
expect("no_azdo_blocks_terraform_ref", on_edit_no_azdo("main.tf", "", "# AB#123 provider bug"))
expect("no_azdo_blocks_lowercase_ref", on_edit_no_azdo("Service.cs", "", "// ab#12345 note"))
expect("no_azdo_blocks_trailing_c_comment", on_edit_no_azdo("Service.cs", "", "DoWork(); // AB#12345 fix"))
expect("no_azdo_blocks_trailing_hash_comment", on_edit_no_azdo("build.py", "", "x = 1  # AB#7"))
expect("no_azdo_blocks_inline_block_comment", on_edit_no_azdo("Service.cs", "", "int x = 1; /* AB#7 */"))
expect("no_azdo_blocks_ref_on_block_continuation", on_write_no_azdo(
    "Service.cs", "/* note\n   see AB#12 */\nint x = 1;"))
expect("no_azdo_overrides_allow_single", on_edit_no_azdo_allow_single("Service.cs", "", "// AB#12345 note"))
expect("no_azdo_still_flags_plain_comment", on_edit_no_azdo("Service.cs", "", "// explain the thing"))

expect("no_azdo_allows_bare_ab_hash", not on_edit_no_azdo("Service.cs", "", "// AB# see the board"))
expect("no_azdo_allows_non_numeric_ref", not on_edit_no_azdo("Service.cs", "", "// AB#abc placeholder"))
expect("no_azdo_ignores_string_literal_ref", not on_edit_no_azdo("Service.cs", "", "var s = \"see AB#123\";"))
expect("no_azdo_ignores_url_in_string", not on_edit_no_azdo("Service.cs", "", "var url = \"http://x/AB#12\";"))
expect("no_azdo_ignores_quoted_ref_in_python", not on_edit_no_azdo("build.py", "", "label = 'AB#12'"))
expect("no_azdo_ignores_quoted_ref_before_comment", not on_edit_no_azdo(
    "build.py", "", "label = 'AB#12'  # set the label"))
expect("no_azdo_leaves_existing_ref_alone", not on_edit_no_azdo(
    "Service.cs", "// AB#1 known bug", "// AB#1 known bug\nDoWork();"))
expect("no_azdo_ignores_unguarded_extension", not on_edit_no_azdo("README.md", "", "<!-- AB#123 -->"))


def on_edit_extensionless_on_disk(shebang, new_string):
    handle = tempfile.NamedTemporaryFile("w", suffix="", delete=False)
    handle.write(shebang + "\n")
    handle.close()
    try:
        return guard.added_comments(
            "Edit", {"file_path": handle.name, "old_string": "", "new_string": new_string}
        )
    finally:
        os.unlink(handle.name)


expect("shebang_bash_extensionless_flagged", on_write("claude-sessions", "#!/bin/bash\n# one\n# two\ncode=1"))
expect("shebang_env_bash_extensionless_flagged", on_write("mytool", "#!/usr/bin/env bash\n# one\n# two\ncode=1"))
expect("shebang_python_extensionless_flagged", on_write("mytool", "#!/usr/bin/env python3\n# one\n# two\nx = 1"))
expect("shebang_bash_extensionless_code_only_allowed", not on_write("claude-sessions", "#!/bin/bash\ncode=1"))
expect("extensionless_no_shebang_not_guarded", not on_write("plainfile", "# one\n# two\nx"))
expect("shebang_node_extensionless_c_guarded", on_write("clitool", "#!/usr/bin/env node\n// a\n// b"))
expect("shebang_pwsh_extensionless_guarded", on_write("tool", "#!/usr/bin/env pwsh\n# a\n# b"))
expect("shebang_extensionless_edit_reads_disk", on_edit_extensionless_on_disk("#!/bin/bash", "# c1\n# c2"))
expect("allow_single_extensionless_shebang_permits_single", not on_write_allow_single(
    "claude-sessions", "#!/bin/bash\n# single explanation\ncode=1"))
expect("allow_single_extensionless_shebang_blocks_run", on_write_allow_single(
    "claude-sessions", "#!/bin/bash\n# run one\n# run two\ncode=1"))


def on_edit_no_trailing(file_path, old_string, new_string):
    return guard.added_comments(
        "Edit",
        {"file_path": file_path, "old_string": old_string, "new_string": new_string},
        no_trailing_comments=True,
    )


expect("powershell_hash_comment_flagged", on_edit("Deploy.ps1", "", "# explain the thing"))
expect("powershell_block_comment_flagged", on_write("Deploy.psm1", "<# explain\n   more #>\n$x = 1"))
expect("powershell_requires_allowed", not on_edit("Deploy.ps1", "", "#Requires -Version 5.1"))
expect("powershell_code_only_allowed", not on_edit("Deploy.ps1", "", "$total = $orders.Count"))

expect("dockerfile_comment_flagged", on_write("Dockerfile", "# install deps\nRUN apt-get update"))
expect("dockerfile_suffixed_comment_flagged", on_write("Dockerfile.ci", "# install deps\nFROM x"))
expect("dockerfile_syntax_directive_allowed", not on_write("Dockerfile", "# syntax=docker/dockerfile:1\nFROM x"))
expect("dockerfile_hadolint_allowed", not on_edit("Dockerfile", "", "# hadolint ignore=DL3008"))
expect("makefile_comment_flagged", on_edit("Makefile", "", "# build the thing"))
expect("editorconfig_comment_flagged", on_edit(".editorconfig", "", "# tabs for makefiles"))
expect("env_file_comment_flagged", on_edit(".env.local", "", "# local override"))
expect("gitignore_comment_flagged", on_edit(".gitignore", "", "# ignore build output"))
expect("nested_gitignore_comment_flagged", on_write("src/.gitignore", "# generated\nbin/"))
expect("suffixed_gitignore_comment_flagged", on_edit("Python.gitignore", "", "# byte-compiled files"))
expect("gitignore_pattern_only_allowed", not on_edit(".gitignore", "", "bin/"))

expect("sql_line_comment_flagged", on_edit("proc.sql", "", "-- pull the active rows"))
expect("sql_block_comment_flagged", on_write("proc.sql", "/* pull rows */\nSELECT 1"))
expect("sql_code_only_allowed", not on_edit("proc.sql", "", "SELECT Id FROM Assets"))

expect("go_comment_flagged", on_edit("main.go", "", "// explain the thing"))
expect("go_build_directive_allowed", not on_edit("main.go", "", "//go:build linux"))
expect("java_comment_flagged", on_edit("Service.java", "", "// explain the thing"))
expect("ruby_comment_flagged", on_edit("deploy.rb", "", "# explain the thing"))
expect("css_block_comment_flagged", on_write("site.css", "/* layout */\nbody { margin: 0; }"))
expect("scss_line_comment_flagged", on_edit("site.scss", "", "// layout"))
expect("graphql_comment_flagged", on_edit("schema.graphql", "", "# the asset type"))

expect("xml_comment_flagged", on_edit("app.xml", "", "<!-- explain the thing -->"))
expect("csproj_comment_flagged", on_write("Api.csproj", "<!-- pinned for now -->\n<Project />"))
expect("csproj_code_only_allowed", not on_edit("Api.csproj", "", "<TargetFramework>net10.0</TargetFramework>"))
expect("html_comment_flagged", on_edit("index.html", "", "<!-- explain the thing -->"))
expect("razor_comment_flagged", on_edit("View.cshtml", "", "@* explain the thing *@"))
expect("vue_comment_flagged", on_edit("App.vue", "", "// explain the thing"))
expect("html_url_text_not_flagged", not on_edit("index.html", "", "<p>See http://example.com</p>"))

expect("loose_copyright_flagged", on_edit("Service.cs", "", "// Copyright of this data belongs to the tenant"))
expect("anchored_copyright_allowed", not on_edit("Service.cs", "", "// Copyright 2026 AM"))
expect("loose_pragma_flagged", on_edit("Service.cs", "", "// pragmatic shortcut here"))
expect("loose_type_directive_flagged", on_edit("build.py", "", "# the type: of thing we skip"))
expect("loose_noqa_prose_flagged", on_edit("build.py", "", "# there is no noqa needed here"))
expect("inheritdoc_flagged", on_edit("Service.cs", "", "/// <inheritdoc cref=\"IThing\"/>"))
expect("xmldoc_summary_flagged", on_edit("Service.cs", "", "/// <summary>Does the thing.</summary>"))
expect("auto_generated_header_allowed", not on_edit("Service.cs", "", "// <auto-generated />"))
expect("eslint_disable_allowed", not on_edit("app.ts", "", "// eslint-disable-next-line no-console"))

expect("duplicate_of_existing_comment_flagged", on_edit(
    "Service.cs", "// kept note", "// kept note\n// kept note\nDoWork();"))
expect("moved_comment_still_allowed", not on_edit("Service.cs", "// kept note", "// kept note\nDoWork();"))

expect("no_trailing_flags_c_trailing", on_edit_no_trailing("Service.cs", "", "DoWork(); // set the flag"))
expect("no_trailing_flags_inline_block", on_edit_no_trailing("Service.cs", "", "int x = 1; /* why */"))
expect("no_trailing_flags_jsx_comment", on_edit_no_trailing("App.tsx", "", "{/* explain the thing */}"))
expect("no_trailing_flags_hash_trailing", on_edit_no_trailing("build.py", "", "x = 1  # set x"))
expect("no_trailing_flags_yaml_trailing", on_edit_no_trailing("ci.yml", "", "runs-on: ubuntu-latest # pinned"))
expect("no_trailing_allows_noqa", not on_edit_no_trailing("build.py", "", "import os  # noqa"))
expect("no_trailing_allows_shebang", not on_edit_no_trailing("deploy.sh", "", "#!/usr/bin/env bash"))
expect("no_trailing_allows_code_only", not on_edit_no_trailing("Service.cs", "", "var total = orders.Count;"))
expect("no_trailing_ignores_hash_in_string", not on_edit_no_trailing("build.py", "", "colour = '#fff'"))
expect("no_trailing_ignores_hash_without_space", not on_edit_no_trailing("ci.yml", "", "image: repo/app:tag#sha"))
expect("no_trailing_ignores_url_in_template", not on_edit_no_trailing("app.ts", "", "const u = `http://${host}`;"))
expect("no_trailing_ignores_unquoted_scheme", not on_edit_no_trailing("app.ts", "", "await get(https://x);"))
expect("no_trailing_ignores_quoted_url", not on_edit_no_trailing("Service.cs", "", "var u = \"http://x\";"))
expect("no_trailing_ignores_yaml_separator", not on_edit_no_trailing("values.yaml", "", "---"))
expect("no_trailing_survives_allow_single", guard.added_comments(
    "Edit",
    {"file_path": "Service.cs", "old_string": "", "new_string": "DoWork(); // set the flag"},
    allow_single_line=True,
    no_trailing_comments=True,
))


expect("no_trailing_ignores_block_closer_in_web_script", not on_edit_no_trailing(
    "App.vue", "", "while (i-->0) { step(); }"))
expect("no_trailing_ignores_arrow_text_in_html", not on_edit_no_trailing(
    "index.html", "", "<p>input --> output</p>"))
expect("no_trailing_ignores_block_closer_in_razor_markup", not on_edit_no_trailing(
    "View.cshtml", "", "<span>a --> b</span>"))


def on_bash(command):
    return guard.shell_file_edits({"command": command})


expect("bash_redirect_creates_file_flagged", on_bash("echo 'x = 1' > src/build.py"))
expect("bash_append_redirect_flagged", on_bash("echo 'note' >> README.md"))
expect("bash_quoted_target_flagged", on_bash("cat other.cs > \"src/My Service.cs\""))
expect("bash_bare_ampersand_redirect_flagged", on_bash("dotnet build &> build.log"))
expect("bash_tee_to_file_flagged", on_bash("dotnet build | tee build.log"))
expect("bash_sed_in_place_flagged", on_bash("sed -i 's/a/b/' src/Service.cs"))
expect("bash_sed_in_place_suffix_flagged", on_bash("sed -i.bak 's/a/b/' src/Service.cs"))
expect("bash_perl_in_place_flagged", on_bash("perl -pi -e 's/a/b/' src/Service.cs"))
expect("bash_heredoc_to_file_flagged", on_bash("cat > notes.md <<'EOF'\nsome > text\nEOF"))
expect("bash_inline_python_write_flagged", on_bash("python -c \"open('src/x.py','w').write('y')\""))
expect("bash_inline_python_pathlib_write_flagged", on_bash("python -c \"Path('x.py').write_text('y')\""))
expect("bash_inline_node_write_flagged", on_bash("node -e \"require('fs').writeFileSync('x.js','y')\""))
expect("bash_heredoc_python_write_flagged", on_bash("python - <<'PY'\nopen('x.py','w')\nPY"))
expect("bash_powershell_set_content_flagged", on_bash("powershell -Command \"Set-Content -Path x.cs -Value 'y'\""))
expect("bash_powershell_out_file_flagged", on_bash("pwsh.exe -Command \"Get-Date | Out-File log.txt\""))
expect("bash_powershell_io_file_write_flagged", on_bash(
    "powershell -Command \"[IO.File]::WriteAllText('x.cs','y')\""))

expect("bash_read_only_command_allowed", not on_bash("git status --short"))
expect("bash_redirect_to_dev_null_allowed", not on_bash("dotnet build > /dev/null"))
expect("bash_stderr_dup_allowed", not on_bash("dotnet test 2>&1 | tail -50"))
expect("bash_redirect_to_tmp_allowed", not on_bash("git diff > /tmp/branch.diff"))
expect("bash_redirect_to_scratchpad_allowed", not on_bash(
    "echo '{}' > /c/Users/SAMBAY~1/AppData/Local/Temp/claude/body.json"))
expect("bash_redirect_to_tmpdir_var_allowed", not on_bash("echo '{}' > \"$TMPDIR/body.json\""))
expect("bash_tee_to_dev_null_allowed", not on_bash("dotnet build | tee /dev/null"))
expect("bash_bare_tee_allowed", not on_bash("dotnet build | tee"))
expect("bash_greater_than_inside_quotes_allowed", not on_bash("git commit -m 'add > redirect docs'"))
expect("bash_sed_print_range_allowed", not on_bash("sed -n '1,20p' src/Service.cs"))
expect("bash_inline_python_read_only_allowed", not on_bash("python -c \"print(1 + 1)\""))
expect("bash_python_test_run_allowed", not on_bash("python hooks/test_no_comment_guard.py"))
expect("bash_grep_for_cmdlet_name_allowed", not on_bash("rg 'Set-Content' scripts/"))
expect("bash_powershell_script_run_allowed", not on_bash("powershell -File scripts/Export-QuartexAssets.ps1"))
expect("bash_touch_allowed", not on_bash("touch src/NewService.cs"))
expect("bash_az_rest_body_file_allowed", not on_bash("az rest --method patch --body @/tmp/patch.json"))


def hook_process(flags, payload):
    completed = subprocess.run(
        [sys.executable, HOOK_PATH] + list(flags), input=payload, capture_output=True, text=True
    )
    return completed.returncode, completed.stdout.strip()


def denial_reason(flags, new_string, file_path="Service.cs"):
    payload = json.dumps({
        "tool_name": "Edit",
        "tool_input": {"file_path": file_path, "old_string": "", "new_string": new_string},
    })
    code, out = hook_process(flags, payload)
    if code != 0 or not out:
        return ""
    return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]


def bash_denial_reason(flags, command):
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    code, out = hook_process(flags, payload)
    if code != 0 or not out:
        return ""
    return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]


expect("cli_default_blocks_plain_comment", denial_reason([], "// explain the thing"))
expect("cli_default_allows_code_only", not denial_reason([], "var total = orders.Count;"))
expect("cli_allow_single_line_permits_lone_comment", not denial_reason(
    ["--allow-single-line"], "// explain the thing"))
expect("cli_strict_blocks_lone_comment", denial_reason(["--strict"], "// explain the thing"))
expect("cli_strict_cancels_allow_single_line", denial_reason(
    ["--strict", "--allow-single-line"], "// explain the thing"))
expect("cli_strict_cancels_allow_single_line_either_order", denial_reason(
    ["--allow-single-line", "--strict"], "// explain the thing"))

expect("cli_default_allows_backlog_ref", not denial_reason([], "// AB#12345 workaround"))
expect("cli_no_azdo_refs_blocks_backlog_ref", denial_reason(
    ["--no-azdo-refs"], "// AB#12345 workaround"))
expect("cli_strict_blocks_backlog_ref", denial_reason(["--strict"], "// AB#12345 workaround"))

expect("cli_default_allows_trailing_comment", not denial_reason([], "DoWork(); // set the flag"))
expect("cli_no_trailing_comments_blocks_trailing", denial_reason(
    ["--no-trailing-comments"], "DoWork(); // set the flag"))
expect("cli_strict_blocks_trailing_comment", denial_reason(
    ["--strict"], "DoWork(); // set the flag"))

expect("cli_default_allows_shell_file_edit", not bash_denial_reason([], "echo 'x = 1' > src/build.py"))
expect("cli_no_shell_file_edits_blocks_shell_write", bash_denial_reason(
    ["--no-shell-file-edits"], "echo 'x = 1' > src/build.py"))
expect("cli_strict_blocks_shell_file_edit", bash_denial_reason(["--strict"], "echo 'x = 1' > src/build.py"))
expect("cli_strict_blocks_in_place_stream_editor", bash_denial_reason(
    ["--strict"], "sed -i 's/a/b/' src/Service.cs"))
expect("cli_strict_blocks_powershell_write", bash_denial_reason(
    ["--strict"], "powershell -Command \"Set-Content -Path x.cs -Value 'y'\""))
expect("cli_strict_shell_reason_names_the_write_tools",
       "Write, Edit or " in bash_denial_reason(["--strict"], "echo 'x = 1' > src/build.py"))
expect("cli_strict_allows_read_only_bash", not bash_denial_reason(["--strict"], "git status --short"))
expect("cli_strict_allows_scratchpad_redirect", not bash_denial_reason(
    ["--strict"], "git diff > /tmp/branch.diff"))

expect("cli_strict_still_allows_directive", not denial_reason(
    ["--strict"], "// eslint-disable-next-line no-console", file_path="app.ts"))
expect("cli_strict_still_allows_licence_header", not denial_reason(
    ["--strict"], "// Copyright 2026 AM"))
expect("cli_strict_leaves_prose_unguarded", not denial_reason(
    ["--strict"], "<!-- note -->", file_path="README.md"))

expect("cli_default_reason_asks_for_backlog_ref",
       "must reference its backlog item" in denial_reason([], "// explain the thing"))
expect("cli_no_azdo_refs_reason_bans_backlog_ref",
       "must not appear in comments" in denial_reason(["--no-azdo-refs"], "// explain the thing"))
expect("cli_strict_reason_bans_backlog_ref",
       "must not appear in comments" in denial_reason(["--strict"], "// explain the thing"))

expect("cli_fails_open_on_unparseable_payload", hook_process(["--strict"], "not json") == (0, ""))
expect("cli_fails_open_on_empty_payload", hook_process(["--strict"], "") == (0, ""))
expect("cli_ignores_unknown_flag", denial_reason(["--nonsense"], "// explain the thing"))


MARKDOWN_IN_PYTHON = 'body = """\n# Task: title\n\n## Context\n\nSome prose.\n"""\n'
expect("python_triple_quoted_markdown_is_not_comment", on_write("gen.py", MARKDOWN_IN_PYTHON) == [])
expect("python_single_triple_quoted_markdown_is_not_comment",
       on_write("gen.py", "body = '''\n## Heading\n'''\n") == [])
expect("python_prefixed_triple_quoted_string_is_not_comment",
       on_write("gen.py", 'body = f"""\n## {title}\n"""\n') == [])
expect("python_comment_after_string_closes_is_flagged",
       on_write("gen.py", 'body = """\n## Heading\n"""\n# real comment\n') == ["# real comment"])
expect("python_triple_quote_inside_short_string_does_not_open",
       on_write("gen.py", "marker = '\"\"\"'\n# real comment\n") == ["# real comment"])
expect("python_triple_quote_inside_comment_does_not_open",
       on_write("gen.py", '# use """ for docstrings\n# second line\n') == ["# use \"\"\" for docstrings", "# second line"])
expect("python_string_content_is_not_trailing_comment",
       on_edit_no_trailing("gen.py", "", 'body = """\nvalue # not a comment\n"""\n') == [])
expect("python_escaped_quote_does_not_close_string",
       on_write("gen.py", 'body = """\nsay \\""" no\n## still string\n"""\n') == [])
expect("toml_multiline_string_is_not_comment",
       on_write("config.toml", 'text = """\n# literal\n"""\n') == [])

expect("ts_template_literal_is_not_comment",
       on_write("render.ts", "const html = `\n// not a comment\n/* nor this */\n`;\n") == [])
expect("ts_comment_after_template_literal_is_flagged",
       on_write("render.ts", "const html = `\n// inside\n`;\n// real comment\n") == ["// real comment"])
expect("go_raw_string_is_not_comment", on_write("main.go", "var s = `\n// literal\n`\n") == [])
expect("csharp_raw_string_is_not_comment",
       on_write("Service.cs", 'var s = """\n    // literal\n    """;\n') == [])
expect("shell_hash_still_flagged_without_string", on_write("run.sh", "# real comment\necho hi\n") == ["# real comment"])

with tempfile.TemporaryDirectory() as tmp:
    existing = os.path.join(tmp, "gen.py")
    with open(existing, "w", encoding="utf-8") as handle:
        handle.write('TEMPLATE = """\n## Context\n\nprose\n"""\n')
    expect("edit_inside_existing_string_is_not_comment",
           on_edit(existing, "prose\n", "prose\n\n## Inputs\n") == [])
    expect("edit_after_existing_string_is_flagged",
           on_edit(existing, 'prose\n"""\n', 'prose\n"""\n# real comment\n') == ["# real comment"])

    repeated = os.path.join(tmp, "repeated.py")
    with open(repeated, "w", encoding="utf-8") as handle:
        handle.write('A = """\nprose\n"""\nprose\n')
    expect("edit_with_ambiguous_old_string_falls_back_to_flagging",
           on_edit(repeated, "prose\n", "prose\n# real\n") == ["# real"])
    expect("replace_all_falls_back_to_flagging", guard.added_comments("Edit", {
        "file_path": existing, "old_string": "prose\n", "new_string": "prose\n## Inputs\n", "replace_all": True,
    }) == ["## Inputs"])
    expect("multi_edit_falls_back_to_flagging", on_multi_edit(existing, [
        {"old_string": "prose\n", "new_string": "prose\n## Inputs\n"},
    ] * 2) == ["## Inputs", "## Inputs"])
    expect("single_entry_multi_edit_falls_back_to_flagging", on_multi_edit(existing, [
        {"old_string": "prose\n", "new_string": "prose\n## Inputs\n"},
    ]) == ["## Inputs"])

    undecodable = os.path.join(tmp, "binary.py")
    with open(undecodable, "wb") as handle:
        handle.write(b"\xff\xfe\x00x = 1\n")
    expect("edit_on_undecodable_file_still_flags", on_edit(undecodable, "x = 1\n", "x = 1\n# real\n") == ["# real"])

expect("css_backtick_does_not_open_string",
       on_write("site.css", "a { content: x` }\n/* real comment */\n") == ["/* real comment */"])
expect("html_prose_backtick_does_not_open_string",
       on_write("page.html", "<p>Press ` to open</p>\n<!-- real comment -->\n") == ["<!-- real comment -->"])
expect("yaml_quadruple_quote_does_not_open_string",
       on_write("ci.yml", "x: ''''\n# real comment\n") == ["# real comment"])
expect("shell_triple_quote_does_not_open_string",
       on_write("run.sh", "echo '''\n# real comment\n") == ["# real comment"])
expect("go_raw_string_ending_in_backslash_closes",
       on_write("main.go", "p := `C:\\`\n// real comment\n") == ["// real comment"])
expect("go_multiline_raw_string_ending_in_backslash_closes",
       on_write("main.go", "p := `\n// literal\nC:\\`\n// real comment\n") == ["// real comment"])
expect("toml_literal_string_ending_in_backslash_closes",
       on_write("config.toml", "p = '''\n# literal\nC:\\'''\n# real comment\n") == ["# real comment"])
expect("java_text_block_is_not_comment", on_write("App.java", 'String s = """\n    // literal\n    """;\n') == [])
expect("kotlin_raw_string_is_not_comment", on_write("App.kt", 'val s = """\n    // literal\n    """\n') == [])
expect("python_shebang_script_tracks_triple_quotes",
       on_write("generate", '#!/usr/bin/env python3\nbody = """\n## Heading\n"""\n') == [])
expect("trailing_comment_after_string_closes_is_flagged",
       on_edit_no_trailing("gen.py", "", 'x = """\nbody\n"""  # explain\n') == ['"""  # explain'])
expect("trailing_comment_after_template_closes_is_flagged",
       on_edit_no_trailing("render.ts", "", "const s = `\nbody\n`; // explain\n") == ["`; // explain"])
expect("quote_after_opening_delimiter_is_not_trailing_comment",
       on_edit_no_trailing("gen.py", "", 'x = """A " # heading\nbody\n"""\n') == [])
expect("trailing_comment_before_opening_delimiter_is_flagged",
       on_edit_no_trailing("render.ts", "", "f(1, // explain\n`\nbody\n`);\n") == ["f(1, // explain"])

expect("template_interpolation_comment_is_flagged",
       on_write("render.ts", "const s = `a ${compute(\n// explain the fallback\n)} b`;\n") == ["// explain the fallback"])
expect("template_interpolation_trailing_comment_is_flagged",
       on_edit_no_trailing("render.ts", "", "const s = `a ${compute( // explain\n)} b`;\n")
       == ["const s = `a ${compute( // explain"])
expect("template_content_after_interpolation_is_not_comment",
       on_write("render.ts", "const s = `${a}\n// literal\n${b}\n`;\n") == [])
expect("braces_inside_interpolation_do_not_close_it",
       on_write("render.ts", "const s = `${f({\n// explain\n})}\n// literal\n`;\n") == ["// explain"])
expect("nested_template_inside_interpolation_is_tracked",
       on_write("render.ts", "const s = `${f(`\n// inner literal\n`)}\n// outer literal\n`;\n// real\n") == ["// real"])

expect("brace_in_regex_does_not_close_interpolation",
       on_write("render.ts", "const s = `${/[}]/.test(x)\n// real comment\n}`;\n") == ["// real comment"])
expect("escaped_slash_in_regex_does_not_end_it",
       on_write("render.ts", "const s = `${/\\/}/.test(x)\n// real comment\n}`;\n") == ["// real comment"])
expect("division_inside_interpolation_is_not_regex",
       on_write("render.ts", "const s = `${a / 2}/x\n// literal\n`;\n") == [])

expect("dart_triple_single_string_is_not_comment",
       on_write("main.dart", "var s = '''\n// literal\n''';\n") == [])
expect("dart_raw_string_ending_in_backslash_closes",
       on_write("main.dart", "var p = r'''\n// literal\nC:\\''';\n// real comment\n") == ["// real comment"])
expect("dart_raw_double_string_ending_in_backslash_closes",
       on_write("main.dart", 'var p = r"""\nC:\\""";\n// real comment\n') == ["// real comment"])
expect("dart_interpolation_comment_is_flagged",
       on_write("main.dart", "var s = '''\n${f(\n// explain\n)}\n''';\n") == ["// explain"])
expect("dart_raw_string_does_not_interpolate",
       on_write("main.dart", "var s = r'''\n${\n// literal\n''';\n") == [])
expect("identifier_ending_in_r_is_not_raw_prefix",
       on_write("main.dart", "var s = bar'''\nC:\\'''\n// literal\n''';\n") == [])


def run():
    failed = [name for name, passed in results if not passed]
    for name, passed in results:
        print(("PASS" if passed else "FAIL"), name)
    print(f"\n{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run())

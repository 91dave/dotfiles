"""PreToolUse guard that denies Claude-authored code comments unless allow-listed. Fails open.

Comment syntax is chosen by file extension, by bare filename (Dockerfile, Makefile, dotfiles), or
by the shebang line for extensionless scripts. Prose formats (Markdown, plain text) are not guarded.

Flags, all off by default so the shared baseline stays where it was:

--allow-single-line permits a standalone single-line comment while still denying a multi-line
comment (a run of two or more consecutive comment lines). This is the one flag that loosens.

--no-azdo-refs denies any comment carrying a backlog item reference (AB#1234, matched
case-insensitively). It overrides both the AB# allow-list entry and --allow-single-line.

--no-trailing-comments denies a comment that trails code on the same line, which the standalone
checks do not reach. Shebangs and allow-listed tool directives still pass.

--no-shell-file-edits denies Bash commands that change a file through shell redirection, an
in-place stream editor, an inline interpreter script or a PowerShell write cmdlet. Those routes
reach the filesystem without a Write, Edit or MultiEdit call, so the comment checks above never
see what is written. Writes to /dev/null, /tmp and the session scratchpad stay allowed, because
nothing durable is being edited.

--strict turns on every strictness flag, now and in future, and cancels --allow-single-line. It is
not an unconditional ban: allow-listed tool directives and licence headers still pass, and prose
formats stay unguarded.

This dotfiles copy adds a shell-write check, switched on by CLAUDE_SHELL_WRITES=check (the default,
block, leaves Bash writes to command-guard.sh, which rejects them). In check mode a Bash command that
looks like a file write is allowed to run: PreToolUse snapshots each affected git repo to a tree
object, PostToolUse diffs the tree against the files the command changed and feeds any added comment
back to the agent, and Stop refuses to finish while a flagged comment remains. SessionStart tells the
agent which mode is active.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from functools import lru_cache

STYLES = {
    "c": {"line": ("//",), "blocks": (("/*", "*/"),)},
    "hash": {"line": ("#",), "blocks": ()},
    "hcl": {"line": ("#", "//"), "blocks": (("/*", "*/"),)},
    "ps": {"line": ("#",), "blocks": (("<#", "#>"),)},
    "sql": {"line": ("--",), "blocks": (("/*", "*/"),)},
    "xml": {"line": (), "blocks": (("<!--", "-->"),)},
    "web": {"line": ("//",), "blocks": (("/*", "*/"), ("<!--", "-->"))},
    "razor": {"line": ("//",), "blocks": (("/*", "*/"), ("@*", "*@"), ("<!--", "-->"))},
}

PYTHON_STRINGS = (('"""', '"""', True, False), ("'''", "'''", True, False))
TOML_STRINGS = (('"""', '"""', True, False), ("'''", "'''", False, False))
TEMPLATE_STRINGS = (("`", "`", True, True),)
GO_RAW_STRINGS = (("`", "`", False, False),)
RAW_TRIPLE_STRINGS = (('"""', '"""', False, False),)
ESCAPED_TRIPLE_STRINGS = (('"""', '"""', True, False),)
DART_STRINGS = (
    ('r"""', '"""', False, False), ("r'''", "'''", False, False),
    ('"""', '"""', True, True), ("'''", "'''", True, True),
)

EXTENSION_STRINGS = {
    ".py": PYTHON_STRINGS, ".pyi": PYTHON_STRINGS, ".toml": TOML_STRINGS,
    ".js": TEMPLATE_STRINGS, ".jsx": TEMPLATE_STRINGS, ".mjs": TEMPLATE_STRINGS, ".cjs": TEMPLATE_STRINGS,
    ".ts": TEMPLATE_STRINGS, ".tsx": TEMPLATE_STRINGS, ".mts": TEMPLATE_STRINGS, ".cts": TEMPLATE_STRINGS,
    ".go": GO_RAW_STRINGS,
    ".cs": RAW_TRIPLE_STRINGS, ".kt": RAW_TRIPLE_STRINGS, ".kts": RAW_TRIPLE_STRINGS,
    ".scala": RAW_TRIPLE_STRINGS,
    ".java": ESCAPED_TRIPLE_STRINGS, ".swift": ESCAPED_TRIPLE_STRINGS, ".dart": DART_STRINGS,
}

SHEBANG_STRINGS = {
    "python": PYTHON_STRINGS, "python2": PYTHON_STRINGS, "python3": PYTHON_STRINGS,
    "node": TEMPLATE_STRINGS, "deno": TEMPLATE_STRINGS, "bun": TEMPLATE_STRINGS,
    "ts-node": TEMPLATE_STRINGS, "tsx": TEMPLATE_STRINGS,
}

SHORT_QUOTES = "\"'"

REGEX_PRECEDERS = "(,=:[!&|?{};+-*%<>~^"

REGEX_PRECEDING_KEYWORD = re.compile(r"\b(?:return|typeof|case|do|else|in|of|void|yield|await|delete)$")

EXTENSION_STYLES = {
    ".cs": "c", ".csx": "c", ".ts": "c", ".tsx": "c", ".mts": "c", ".cts": "c", ".js": "c",
    ".jsx": "c", ".mjs": "c", ".cjs": "c", ".go": "c", ".java": "c", ".kt": "c", ".kts": "c",
    ".scala": "c", ".groovy": "c", ".gradle": "c", ".swift": "c", ".rs": "c", ".c": "c",
    ".h": "c", ".cpp": "c", ".hpp": "c", ".cc": "c", ".hh": "c", ".m": "c", ".mm": "c",
    ".php": "c", ".dart": "c", ".css": "c", ".scss": "c", ".less": "c", ".proto": "c",
    ".json5": "c", ".jsonc": "c", ".fs": "c", ".fsx": "c",
    ".py": "hash", ".pyi": "hash", ".sh": "hash", ".bash": "hash", ".zsh": "hash", ".ksh": "hash",
    ".yml": "hash", ".yaml": "hash", ".toml": "hash", ".rb": "hash", ".pl": "hash", ".pm": "hash",
    ".r": "hash", ".jl": "hash", ".ex": "hash", ".exs": "hash", ".graphql": "hash", ".gql": "hash",
    ".ini": "hash", ".cfg": "hash", ".conf": "hash", ".env": "hash", ".properties": "hash",
    ".mk": "hash", ".dockerfile": "hash", ".containerfile": "hash", ".gitignore": "hash",
    ".ps1": "ps", ".psm1": "ps", ".psd1": "ps",
    ".sql": "sql",
    ".xml": "xml", ".csproj": "xml", ".fsproj": "xml", ".vbproj": "xml", ".props": "xml",
    ".targets": "xml", ".config": "xml", ".xaml": "xml", ".resx": "xml", ".nuspec": "xml",
    ".plist": "xml", ".xsd": "xml", ".xslt": "xml", ".svg": "xml",
    ".html": "web", ".htm": "web", ".vue": "web", ".svelte": "web",
    ".cshtml": "razor", ".razor": "razor",
    ".tf": "hcl", ".tfvars": "hcl", ".hcl": "hcl", ".nomad": "hcl",
}

BASENAME_STYLES = {
    "makefile": "hash", "gnumakefile": "hash", "justfile": "hash", "gemfile": "hash",
    "rakefile": "hash", "vagrantfile": "hash", "brewfile": "hash", "procfile": "hash",
    "codeowners": "hash", ".gitattributes": "hash", ".dockerignore": "hash",
    ".editorconfig": "hash", ".npmrc": "hash", ".gitconfig": "hash", ".htaccess": "hash",
    ".prettierignore": "hash", ".eslintignore": "hash", ".gcloudignore": "hash",
    ".gitmodules": "hash", ".flake8": "hash",
}

BASENAME_PREFIX_STYLES = (("dockerfile", "hash"), ("containerfile", "hash"), (".env", "hash"))

SHEBANG_STYLES = {
    "sh": "hash", "bash": "hash", "zsh": "hash", "ksh": "hash", "dash": "hash", "ash": "hash",
    "python": "hash", "python2": "hash", "python3": "hash", "ruby": "hash", "perl": "hash",
    "pwsh": "ps", "powershell": "ps",
    "node": "c", "deno": "c", "bun": "c", "ts-node": "c", "tsx": "c",
}

LICENSE_PATTERNS = (
    re.compile(r"spdx-[a-z-]+:"),
    re.compile(r"copyright\s*(\(c\)|©|\d{4})"),
)

SHARED_DIRECTIVES = ("auto-generated",)

C_DIRECTIVES = (
    "eslint-disable", "eslint-enable", "prettier-ignore", "biome-ignore",
    "stylelint-disable", "istanbul ignore", "c8 ignore", "v8 ignore", "@ts-ignore",
    "@ts-expect-error", "@ts-nocheck", "go:", "nolint", "+build",
)

HASH_DIRECTIVES = (
    "noqa", "type:", "pylint:", "pyright:", "mypy:", "ruff:", "flake8:", "fmt:", "pragma:",
    "nosec", "nosemgrep", "coding:", "shellcheck", "yamllint", "yaml-language-server:",
    "checkov:", "tflint-ignore", "hadolint", "syntax=", "escape=",
)

PS_DIRECTIVES = ("requires",)

SQL_DIRECTIVES = ("noqa",)

UNANCHORED_ALLOW = ("AB#",)

DECORATION = "*/#-!<> \t"

AZDO_REF = re.compile(r"AB#\d+", re.IGNORECASE)

QUOTES = "\"'`"


def line_markers(style):
    return STYLES[style]["line"]


def blocks(style):
    return STYLES[style]["blocks"]


def longest_first(markers):
    return sorted(markers, key=len, reverse=True)


@lru_cache(maxsize=None)
def openers(style):
    opens = tuple(open_marker for open_marker, _ in blocks(style))
    return longest_first(tuple(line_markers(style)) + opens)


def all_markers(style):
    closers = tuple(close_marker for _, close_marker in blocks(style))
    return longest_first(tuple(openers(style)) + closers)


def shebang_interpreter(first_line):
    if not first_line.startswith("#!"):
        return None
    for token in first_line[2:].replace("\t", " ").split():
        interpreter = token.rsplit("/", 1)[-1]
        if interpreter != "env":
            return interpreter
    return None


def shebang_style(first_line):
    return SHEBANG_STYLES.get(shebang_interpreter(first_line))


def string_literals(file_path, first_line=""):
    ext = os.path.splitext(os.path.basename(file_path).lower())[1]
    if ext:
        return EXTENSION_STRINGS.get(ext, ())
    return SHEBANG_STRINGS.get(shebang_interpreter(first_line), ())


def first_line_of(file_path):
    try:
        with open(file_path, "r", encoding="utf-8") as handle:
            return handle.readline().strip()
    except (OSError, UnicodeDecodeError):
        return ""


def comment_style(file_path, first_line=""):
    name = os.path.basename(file_path).lower()
    ext = os.path.splitext(name)[1]
    if not ext and name.startswith("."):
        ext = name
    if ext in EXTENSION_STYLES:
        return EXTENSION_STYLES[ext]
    if name in BASENAME_STYLES:
        return BASENAME_STYLES[name]
    for prefix, style in BASENAME_PREFIX_STYLES:
        if name.startswith(prefix):
            return style
    return shebang_style(first_line)


def is_comment_line(stripped, style):
    if not stripped or stripped.startswith("#!"):
        return False
    if line_markers(style) and stripped.startswith(tuple(line_markers(style))):
        return True
    for open_marker, close_marker in blocks(style):
        if stripped.startswith(open_marker) or stripped.startswith(close_marker):
            return True
    if any(close_marker == "*/" for _, close_marker in blocks(style)):
        return stripped == "*" or stripped.startswith("* ")
    return False


def comment_text(line, style):
    quote = None
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = None
        elif char in QUOTES:
            quote = char
        else:
            for marker in openers(style):
                if not line.startswith(marker, index):
                    continue
                if marker == "#" and index and not line[index - 1].isspace():
                    break
                if marker == "//" and index and line[index - 1] == ":":
                    break
                return line[index:]
        index += 1
    return ""


def directive_body(stripped, style):
    text = stripped
    for marker in all_markers(style):
        if text.startswith(marker):
            text = text[len(marker):]
            break
    return text.lstrip(DECORATION).lower()


def anchored_tokens(style):
    tokens = SHARED_DIRECTIVES
    if style in ("c", "web", "razor", "hcl"):
        tokens += C_DIRECTIVES
    if style in ("hash", "hcl", "ps"):
        tokens += HASH_DIRECTIVES
    if style == "ps":
        tokens += PS_DIRECTIVES
    if style == "sql":
        tokens += SQL_DIRECTIVES
    return tokens


def is_allowed(stripped, style):
    body = directive_body(stripped, style)
    if any(pattern.match(body) for pattern in LICENSE_PATTERNS):
        return True
    if any(body.startswith(token) for token in anchored_tokens(style)):
        return True
    return any(token in stripped for token in UNANCHORED_ALLOW)


def starts_line_comment(line, index, style):
    for marker in openers(style):
        if not line.startswith(marker, index):
            continue
        if marker == "#" and index and not line[index - 1].isspace():
            return False
        if marker == "//" and index and line[index - 1] == ":":
            return False
        return True
    return False


def end_of_short_string(line, index):
    quote = line[index]
    index += 1
    while index < len(line):
        if line[index] == "\\":
            index += 2
            continue
        if line[index] == quote:
            return index + 1
        index += 1
    return len(line)


def string_opener_at(line, index, strings):
    for literal in strings:
        opener = literal[0]
        if not line.startswith(opener, index):
            continue
        if opener[0].isalpha() and index and (line[index - 1].isalnum() or line[index - 1] == "_"):
            continue
        return literal
    return None


def step_in_string(line, index, frames):
    _, closer, escapes, interpolates = frames[-1]
    if escapes and line[index] == "\\":
        return index + 2, ""
    if line.startswith(closer, index):
        frames.pop()
        return index + len(closer), '""'
    if interpolates and line.startswith("${", index):
        frames.append(("interpolation", 0))
        return index + 2, ""
    return index + 1, ""


def can_start_regex(line, index):
    before = line[:index].rstrip()
    return not before or before[-1] in REGEX_PRECEDERS or bool(REGEX_PRECEDING_KEYWORD.search(before))


def end_of_regex(line, index):
    in_class = False
    index += 1
    while index < len(line):
        char = line[index]
        if char == "\\":
            index += 2
            continue
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "/" and not in_class:
            index += 1
            while index < len(line) and line[index].isalpha():
                index += 1
            return index
        index += 1
    return None


def step_in_code(line, index, frames, strings):
    literal = string_opener_at(line, index, strings)
    if literal:
        frames.append(("string",) + literal[1:])
        return index + len(literal[0]), ""
    char = line[index]
    if char in SHORT_QUOTES:
        end = end_of_short_string(line, index)
        return end, line[index:end]
    if frames and frames[-1][0] == "interpolation":
        if char == "/" and can_start_regex(line, index):
            end = end_of_regex(line, index)
            if end is not None:
                return end, line[index:end]
        depth = frames[-1][1]
        if char == "}" and depth == 0:
            frames.pop()
            return index + 1, ""
        if char in "{}":
            frames[-1] = ("interpolation", depth + (1 if char == "{" else -1))
    return index + 1, char


def walk_line(line, frames, style, strings):
    frames = list(frames)
    code = []
    index = 0
    while index < len(line):
        in_string = bool(frames) and frames[-1][0] == "string"
        if not in_string and starts_line_comment(line, index, style):
            code.append(line[index:])
            break
        if in_string:
            index, piece = step_in_string(line, index, frames)
        else:
            index, piece = step_in_code(line, index, frames, strings)
        code.append(piece)
    return tuple(frames), "".join(code)


def scan_lines(text, style, strings=(), opening=()):
    strings = tuple(sorted(strings, key=lambda literal: len(literal[0]), reverse=True))
    frames = tuple(opening or ())
    for raw in text.splitlines():
        stripped = raw.strip()
        top = frames[-1] if frames else None
        if top and top[0] == "block":
            if top[1] in stripped:
                frames = frames[:-1]
            yield stripped, "comment", frames, ""
            continue
        if top and top[0] == "string":
            frames, code = walk_line(stripped, frames, style, strings)
            yield stripped, "string", frames, code
            continue
        if is_comment_line(stripped, style):
            for open_marker, close_marker in blocks(style):
                if stripped.startswith(open_marker) and close_marker not in stripped[len(open_marker):]:
                    frames += (("block", close_marker),)
                    break
            yield stripped, "comment", frames, ""
            continue
        frames, code = walk_line(stripped, frames, style, strings)
        yield stripped, "code", frames, code


def state_at_end(text, style, strings):
    frames = ()
    for _, _, frames, _ in scan_lines(text, style, strings):
        pass
    return frames


def comment_lines(text, style, no_azdo_refs=False, no_trailing_comments=False, strings=(), opening=()):
    found = []
    run = []
    scanned = [(stripped, kind, code) for stripped, kind, _, code in scan_lines(text, style, strings, opening)]
    for stripped, kind, code in scanned + [(None, "code", "")]:
        if kind == "comment":
            run.append(stripped)
            continue
        for line in run:
            carries_ref = no_azdo_refs and bool(AZDO_REF.search(line))
            if line and (carries_ref or not is_allowed(line, style)):
                found.append((line, len(run), carries_ref))
        run = []
        if not code or code.startswith("#!"):
            continue
        trailing = comment_text(code, style)
        if not trailing:
            continue
        carries_ref = no_azdo_refs and bool(AZDO_REF.search(trailing))
        if carries_ref or (no_trailing_comments and not is_allowed(trailing, style)):
            found.append((stripped, 1, True))
    return found


def read_text(file_path):
    try:
        with open(file_path, "r", encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return ""


def line_counts(text):
    return Counter(line.strip() for line in text.splitlines())


def comments_beyond_old_text(file_path, old_text, new_text, no_azdo_refs, no_trailing_comments):
    lines = new_text.splitlines()
    first_line = lines[0].strip() if lines else ""
    style = comment_style(file_path, first_line)
    if style is None:
        return []
    strings = string_literals(file_path, first_line)
    found = comment_lines(new_text, style, no_azdo_refs, no_trailing_comments, strings)
    return beyond_prior(found, line_counts(old_text))


def state_before(file_text, edit, style, strings):
    old_string = edit.get("old_string", "") or ""
    if not strings or not old_string or edit.get("replace_all") or file_text.count(old_string) != 1:
        return ()
    position = file_text.find(old_string)
    return state_at_end(file_text[:position], style, strings) if position else ()


def beyond_prior(found, prior):
    budget = Counter(prior)
    fresh = []
    for item in found:
        if budget[item[0]] > 0:
            budget[item[0]] -= 1
            continue
        fresh.append(item)
    return fresh


def added_comments(
    tool_name, tool_input, allow_single_line=False, no_azdo_refs=False, no_trailing_comments=False
):
    file_path = tool_input.get("file_path", "")

    if tool_name == "Write":
        added = comments_beyond_old_text(
            file_path, read_text(file_path), tool_input.get("content", ""), no_azdo_refs, no_trailing_comments
        )
    else:
        first_line = first_line_of(file_path)
        style = comment_style(file_path, first_line)
        if style is None:
            return []
        strings = string_literals(file_path, first_line)
        edits = tool_input.get("edits") or [tool_input]
        file_text = read_text(file_path) if tool_name == "Edit" else ""
        added = []
        for edit in edits:
            old_string = edit.get("old_string", "") or ""
            prior = Counter(line.strip() for line in old_string.splitlines())
            found = comment_lines(
                edit.get("new_string", "") or "",
                style,
                no_azdo_refs,
                no_trailing_comments,
                strings,
                opening=state_before(file_text, edit, style, strings),
            )
            added.extend(beyond_prior(found, prior))

    if allow_single_line:
        added = [item for item in added if item[1] > 1 or item[2]]
    return [line for line, _, _ in added]


HEREDOC_START = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")

QUOTED_SPAN = re.compile(r"'[^']*'|\"[^\"]*\"")

FILE_DESCRIPTOR_DUP = re.compile(r"[0-9]*>&[0-9-]+")

DISPOSABLE_TARGET = (
    r"(?:/dev/(?:null|stdout|stderr)|NUL"
    r"|/tmp/[^\s;|&]*"
    r"|\$(?:\{(?:TMPDIR|TEMP|TMP)\}|(?:TMPDIR|TEMP|TMP)(?![A-Za-z0-9_]))[^\s;|&]*"
    r"|[^\s;|&]*[Aa]pp[Dd]ata/[Ll]ocal/[Tt]emp[^\s;|&]*"
    r"|[^\s;|&]*/[Tt]emp/claude[^\s;|&]*)"
)

REDIRECT_TO_DISPOSABLE = re.compile(r"(?:&|[0-9])?>>?\s*" + DISPOSABLE_TARGET)

TEE_TO_DISPOSABLE = re.compile(r"(?:[|&;(]\s*|^)tee(?:\s+-a)?\s+" + DISPOSABLE_TARGET)

SHELL_WRITES_A_FILE = re.compile(r"(?:^|[^=<>!\-])>>?\s*[^\s;|&>]")

TEE_WRITES_A_FILE = re.compile(r"(?:[|&;(]\s*|^)tee(?:\s+-a)?\s+[^\s;|&>\-]")

EDITS_A_FILE_IN_PLACE = re.compile(r"(?:[|&;(]\s*|^)(?:sed|perl|awk)\s[^;|]*-(?:[a-zA-Z]*i(?:\s|;|$|\.)|-in-place)")

RUNS_AN_INLINE_SCRIPT = re.compile(r"(?:[|&;(]\s*|^)(?:python3?|node|ruby|perl)(?:\s|;|$)")

INLINE_SCRIPT_WRITES_A_FILE = re.compile(
    r"open\([^)]*['\"][rwax+b]*[wa]|writeFileSync|appendFileSync|write_text\(|write_bytes\(|writelines\("
)

RUNS_POWERSHELL = re.compile(r"(?:[|&;(]\s*|^)(?:powershell|pwsh)(?:\.exe)?(?:\s|;|$)", re.IGNORECASE)

POWERSHELL_WRITES_A_FILE = re.compile(
    r"Out-File|Set-Content|Add-Content|Tee-Object|New-Item\b[^;|]*-ItemType\s+File"
    r"|\[(?:System\.)?IO\.File\]::(?:WriteAll|AppendAll|Create)",
    re.IGNORECASE,
)

SHELL_EDIT_ROUTES = (
    ("shell redirection", "> or >> onto a file, or tee into one"),
    ("an in-place stream editor", "sed -i, perl -i or awk -i"),
    ("an inline interpreter script", "python -c, node -e or a heredoc piped into one"),
    ("a PowerShell write cmdlet", "Set-Content, Add-Content, Out-File or [IO.File]::WriteAll*"),
)


def drop_heredoc_bodies(command):
    kept = []
    terminator = None
    for line in command.splitlines():
        if terminator is not None:
            if line.strip() == terminator:
                terminator = None
            continue
        kept.append(line)
        match = HEREDOC_START.search(line)
        if match:
            terminator = match.group(1)
    return "\n".join(kept)


def mask_quoted_spans(text):
    def replace(match):
        inner = match.group(0)[1:-1]
        return inner if re.fullmatch(DISPOSABLE_TARGET, inner) else "Q"

    return QUOTED_SPAN.sub(replace, text)


def discount_disposable_writes(text):
    text = FILE_DESCRIPTOR_DUP.sub("", mask_quoted_spans(text))
    text = re.sub(r"\[\[.*?\]\]", "T", text)
    text = re.sub(r"\(\(.*?\)\)", "T", text)
    text = REDIRECT_TO_DISPOSABLE.sub("", text)
    return TEE_TO_DISPOSABLE.sub("", text)


def shell_file_edits(tool_input):
    command = tool_input.get("command") or ""
    if not command.strip():
        return ""

    normalised = drop_heredoc_bodies(command).replace("\n", ";")
    durable = discount_disposable_writes(normalised)

    if SHELL_WRITES_A_FILE.search(durable) or TEE_WRITES_A_FILE.search(durable):
        return SHELL_EDIT_ROUTES[0][0]
    if EDITS_A_FILE_IN_PLACE.search(normalised):
        return SHELL_EDIT_ROUTES[1][0]
    if RUNS_AN_INLINE_SCRIPT.search(normalised) and INLINE_SCRIPT_WRITES_A_FILE.search(command):
        return SHELL_EDIT_ROUTES[2][0]
    if RUNS_POWERSHELL.search(normalised) and POWERSHELL_WRITES_A_FILE.search(command):
        return SHELL_EDIT_ROUTES[3][0]
    return ""


def deny(reason):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    sys.exit(0)


def shell_edit_reason(route):
    return (
        f"This Bash command changes a file through {route}. Change files with the Write, Edit or "
        "MultiEdit tools instead: those are the only routes the PreToolUse guards can inspect, so a "
        "shell write lands unreviewed content on disk. Redirecting to /dev/null, /tmp or the session "
        "scratchpad is still allowed, as is reading with cat, sed -n, head or rg. If the command "
        "genuinely needs to write outside those paths (a generated artefact, a build log, a request "
        "body), send it to the scratchpad, or ask the user to run it by hand."
    )


SHELL_WRITES_MODE_VAR = "CLAUDE_SHELL_WRITES"

GIT_TIMEOUT_SECONDS = 20

MAX_CANDIDATE_DIRECTORIES = 20

SHELL_PUNCTUATION = ";&|()<>`'\""

MODE_INSTRUCTIONS = {
    "block": (
        "File writes: use the Write, Edit or MultiEdit tools to change files. Shell writes (redirection, "
        "tee, sed -i, inline scripts) outside /tmp and the scratchpad are rejected by a hook."
    ),
    "check": (
        "File writes: shell writes (redirection, heredocs, tee, sed -i, inline scripts) are allowed, as are "
        "the Write and Edit tools; use whichever is more efficient. A hook checks what each shell write "
        "added and reports any new code comment, which you must remove before you finish."
    ),
}


def shell_writes_mode():
    return "check" if os.environ.get(SHELL_WRITES_MODE_VAR, "").strip().lower() == "check" else "block"


def options_from(flags):
    strict = "--strict" in flags
    return {
        "strict": strict,
        "allow_single_line": "--allow-single-line" in flags and not strict,
        "no_azdo_refs": strict or "--no-azdo-refs" in flags,
        "no_trailing_comments": strict or "--no-trailing-comments" in flags,
        "no_shell_file_edits": strict or "--no-shell-file-edits" in flags,
    }


def on_windows_drive(path):
    return path.startswith("/mnt/") and bool(shutil.which("git.exe")) and bool(shutil.which("wslpath"))


def wslpath(flag, path):
    return subprocess.run(
        ["wslpath", flag, path], capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS, check=True
    ).stdout.strip()


def git_command(repo):
    if on_windows_drive(repo):
        return ["git.exe", "-C", wslpath("-w", repo)]
    return ["git", "-C", repo]


def run_git(repo, *args, index=None):
    env = dict(os.environ)
    if index:
        env["GIT_INDEX_FILE"] = index
        env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV"), "GIT_INDEX_FILE/p"]))
    result = subprocess.run(
        [*git_command(repo), *args], capture_output=True, timeout=GIT_TIMEOUT_SECONDS, env=env
    )
    return result.stdout if result.returncode == 0 else None


def git_path(repo, output):
    path = output.decode().strip()
    return wslpath("-u", path) if path and on_windows_drive(repo) else path


@lru_cache(maxsize=None)
def repo_root(directory):
    if not directory or not os.path.isdir(directory):
        return None
    output = run_git(directory, "rev-parse", "--show-toplevel")
    return git_path(directory, output) or None if output else None


def command_tokens(command):
    text = drop_heredoc_bodies(command).replace("\n", " ; ")
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def candidate_directories(command, cwd):
    candidates = [cwd]
    previous = ""
    for raw in command_tokens(command):
        token = raw.strip(SHELL_PUNCTUATION)
        names_a_path = previous == "cd" or "/" in token or token.startswith("~")
        previous = token
        if not token or not names_a_path or token.startswith("-"):
            continue
        path = os.path.normpath(os.path.join(cwd, os.path.expanduser(token)))
        candidates.append(path if os.path.isdir(path) else os.path.dirname(path))
    return list(dict.fromkeys(candidates))[:MAX_CANDIDATE_DIRECTORIES]


def repos_touched(command, cwd):
    roots = (repo_root(directory) for directory in candidate_directories(command, cwd))
    return list(dict.fromkeys(root for root in roots if root))


def snapshot_tree(repo):
    output = run_git(repo, "rev-parse", "--absolute-git-dir")
    if not output:
        return None
    git_dir = git_path(repo, output)
    handle, scratch_index = tempfile.mkstemp(prefix="shell-writes-index-", dir=git_dir)
    os.close(handle)
    try:
        real_index = os.path.join(git_dir, "index")
        if os.path.exists(real_index):
            shutil.copyfile(real_index, scratch_index)
        else:
            os.remove(scratch_index)
        if run_git(repo, "add", "-A", index=scratch_index) is None:
            return None
        tree = run_git(repo, "write-tree", index=scratch_index)
        return tree.decode().strip() if tree else None
    finally:
        if os.path.exists(scratch_index):
            os.remove(scratch_index)


def changed_files(repo, before, after):
    output = run_git(repo, "diff", "--name-only", "--no-renames", "--diff-filter=AM", "-z", before, after)
    return [name.decode() for name in (output or b"").split(b"\0") if name]


def text_in_tree(repo, tree, relative_path):
    blob = run_git(repo, "show", f"{tree}:{relative_path}")
    try:
        return blob.decode("utf-8") if blob else ""
    except UnicodeDecodeError:
        return None


def comments_added_since(repo, tree, absolute_path, options):
    old_text = text_in_tree(repo, tree, os.path.relpath(absolute_path, repo))
    if old_text is None:
        return []
    added = comments_beyond_old_text(
        absolute_path, old_text, read_text(absolute_path), options["no_azdo_refs"], options["no_trailing_comments"]
    )
    if options["allow_single_line"]:
        added = [item for item in added if item[1] > 1 or item[2]]
    return [line for line, _, _ in added]


def safe_name(value):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", value or "unknown")


def state_dir(payload):
    path = os.path.join(tempfile.gettempdir(), "claude-shell-writes", safe_name(payload.get("session_id")))
    os.makedirs(path, exist_ok=True)
    return path


def snapshot_path(payload):
    return os.path.join(state_dir(payload), safe_name(payload.get("tool_use_id")) + ".json")


def violations_path(payload):
    return os.path.join(state_dir(payload), "violations.json")


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save_json(path, value):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle)


def snapshot_before_shell_write(payload):
    command = (payload.get("tool_input") or {}).get("command") or ""
    if not shell_file_edits({"command": command}):
        return
    snapshots = {}
    for repo in repos_touched(command, payload.get("cwd") or os.getcwd()):
        tree = snapshot_tree(repo)
        if tree:
            snapshots[repo] = tree
    if snapshots:
        save_json(snapshot_path(payload), snapshots)


def check_after_shell_write(payload, options):
    path = snapshot_path(payload)
    snapshots = load_json(path, {})
    if os.path.exists(path):
        os.remove(path)
    if not snapshots:
        return

    violations = load_json(violations_path(payload), {})
    report = {}
    for repo, before in snapshots.items():
        after = snapshot_tree(repo)
        if not after or after == before:
            continue
        for relative_path in changed_files(repo, before, after):
            absolute_path = os.path.join(repo, relative_path)
            offending = comments_added_since(repo, before, absolute_path, options)
            if offending:
                report[absolute_path] = offending
                violations.setdefault(absolute_path, {"repo": repo, "tree": before})
    save_json(violations_path(payload), violations)

    if report:
        block(comment_reason(report, options["no_azdo_refs"], "This Bash command added"))


def check_before_stop(payload, options):
    if payload.get("stop_hook_active"):
        return
    path = violations_path(payload)
    remaining = {}
    report = {}
    for absolute_path, origin in load_json(path, {}).items():
        offending = comments_added_since(origin["repo"], origin["tree"], absolute_path, options)
        if offending:
            remaining[absolute_path] = origin
            report[absolute_path] = offending
    save_json(path, remaining)

    if report:
        block(comment_reason(report, options["no_azdo_refs"], "Before finishing: earlier shell writes left"))


def announce_mode():
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": MODE_INSTRUCTIONS[shell_writes_mode()],
        }
    }))


def block(reason):
    print(json.dumps({"decision": "block", "reason": reason}))
    sys.exit(0)


def comment_reason(offending_by_file, no_azdo_refs, opening):
    backlog_guidance = (
        "Backlog item references (AB#1234) must not appear in comments at all: keep them in the commit "
        "message or the pull request, per the ticket references section of rules/self-documenting-code.md."
        if no_azdo_refs
        else "A workaround comment must reference its backlog item (AB#)."
    )
    count = sum(len(lines) for lines in offending_by_file.values())
    located = [f"{path}: {line}" if path else line for path, lines in offending_by_file.items() for line in lines]
    return (
        f"{opening} {count} code comment line(s): {'; '.join(located[:5])}. "
        "Per rules/self-documenting-code.md the default is no comment, and this overrides the harness "
        "comment-density instruction. Remove the comment(s) and let names, structure, and exception "
        "messages carry the intent. A comment is allowed only when it gives non-obvious why that the "
        f"code cannot. {backlog_guidance} If the user explicitly asked for this comment, they can add "
        "it by hand."
    )


def check_tool_call(payload, options):
    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    if tool_name == "Bash":
        if shell_writes_mode() == "check":
            snapshot_before_shell_write(payload)
            return
        route = shell_file_edits(tool_input) if options["no_shell_file_edits"] else ""
        if route:
            deny(shell_edit_reason(route))
        return
    offending = added_comments(
        tool_name,
        tool_input,
        allow_single_line=options["allow_single_line"],
        no_azdo_refs=options["no_azdo_refs"],
        no_trailing_comments=options["no_trailing_comments"],
    )
    if offending:
        deny(comment_reason({"": offending}, options["no_azdo_refs"], "This edit adds"))


def main():
    try:
        payload = json.load(sys.stdin)
        options = options_from(sys.argv[1:])
        event = payload.get("hook_event_name") or "PreToolUse"
        if event == "SessionStart":
            announce_mode()
        elif event == "PreToolUse":
            check_tool_call(payload, options)
        elif shell_writes_mode() != "check":
            pass
        elif event == "PostToolUse" and payload.get("tool_name") == "Bash":
            check_after_shell_write(payload, options)
        elif event == "Stop":
            check_before_stop(payload, options)
    except Exception:
        sys.exit(0)
    sys.exit(0)


if __name__ == "__main__":
    main()

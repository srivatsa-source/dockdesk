"""Markdown, MDX, agent-rule, and best-effort RST claim extractor."""

from __future__ import annotations

import json
import re
import shlex
import unicodedata
from pathlib import Path
from typing import Any, Optional

from markdown_it import MarkdownIt
from markdown_it.token import Token

from dockdesk._compat import tomllib
from dockdesk.extract.claims import Claim, ClaimKind

_MD = MarkdownIt("commonmark").enable("table")

IGNORE_FILE_RE = re.compile(r"<!--\s*dockdesk-ignore-file\s*-->")
IGNORE_NEXT_RE = re.compile(r"<!--\s*dockdesk-ignore\s*-->")
HTML_ANCHOR_RE = re.compile(
    r"""<(?:a|span|div|section|h[1-6])\s+[^>]*(?:id|name)=["']([^"']+)["']""",
    re.IGNORECASE,
)
CUSTOM_HEADING_ID_RE = re.compile(r"\s*\{#([A-Za-z0-9_-]+)\}\s*$")
MYST_TARGET_RE = re.compile(r"^\(([A-Za-z0-9_-]+)\)=\s*$", re.MULTILINE)

SHELL_LANGS = frozenset({
    "bash", "sh", "shell", "zsh", "console", "terminal",
    "pwsh", "powershell", "cmd", "fish",
})
DOTENV_LANGS = frozenset({"env", "dotenv", "ini", "properties"})
CONFIG_LANGS = frozenset({"yaml", "yml", "toml", "json", "jsonc"})

KNOWN_RUNNERS = frozenset({
    "npm", "pnpm", "yarn", "bun", "make", "just", "poe",
    "docker", "docker-compose",
})

# Standard OS / CI / POSIX / placeholder UPPER_SNAKE tokens that should not be
# flagged as project env vars when seen in general prose.
COMMON_NON_PROJECT_ENV_VARS = frozenset({
    "PATH", "HOME", "USER", "SHELL", "TERM", "EDITOR", "VISUAL", "PWD", "OLDPWD",
    "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL", "LC_COLLATE", "LC_CTYPE", "LC_MESSAGES",
    "LC_MONETARY", "LC_NUMERIC", "LC_TIME", "TZ", "CI", "TTY",
    "NO_COLOR", "FORCE_COLOR", "CLICOLOR", "CLICOLOR_FORCE",
    "DISPLAY", "HOSTNAME", "LOGNAME", "PAGER", "MANPATH", "PS1", "PS2",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS",
    "PYTHONPATH", "PYTHONHOME", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE",
    "PYTHONEXECUTABLE", "PYTHONIOENCODING", "PYTHONWARNINGS",
    "PATHEXT", "SYSTEMROOT", "SystemRoot", "COMSPEC", "WINDIR", "HOMEPATH",
    "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "VIRTUAL_ENV", "CONDA_DEFAULT_ENV", "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL",
    "UV_CACHE_DIR", "UV_PYTHON", "NODE_ENV", "NODE_OPTIONS", "NPM_TOKEN",
    "CARGO_HOME", "RUSTUP_HOME", "GOPATH", "GOROOT", "GOBIN", "CGO_ENABLED",
    "GITHUB_TOKEN", "GH_TOKEN", "GITHUB_SHA", "GITHUB_REF", "GITHUB_WORKSPACE",
    "GITHUB_REPOSITORY", "GITHUB_ACTIONS", "GITHUB_EVENT_NAME", "GITHUB_OUTPUT",
    "GITHUB_ENV", "GITHUB_PATH", "GITHUB_ACTOR", "GITHUB_RUN_ID", "GITHUB_RUN_NUMBER",
    "GITHUB_HEAD_REF", "GITHUB_BASE_REF", "GITHUB_SERVER_URL", "GITHUB_API_URL",
    "GITHUB_EVENT_PATH", "GITHUB_WORKFLOW", "GITHUB_JOB", "GITHUB_ACTION",
    "GITHUB_STEP_SUMMARY", "GITHUB_STATE", "RUNNER_OS", "RUNNER_ARCH", "CI_COMMIT_SHA",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION", "AWS_REGION",
    "AWS_ROLE_ARN", "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_SESSION_TOKEN", "AWS_PROFILE",
    "DOCKER_HOST", "VERCEL", "VERCEL_ENV", "VERCEL_URL", "VERCEL_REGION",
    "SNAPCRAFT_BUILD_ENVIRONMENT_CPU", "SNAPCRAFT_BUILD_ENVIRONMENT_MEMORY",
    "UTF_8", "ISO_8601", "RFC_3339", "ASCII_ONLY",
    "HTTP_OK", "HTTP_NOT_FOUND", "HTTP_INTERNAL_SERVER_ERROR",
    "SIGKILL", "SIGTERM", "SIGINT", "SIGHUP", "SIGQUIT",
    "ENOENT", "EACCES", "EEXIST", "EINVAL", "EPERM", "EADDRINUSE",
    "TRUE", "FALSE", "NULL", "NONE", "DEFAULT", "UNKNOWN",
    "YOUR_API_KEY", "YOUR_TOKEN", "MY_VAR", "FOO_BAR", "EXAMPLE_VAR", "TEST_VAR",
})

ENV_VAR_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")
ENV_CONTEXT_RE = re.compile(
    r"\b(env(?:ironment)?(?:\s+var(?:iable)?s?)?|export|dotenv|\.env|os\.environ|os\.getenv|process\.env)\b",
    re.IGNORECASE,
)

CLI_FLAG_RE = re.compile(r"(?<![A-Za-z0-9_.-])(--[a-zA-Z0-9][a-zA-Z0-9_-]*)")

# Version patterns with explicit requirement / compatibility / badge context
PYTHON_VER_RE = re.compile(
    r"(?:requires?\s+python|python\s*(?:>=|==|~=|version)?\s*|requires-python\s*=\s*[\"']?)"
    r"\s*(>=|==|~=|v)?\s*(\d+\.\d+(?:\.\d+)?)\s*(\+|or\s+(?:higher|newer|later|above))?",
    re.IGNORECASE,
)
NODE_VER_RE = re.compile(
    r"(?:requires?\s+node(?:\.js)?|node(?:\.js)?\s*(?:>=|version)?\s*)"
    r"\s*(>=|v)?\s*(\d+(?:\.\d+)?)\s*(\+|or\s+(?:higher|newer|later|above))?",
    re.IGNORECASE,
)
GO_VER_RE = re.compile(
    r"(?:requires?\s+go|go\s*(?:>=|version)\s*)\s*(>=|v)?\s*(\d+\.\d+(?:\.\d+)?)\s*(\+)?",
    re.IGNORECASE,
)
RUST_VER_RE = re.compile(
    r"(?:msrv|requires?\s+rust|rust\s*(?:>=|version)\s*)\s*(>=|v)?\s*(\d+\.\d+(?:\.\d+)?)\s*(\+)?",
    re.IGNORECASE,
)
BADGE_VER_RE = re.compile(
    r"img\.shields\.io/badge/(python|node|nodejs|go|rust)-([0-9][0-9._]*?(?:\+|%2B)?)-",
    re.IGNORECASE,
)

# File path heuristics
KNOWN_FILE_EXTS = frozenset({
    ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts",
    ".go", ".rs", ".java", ".rb", ".sh", ".ps1", ".bat",
    ".toml", ".yaml", ".yml", ".json", ".jsonc", ".md", ".mdx", ".rst", ".mdc",
    ".sql", ".graphql", ".proto", ".css", ".scss", ".html", ".svg",
    ".lock", ".txt", ".cfg", ".ini", ".env", ".example",
})
KNOWN_EXACT_FILENAMES = frozenset({
    "Dockerfile", "Makefile", "justfile", "Justfile", "README.md", "AGENTS.md",
    "CLAUDE.md", "GEMINI.md", "CONTRIBUTING.md", "LICENSE",
    "pyproject.toml", "package.json", "package-lock.json", "pnpm-lock.yaml",
    "yarn.lock", "Cargo.toml", "Cargo.lock", "go.mod", "go.sum",
    ".gitignore", ".pre-commit-config.yaml", ".nvmrc", ".python-version",
    "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml",
})
IGNORED_PATH_PREFIXES = (
    "http://", "https://", "//", "mailto:", "tel:", "javascript:", "data:",
    "~/", "~\\", "example.com/", "example.org/", "localhost/",
    "/dev/", "/tmp/", "/usr/", "/etc/", "/var/", "/bin/", "/proc/", "/opt/",
    "/api/", "/v1/", "/v2/", "/v3/",
    "application/", "text/", "image/", "audio/", "video/", "font/", "multipart/",
    "origin/", "refs/", "heads/", "tags/",
    "dist/", "build/", ".venv/", "venv/", "node_modules/", "__pycache__/",
    ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", ".dockdesk/", "target/",
    "coverage/", ".next/", ".nuxt/", "out/",
)
PLACEHOLDER_SUBSTRINGS = (
    "<", ">", "{", "}", "*", "?", "$", "...", "path/to/", "your-", "your_", "my-", "my_",
)
PLACEHOLDER_FILENAMES = frozenset({
    "foo.py", "bar.py", "example.py",
    "foo.js", "bar.js", "example.js", "example.json", "example.yaml", "example.yml",
    "file.py", "file.txt", "output.txt", "input.txt", "config.example.json",
})
_CHANGELOG_FILE_RE = re.compile(
    r"^(?:changelog|changes|history|releases|release[-_]notes)\b", re.I
)
_ENV_NEGATION_OR_ERR_RE = re.compile(
    r"\b(?:there is no|does not exist|no such|was removed|"
    r"been removed|raises?|throws?|error code)\b",
    re.I,
)
_TUTORIAL_PATH_LINE_RE = re.compile(
    r"(?:\b(?:create(?:\s+an?|\s+the)?(?:\s+new)?\s+file|create\s+`|"
    r"create\s+or\s+edit|create\s+or\s+update|add\s+a\s+(?:new\s+)?file|"
    r"add\s+the\s+following|add\s+a\s+\w+\s+at|replace\s+`|write\s+`|reads\s+`|"
    r"new\s+file|save\s+(?:it\s+)?(?:as|to)|write\s+(?:this\s+|the\s+following\s+)?to|"
    r"generat(?:e|es|ed|ing)\s+`|into\s+`|logged\s+under|for\s+example|e\.g\.|"
    r"zum\s+beispiel|erstelle\s+`|kreirajte\s+`|crea\s+`|crie\s+`|legg\s+til|"
    r"in\s+place\s+of\b|python\s+port\s+of|ts-sdk\s+equivalent|js\s+equivalent|"
    r"would\s+point\s+at\s+nothing|outside\s+the\s+repo|your\s+root\s+`)\b|"
    r"oluştur|добавьте|作成)",
    re.I,
)
_PATTERN_EXAMPLE_LINE_RE = re.compile(
    r"(?:\*\.[a-z0-9]+|\{[+a-z_][a-z0-9_]*\}|run-XX|\bno match\b)",
    re.I,
)
_PKG_RUNNER_RE = re.compile(r"\b(?:uv|pip|pipx|poetry|npm|pnpm|yarn|bun)\b", re.I)
_PKG_RUNNER_FLAGS = frozenset({"--with", "--frozen", "--editable", "--upgrade"})


def github_slug(heading_text: str) -> str:
    """Convert markdown heading text into a GitHub-compatible anchor slug."""
    cleaned = CUSTOM_HEADING_ID_RE.sub("", heading_text).strip().lower()
    out: list[str] = []
    for ch in cleaned:
        if ch.isalnum() or ch in ("_", "-") or unicodedata.category(ch).startswith("M"):
            out.append(ch)
        elif ch == " ":
            out.append("-")
    return "".join(out)


def extract_heading_slugs(content: str) -> set[str]:
    """Extract all valid heading and explicit HTML anchor slugs from a markdown document."""
    slugs: set[str] = set()
    counts: dict[str, int] = {}

    for match in HTML_ANCHOR_RE.finditer(content):
        slugs.add(match.group(1).lower())
    for match in MYST_TARGET_RE.finditer(content):
        slugs.add(match.group(1).lower())

    tokens = _MD.parse(content)
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type == "heading_open" and i + 1 < len(tokens):
            inline_tok = tokens[i + 1]
            raw_heading = _inline_plain_text(inline_tok)
            custom = CUSTOM_HEADING_ID_RE.search(raw_heading)
            if custom:
                slugs.add(custom.group(1).lower())
            base = github_slug(raw_heading)
            if base:
                idx = counts.get(base, 0)
                counts[base] = idx + 1
                slug = base if idx == 0 else f"{base}-{idx}"
                slugs.add(slug)
        i += 1
    return slugs


def _inline_plain_text(inline_tok: Token) -> str:
    if not inline_tok.children:
        return inline_tok.content
    parts: list[str] = []
    for child in inline_tok.children:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
    return "".join(parts)


def _compute_suppressions(lines: list[str]) -> tuple[bool, set[int]]:
    """Return (ignore_file, ignored_line_numbers_1based) outside fenced code blocks."""
    ignored_lines: set[int] = set()
    in_fence = False
    fence_char = ""
    pending_next = False

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker
                if pending_next:
                    ignored_lines.add(idx)
                    pending_next = False
                continue
            if marker == fence_char:
                in_fence = False
                fence_char = ""
                continue

        if in_fence:
            if idx - 1 in ignored_lines:
                ignored_lines.add(idx)
            continue

        if IGNORE_FILE_RE.search(line):
            return True, set()

        if IGNORE_NEXT_RE.search(line):
            ignored_lines.add(idx)
            # If the line is only a comment, also suppress the next non-blank line/block.
            without_comment = IGNORE_NEXT_RE.sub("", line).strip()
            if not without_comment:
                pending_next = True
            continue

        if pending_next and stripped:
            ignored_lines.add(idx)
            pending_next = False

    return False, ignored_lines


def _is_suppressed(ignored_lines: set[int], line_start: int, line_end: int) -> bool:
    return any(ln in ignored_lines for ln in range(line_start, line_end + 1))


def _strip_dot_slash(path_str: str) -> str:
    while path_str.startswith("./"):
        path_str = path_str[2:]
    return path_str


def _looks_like_file_path(token: str) -> bool:
    """Return True if inline code token looks like a concrete repo file or dir path."""
    s = token.strip()
    if not s or " " in s or "\t" in s or len(s) > 180:
        return False
    if s.startswith(("-", "@", "#", "!", "/")):
        return False
    lower = s.lower()
    if lower.startswith(IGNORED_PATH_PREFIXES):
        return False
    if any(ph in lower for ph in PLACEHOLDER_SUBSTRINGS):
        return False
    if "://" in s or "=" in s or "(" in s or ")" in s or "," in s or "|" in s:
        return False
    if s in KNOWN_EXACT_FILENAMES:
        return True
    if "/" in s:
        # Must look like a relative path, not e.g. "true/false", "yes/no", "a/b"
        parts = [p for p in s.strip("/").split("/") if p]
        if len(parts) < 2 and not s.endswith("/"):
            return False
        if all(len(p) <= 2 for p in parts):
            return False
        if lower in {"true/false", "yes/no", "on/off", "read/write", "get/set", "and/or"}:
            return False
        last = parts[-1]
        if last.lower() in PLACEHOLDER_FILENAMES:
            return False
        # Require either a file extension or a trailing slash
        dot = last.rfind(".")
        if dot > 0:
            ext = last[dot:].lower()
            return ext in KNOWN_FILE_EXTS
        return s.endswith("/")
    # Single filename without slash: must have a known code/config/doc extension
    if s.startswith(".") and s.count(".") == 1:
        return s in KNOWN_EXACT_FILENAMES
    dot = s.rfind(".")
    if dot <= 0:
        return False
    if lower in PLACEHOLDER_FILENAMES:
        return False
    ext = s[dot:].lower()
    # Skip version-like tokens (e.g. v1.2, 3.11) or dotted module names like os.path
    if s.startswith("v") and s[1:2].isdigit():
        return False
    if ext not in KNOWN_FILE_EXTS:
        return False
    stem = s[:dot]
    return bool(stem) and not stem.isdigit()


def _parse_shell_segments(block_text: str, start_line: int) -> list[tuple[int, str]]:
    """Split a shell block into (1-based line, command) segments, handling continuations."""
    raw_lines = block_text.splitlines()
    joined: list[tuple[int, str]] = []
    buf = ""
    buf_line = start_line

    for offset, raw in enumerate(raw_lines):
        ln = start_line + offset
        stripped = raw.strip()
        if not buf:
            buf_line = ln
        if stripped.endswith("\\"):
            buf += stripped[:-1] + " "
            continue
        buf += stripped
        if buf.strip():
            joined.append((buf_line, buf.strip()))
        buf = ""
    if buf.strip():
        joined.append((buf_line, buf.strip()))

    segments: list[tuple[int, str]] = []
    for ln, line_cmd in joined:
        if line_cmd.startswith("#"):
            continue
        # Strip interactive shell prompt prefixes
        for prefix in ("$ ", "> "):
            if line_cmd.startswith(prefix):
                line_cmd = line_cmd[len(prefix):].strip()
                break
        if not line_cmd or line_cmd.startswith("#"):
            continue
        # Split chained commands conservatively outside quotes
        for part in re.split(r"\s*(?:&&|\|\||;)\s*", line_cmd):
            part = part.strip()
            if part:
                segments.append((ln, part))
    return segments


def _extract_env_from_shell_segment(
    cmd: str, doc_path: str, ln: int, claims: list[Claim]
) -> Optional[str]:
    """Extract env_var claims from `export VAR=...` or `VAR=val cmd` and return remaining cmd."""
    if cmd.startswith("export "):
        rest = cmd[7:].strip()
        for part in rest.split():
            if "=" in part:
                name = part.split("=", 1)[0].strip()
                if ENV_VAR_RE.match(name) and name not in COMMON_NON_PROJECT_ENV_VARS:
                    claims.append(
                        Claim.create(
                            kind=ClaimKind.ENV_VAR.value,
                            doc_path=doc_path,
                            line_start=ln,
                            line_end=ln,
                            raw_text=part,
                            normalized=name,
                            confidence=0.95,
                            metadata={"context": "shell_export"},
                        )
                    )
        return None

    # Leading inline env assignments passed to a command: FOO=1 BAR=2 mycmd ...
    tokens = cmd.split()
    idx = 0
    pending: list[tuple[str, str]] = []
    while idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-"):
        name = tokens[idx].split("=", 1)[0]
        if ENV_VAR_RE.match(name) and name not in COMMON_NON_PROJECT_ENV_VARS:
            pending.append((name, tokens[idx]))
        idx += 1
    if idx >= len(tokens):
        # Standalone `SERVER_PID=$!` sets a script var, not an env var.
        return None
    for name, raw_assign in pending:
        claims.append(
            Claim.create(
                kind=ClaimKind.ENV_VAR.value,
                doc_path=doc_path,
                line_start=ln,
                line_end=ln,
                raw_text=raw_assign,
                normalized=name,
                confidence=0.9,
                metadata={"context": "shell_export"},
            )
        )
    return " ".join(tokens[idx:])


def _parse_cli_invocation(
    cmd: str, cli_names: set[str]
) -> tuple[Optional[str], Optional[str], list[str]]:
    """Parse a single command segment into (runner_command, project_cli_name, flags).

    Returns:
        (cli_command_normalized, matched_project_cli, cli_flags)
    """
    try:
        tokens = shlex.split(cmd, posix=True)
    except ValueError:
        tokens = cmd.split()
    if not tokens:
        return None, None, []

    head = Path(tokens[0]).name.lower()
    if head in {"sudo", "env", "time", "command"} and len(tokens) > 1:
        tokens = tokens[1:]
        head = Path(tokens[0]).name.lower()

    # Check runner commands: npm/pnpm/yarn/bun/make/just/poe/docker-compose
    cli_command: Optional[str] = None
    matched_project_cli: Optional[str] = None

    if head in {"npm", "pnpm", "yarn", "bun"} and len(tokens) >= 2:
        sub = tokens[1]
        ph = ("<", ">", "{", "}", "*", "?")
        if sub == "run" and len(tokens) >= 3 and not tokens[2].startswith("-"):
            target = tokens[2]
            if not any(ch in target for ch in ph):
                cli_command = f"{head} run {target}"
        elif not sub.startswith("-") and not any(ch in sub for ch in ph):
            cli_command = f"{head} {sub}"
    elif head in {"make", "just", "poe"} and len(tokens) >= 2:
        mk_target = next((t for t in tokens[1:] if not t.startswith("-") and "=" not in t), None)
        if mk_target and not any(ch in mk_target for ch in ("<", ">", "[", "]", "*")):
            cli_command = f"{head} {mk_target}"
    elif head == "docker" and len(tokens) >= 4 and tokens[1] == "compose":
        if tokens[2] in {"up", "run", "exec", "build", "logs", "restart", "stop", "start"}:
            svc = next((t for t in tokens[3:] if not t.startswith("-")), None)
            if svc and not any(ch in svc for ch in ("<", ">", "[", "]", "*")):
                cli_command = f"docker compose {tokens[2]} {svc}"
    elif (
        head == "docker-compose"
        and len(tokens) >= 3
        and tokens[1] in {"up", "run", "exec", "build", "logs", "restart", "stop", "start"}
    ):
        svc = next((t for t in tokens[2:] if not t.startswith("-")), None)
        if svc and not any(ch in svc for ch in ("<", ">", "[", "]", "*")):
            cli_command = f"docker compose {tokens[1]} {svc}"

    # Check project's own CLI invocations: `<cli>`, `uvx <cli>`, `pipx run <cli>`, `python -m <cli>`
    raw_head = Path(tokens[0]).name
    arg_start = 1
    if head in cli_names and (raw_head == head or raw_head.islower()):
        matched_project_cli = head
    elif head in {"uvx", "npx"} and len(tokens) >= 2:
        cand = Path(tokens[1]).name.lower().split("@")[0]
        if cand in cli_names:
            matched_project_cli = cand
            arg_start = 2
    elif head in {"uv", "poetry", "pipx", "pipenv"} and len(tokens) >= 2:
        sub = tokens[1]
        if head in {"uv", "poetry", "pipx"} and sub == "run" and len(tokens) >= 3:
            cand = Path(tokens[2]).name.lower()
            if cand in cli_names:
                matched_project_cli = cand
                arg_start = 3
            elif cand == "poe" and len(tokens) >= 4 and not tokens[3].startswith("-"):
                cli_command = f"poe {tokens[3]}"
            elif head in {"uv", "poetry"} and not tokens[2].startswith("-"):
                cli_command = f"{head} run {tokens[2]}"
        elif head in {"uv", "poetry", "pipenv"} and sub in {
            "install", "sync", "add", "lock", "run"
        }:
            cli_command = f"{head} {sub}"
    elif head in {"python", "python3", "py"} and len(tokens) >= 3 and tokens[1] == "-m":
        mod = tokens[2].split(".")[0].lower()
        if mod in cli_names:
            matched_project_cli = mod
            arg_start = 3

    flags: list[str] = []
    if matched_project_cli is not None:
        if arg_start < len(tokens):
            first_arg = tokens[arg_start]
            rest_tokens = tokens[arg_start:]
            forwarded_cmd = bool(
                rest_tokens
                and rest_tokens[0]
                in {"python", "python3", "py", "pip", "pip3", "uv", "exec", "sh", "bash"}
            )
            # Only treat the immediate first argument as a subcommand when it is a clean
            # single identifier (never a flag value, quoted prompt, or forwarded runner).
            if (
                cli_command is None
                and not forwarded_cmd
                and not first_arg.startswith("-")
                and re.match(r"^[a-zA-Z][a-zA-Z0-9_-]{0,39}$", first_arg)
            ):
                cli_command = f"{matched_project_cli} {first_arg}"
        else:
            forwarded_cmd = False
            rest_tokens = []

        if not forwarded_cmd:
            for tok in rest_tokens:
                if tok == "--":
                    break
                if tok.startswith("--") and len(tok) > 2:
                    flag_name = tok.split("=", 1)[0]
                    if re.match(r"^--[a-zA-Z0-9][a-zA-Z0-9_-]*$", flag_name):
                        flags.append(flag_name)

    return cli_command, matched_project_cli, flags


def _parse_yaml_keys(text: str) -> list[str]:
    """Extract top-level and dotted YAML keys without external PyYAML dependency."""
    keys: list[str] = []
    stack: list[tuple[int, str]] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith(("#", "---", "...")):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if stripped.startswith("- "):
            continue
        m = re.match(r"""^([A-Za-z0-9_.-]+)\s*:\s*(.*)$""", stripped)
        if not m:
            continue
        key = m.group(1)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        full_key = ".".join([p[1] for p in stack] + [key])
        keys.append(full_key)
        if not m.group(2) or m.group(2).startswith("#"):
            stack.append((indent, key))
    return keys


def _flatten_mapping_keys(data: Any, prefix: str = "") -> list[str]:
    keys: list[str] = []
    if isinstance(data, dict):
        for k, v in data.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            keys.append(full)
            keys.extend(_flatten_mapping_keys(v, full))
    return keys


def _extract_config_keys(lang: str, block_text: str) -> list[str]:
    try:
        if lang in ("json", "jsonc"):
            cleaned = re.sub(r"^\s*//.*$", "", block_text, flags=re.MULTILINE)
            data = json.loads(cleaned)
            return _flatten_mapping_keys(data)
        if lang == "toml":
            data = tomllib.loads(block_text)
            return _flatten_mapping_keys(data)
        if lang in ("yaml", "yml"):
            return _parse_yaml_keys(block_text)
    except Exception:
        return []
    return []


def _extract_versions_from_text(
    text: str, doc_path: str, line_num: int, claims: list[Claim]
) -> None:
    """Extract runtime version claims from prose when stated as requirements."""
    # Skip prose describing language history ("in Python 3.12", "added in Node 18")
    lower = text.lower()
    if (
        re.search(r"\b(added in|introduced in|since python|in python \d)\b", lower)
        and "require" not in lower
        and ">=" not in lower
        and "+" not in lower
    ):
        return

    for runtime, regex in (
        ("python", PYTHON_VER_RE),
        ("node", NODE_VER_RE),
        ("go", GO_VER_RE),
        ("rust", RUST_VER_RE),
    ):
        for m in regex.finditer(text):
            op = (m.group(1) or "").strip()
            ver = m.group(2)
            plus = bool(m.group(3))
            before = lower[max(0, m.start() - 28):m.start()]
            after = lower[m.end():min(len(lower), m.end() + 36)]
            matched_lower = m.group(0).lower()
            if re.search(
                r"\b(?:below|under|before|older than|earlier than|"
                r"not supported|no longer supported|unsupported|drop(?:ped)?|previous|"
                r"included (?:in|with)|added in|introduced in|shipped (?:in|with))\b",
                before,
            ) or re.search(
                r"\b(?:and earlier|and older|or earlier|or older|not supported|"
                r"is no longer supported|are no longer supported|no longer supported|"
                r"are not supported|is not supported|deprecated|eol|"
                r"end[- ]of[- ]life|dropped)\b",
                after,
            ):
                continue
            local_has_req = (
                "require" in matched_lower
                or "require" in before
                or "minimum" in before
                or "at least" in before
                or "version" in matched_lower
                or "version" in before
            )
            # Only emit when there's a local requirement/range signal
            if not (op or plus or local_has_req):
                continue
            spec = f"=={ver}" if op == "==" else f">={ver}"
            claims.append(
                Claim.create(
                    kind=ClaimKind.VERSION.value,
                    doc_path=doc_path,
                    line_start=line_num,
                    line_end=line_num,
                    raw_text=m.group(0).strip(),
                    normalized=f"{runtime}:{spec}",
                    confidence=0.9,
                    metadata={
                        "runtime": runtime,
                        "version": ver,
                        "operator": op or ("+" if plus else ""),
                    },
                )
            )


def extract_claims_from_file(
    doc_path: Path,
    repo_root: Path,
    cli_names: Optional[set[str]] = None,
) -> list[Claim]:
    """Extract all verifiable claims from a single documentation or agent file."""
    try:
        content = doc_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    # Strip MDX JSX comments (`{/* ... */}`) while preserving line count
    if doc_path.suffix.lower() == ".mdx":
        content = re.sub(
            r"\{\s*/\*[\s\S]*?\*/\s*\}",
            lambda m: "\n" * m.group(0).count("\n"),
            content,
        )

    rel_doc = doc_path.resolve().relative_to(repo_root.resolve()).as_posix()
    lines = content.splitlines()
    ignore_file, ignored_lines = _compute_suppressions(lines)
    if ignore_file:
        return []

    known_clis = {c.lower() for c in (cli_names or set())}
    is_changelog = bool(_CHANGELOG_FILE_RE.match(doc_path.name))
    claims: list[Claim] = []

    if doc_path.suffix.lower() == ".rst":
        _extract_rst_claims(lines, rel_doc, known_clis, ignored_lines, claims)
        return claims

    tokens = _MD.parse(content)
    current_heading = ""

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type == "heading_open" and i + 1 < len(tokens):
            current_heading = _inline_plain_text(tokens[i + 1])

        if tok.type in ("fence", "code_block"):
            if tok.map:
                block_start = tok.map[0] + 1
                block_end = max(block_start, tok.map[1])
                content_start = block_start + 1 if tok.type == "fence" else block_start
            else:
                block_start = block_end = content_start = 1

            if _is_suppressed(ignored_lines, block_start, block_end):
                i += 1
                continue

            raw_info = (tok.info or "").strip()
            lang = raw_info.split()[0].lower().split("{", 1)[0] if raw_info else ""
            prev_line = next(
                (
                    lines[pidx].strip()
                    for pidx in range(block_start - 2, max(-1, block_start - 5), -1)
                    if 0 <= pidx < len(lines) and lines[pidx].strip()
                ),
                "",
            )

            if (not is_changelog) and (lang in DOTENV_LANGS or ".env" in prev_line.lower()):
                for offset, line_txt in enumerate(tok.content.splitlines()):
                    ln = content_start + offset
                    if _is_suppressed(ignored_lines, ln, ln):
                        continue
                    s = line_txt.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    key = s.split("=", 1)[0].strip()
                    if key.startswith("export "):
                        key = key[7:].strip()
                    if ENV_VAR_RE.match(key) and key not in COMMON_NON_PROJECT_ENV_VARS:
                        claims.append(
                            Claim.create(
                                kind=ClaimKind.ENV_VAR.value,
                                doc_path=rel_doc,
                                line_start=ln,
                                line_end=ln,
                                raw_text=s,
                                normalized=key,
                                confidence=0.95,
                                metadata={"context": "dotenv", "heading": current_heading},
                            )
                        )
            elif (not is_changelog) and (
                lang in SHELL_LANGS
                or (
                    lang == ""
                    and any(ln.lstrip().startswith("$ ") for ln in tok.content.splitlines())
                )
            ):
                for ln, seg in _parse_shell_segments(tok.content, content_start):
                    if _is_suppressed(ignored_lines, ln, ln):
                        continue
                    rem = _extract_env_from_shell_segment(seg, rel_doc, ln, claims)
                    if not rem:
                        continue
                    cli_cmd, matched_cli, flags = _parse_cli_invocation(rem, known_clis)
                    if cli_cmd:
                        claims.append(
                            Claim.create(
                                kind=ClaimKind.CLI_COMMAND.value,
                                doc_path=rel_doc,
                                line_start=ln,
                                line_end=ln,
                                raw_text=rem,
                                normalized=cli_cmd,
                                confidence=0.95,
                                metadata={"cli": matched_cli or "", "heading": current_heading},
                            )
                        )
                    for fl in flags:
                        claims.append(
                            Claim.create(
                                kind=ClaimKind.CLI_FLAG.value,
                                doc_path=rel_doc,
                                line_start=ln,
                                line_end=ln,
                                raw_text=rem,
                                normalized=fl,
                                confidence=0.95,
                                metadata={"cli": matched_cli or "", "heading": current_heading},
                            )
                        )
            elif (not is_changelog) and lang in CONFIG_LANGS:
                # Record preceding line and heading as config hint
                hint = f"{current_heading} {prev_line}".strip()
                keys = _extract_config_keys(lang, tok.content)
                for key in keys:
                    claims.append(
                        Claim.create(
                            kind=ClaimKind.CONFIG_KEY.value,
                            doc_path=rel_doc,
                            line_start=block_start,
                            line_end=block_end,
                            raw_text=key,
                            normalized=key,
                            confidence=0.8,
                            metadata={"lang": lang, "hint": hint, "heading": current_heading},
                        )
                    )

        elif tok.type == "inline" and tok.children:
            cur_line = (tok.map[0] + 1) if tok.map else 1
            in_link = False
            for child in tok.children:
                if child.type in ("softbreak", "hardbreak"):
                    cur_line += 1
                    continue
                if _is_suppressed(ignored_lines, cur_line, cur_line):
                    if child.type == "link_open":
                        in_link = True
                    elif child.type == "link_close":
                        in_link = False
                    continue

                line_text = lines[cur_line - 1] if 1 <= cur_line <= len(lines) else ""

                if child.type == "link_open":
                    in_link = True
                    href = str(child.attrGet("href") or "").strip()
                    href_path = href.split("#", 1)[0].split("?", 1)[0]
                    is_site_route = href.startswith("/") and (
                        "?" in href or "." not in Path(href_path).name
                    )
                    is_gh_relative_ui = href.startswith(("../", "../../")) and (
                        "/actions/" in href or "/issues/" in href or "/pulls/" in href
                    )
                    if (
                        href
                        and not is_site_route
                        and not is_gh_relative_ui
                        and not href.startswith(
                            ("http://", "https://", "mailto:", "tel:", "javascript:", "data:")
                        )
                        and not any(ph in href for ph in ("<", ">", "{", "}", "*"))
                    ):
                        claims.append(
                            Claim.create(
                                kind=ClaimKind.LINK.value,
                                doc_path=rel_doc,
                                line_start=cur_line,
                                line_end=cur_line,
                                raw_text=href,
                                normalized=href,
                                confidence=1.0,
                                metadata={"heading": current_heading},
                            )
                        )
                elif child.type == "link_close":
                    in_link = False
                elif child.type == "image":
                    src = str(child.attrGet("src") or "")
                    badge = BADGE_VER_RE.search(src)
                    if badge:
                        rt = badge.group(1).lower()
                        if rt == "nodejs":
                            rt = "node"
                        raw_v = badge.group(2).replace("%2B", "+")
                        has_plus = raw_v.endswith("+")
                        ver = raw_v.rstrip("+").replace("_", ".")
                        if ver and ver[0].isdigit():
                            claims.append(
                                Claim.create(
                                    kind=ClaimKind.VERSION.value,
                                    doc_path=rel_doc,
                                    line_start=cur_line,
                                    line_end=cur_line,
                                    raw_text=src,
                                    normalized=f"{rt}:>={ver}" if has_plus else f"{rt}:=={ver}",
                                    confidence=0.95,
                                    metadata={"runtime": rt, "version": ver, "badge": True},
                                )
                            )
                elif child.type == "code_inline":
                    code_txt = child.content.strip()
                    if not code_txt:
                        continue
                    if (not is_changelog) and " " in code_txt:
                        cli_cmd, matched_cli, flags = _parse_cli_invocation(code_txt, known_clis)
                        if cli_cmd:
                            claims.append(
                                Claim.create(
                                    kind=ClaimKind.CLI_COMMAND.value,
                                    doc_path=rel_doc,
                                    line_start=cur_line,
                                    line_end=cur_line,
                                    raw_text=code_txt,
                                    normalized=cli_cmd,
                                    confidence=0.95,
                                    metadata={"cli": matched_cli or ""},
                                )
                            )
                        for fl in flags:
                            claims.append(
                                Claim.create(
                                    kind=ClaimKind.CLI_FLAG.value,
                                    doc_path=rel_doc,
                                    line_start=cur_line,
                                    line_end=cur_line,
                                    raw_text=code_txt,
                                    normalized=fl,
                                    confidence=0.95,
                                    metadata={"cli": matched_cli or ""},
                                )
                            )
                        if cli_cmd or flags:
                            continue

                    # Standalone `--flag` in inline code near a known CLI name
                    if (
                        (not is_changelog)
                        and code_txt.startswith("--")
                        and re.match(r"^--[a-zA-Z0-9][a-zA-Z0-9_-]*(?:=.*)?$", code_txt)
                    ):
                        matched_on_line = next(
                            (
                                c
                                for c in known_clis
                                if re.search(rf"\b{re.escape(c)}\b", line_text, re.I)
                                or re.search(rf"\b{re.escape(c)}\b", current_heading, re.I)
                            ),
                            None,
                        )
                        if matched_on_line:
                            flag_name = code_txt.split("=", 1)[0]
                            if (
                                flag_name in _PKG_RUNNER_FLAGS
                                and _PKG_RUNNER_RE.search(line_text)
                            ):
                                continue
                            claims.append(
                                Claim.create(
                                    kind=ClaimKind.CLI_FLAG.value,
                                    doc_path=rel_doc,
                                    line_start=cur_line,
                                    line_end=cur_line,
                                    raw_text=code_txt,
                                    normalized=flag_name,
                                    confidence=0.9,
                                    metadata={"cli": matched_on_line, "heading": current_heading},
                                )
                            )
                            continue

                    # UPPER_SNAKE env var in inline code (including `$ENV_VAR` in env context)
                    has_dollar_prefix = code_txt.startswith("$") and len(code_txt) > 1
                    env_cand = code_txt[1:] if has_dollar_prefix else code_txt
                    if (
                        (not is_changelog)
                        and "_" in env_cand
                        and ENV_VAR_RE.match(env_cand)
                        and env_cand not in COMMON_NON_PROJECT_ENV_VARS
                        and not _ENV_NEGATION_OR_ERR_RE.search(line_text)
                    ):
                        has_env_ctx = bool(
                            ENV_CONTEXT_RE.search(line_text)
                            or ENV_CONTEXT_RE.search(current_heading)
                        )
                        if has_dollar_prefix and not has_env_ctx:
                            continue
                        claims.append(
                            Claim.create(
                                kind=ClaimKind.ENV_VAR.value,
                                doc_path=rel_doc,
                                line_start=cur_line,
                                line_end=cur_line,
                                raw_text=code_txt,
                                normalized=env_cand,
                                confidence=0.9 if has_env_ctx else 0.7,
                                metadata={
                                    "context": "inline",
                                    "has_env_context": has_env_ctx,
                                    "heading": current_heading,
                                },
                            )
                        )
                        continue

                    if (
                        not in_link
                        and _looks_like_file_path(code_txt)
                        and not _PATTERN_EXAMPLE_LINE_RE.search(line_text)
                    ):
                        tutorial_hint = bool(_TUTORIAL_PATH_LINE_RE.search(line_text))
                        claims.append(
                            Claim.create(
                                kind=ClaimKind.FILE_PATH.value,
                                doc_path=rel_doc,
                                line_start=cur_line,
                                line_end=cur_line,
                                raw_text=code_txt,
                                normalized=_strip_dot_slash(code_txt),
                                confidence=0.9,
                                metadata={
                                    "heading": current_heading,
                                    "tutorial_hint": tutorial_hint,
                                },
                            )
                        )
                elif child.type == "text" and not is_changelog:
                    _extract_versions_from_text(child.content, rel_doc, cur_line, claims)

        i += 1

    return claims


def _extract_rst_claims(
    lines: list[str],
    rel_doc: str,
    known_clis: set[str],
    ignored_lines: set[int],
    claims: list[Claim],
) -> None:
    """Best-effort claim extraction for reStructuredText documents."""
    rst_code_re = re.compile(r"``([^`]+)``")
    rst_link_re = re.compile(r"`[^`<]+<([^>]+)>`_")

    for ln, line in enumerate(lines, start=1):
        if _is_suppressed(ignored_lines, ln, ln):
            continue
        _extract_versions_from_text(line, rel_doc, ln, claims)
        for m in rst_link_re.finditer(line):
            href = m.group(1).strip()
            if href and not href.startswith(("http://", "https://", "mailto:")):
                claims.append(
                    Claim.create(
                        kind=ClaimKind.LINK.value,
                        doc_path=rel_doc,
                        line_start=ln,
                        line_end=ln,
                        raw_text=href,
                        normalized=href,
                        confidence=0.85,
                    )
                )
        for m in rst_code_re.finditer(line):
            code_txt = m.group(1).strip()
            if " " in code_txt:
                cli_cmd, matched_cli, flags = _parse_cli_invocation(code_txt, known_clis)
                if cli_cmd:
                    claims.append(
                        Claim.create(
                            kind=ClaimKind.CLI_COMMAND.value,
                            doc_path=rel_doc,
                            line_start=ln,
                            line_end=ln,
                            raw_text=code_txt,
                            normalized=cli_cmd,
                            confidence=0.85,
                            metadata={"cli": matched_cli or ""},
                        )
                    )
                for fl in flags:
                    claims.append(
                        Claim.create(
                            kind=ClaimKind.CLI_FLAG.value,
                            doc_path=rel_doc,
                            line_start=ln,
                            line_end=ln,
                            raw_text=code_txt,
                            normalized=fl,
                            confidence=0.85,
                            metadata={"cli": matched_cli or ""},
                        )
                    )
            elif _looks_like_file_path(code_txt):
                claims.append(
                    Claim.create(
                        kind=ClaimKind.FILE_PATH.value,
                        doc_path=rel_doc,
                        line_start=ln,
                        line_end=ln,
                        raw_text=code_txt,
                        normalized=_strip_dot_slash(code_txt),
                        confidence=0.85,
                    )
                )

"""Diff-driven change-scoped scanner for `--since` and `--staged`.

Parses `git diff -M REF...HEAD` (plus uncommitted working-tree changes) to find
identifiers that were removed or renamed, then checks only documentation files
that literally mention those identifiers. No full `FactIndex` is built.
"""

from __future__ import annotations

import difflib
import fnmatch
import json
import posixpath
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from dockdesk._compat import tomllib
from dockdesk.config import DockDeskConfig
from dockdesk.discovery import DOC_EXTENSIONS, is_doc_file
from dockdesk.extract.claims import Claim, ClaimKind
from dockdesk.facts.manifests import LOCKFILE_MANAGERS
from dockdesk.models import EditSuggestion, Finding
from dockdesk.verify.engine import VerifyResult

DOC_EXTS = DOC_EXTENSIONS | {".markdown", ".txt", ".adoc"}

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_FLAG_RE = re.compile(r"(?<![A-Za-z0-9_-])--[A-Za-z][A-Za-z0-9_-]*")

_ENV_PATTERNS = (
    re.compile(r"\bos\.environ(?:\.get)?\s*[\[(]\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]"),
    re.compile(r"\bos\.getenv\s*\(\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]"),
    re.compile(r"\bprocess\.env\.([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"\bprocess\.env\s*\[\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*\]"),
    re.compile(r"\bimport\.meta\.env\.([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"\bDeno\.env\.get\s*\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]"),
    re.compile(r"\bENV\s*\[\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]\s*\]"),
)
_DOTENV_RE = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]{2,})\s*=")

_CODE_EXTS = frozenset({
    ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts",
    ".go", ".rs", ".rb", ".sh", ".bash", ".zsh", ".fish", ".php", ".java", ".kt",
    ".kts", ".swift", ".cs", ".lua", ".pl", ".pm", ".ex", ".exs", ".scala", ".vue",
    ".svelte",
})
_LOCKFILE_NAMES = frozenset(LOCKFILE_MANAGERS)

_SUPPORTED_MANAGERS = frozenset({"npm", "pnpm", "yarn", "bun", "uv", "poetry", "pipenv"})

_RUNTIME_ALIASES: dict[str, re.Pattern[str]] = {
    "python": re.compile(r"\bpython3?\b", re.I),
    "node": re.compile(r"\bnode(?:\.js|js)?\b", re.I),
    "go": re.compile(r"\bgo(?:lang)?\b", re.I),
    "rust": re.compile(r"\brust(?:c)?\b", re.I),
}
_RUNTIME_LABELS = {
    "python": "Python",
    "node": "Node.js",
    "go": "Go",
    "rust": "Rust",
}
_MANAGER_COMMAND_RES: dict[str, re.Pattern[str]] = {
    "npm": re.compile(
        r"\bnpm\s+(?:install|ci|run|test|exec|init|publish|pack|version)\b"
        r"|\bnpx\s+\S+",
        re.I,
    ),
    "pnpm": re.compile(
        r"\bpnpm\s+(?:install|add|remove|run|test|exec|dlx|init|publish|pack)\b",
        re.I,
    ),
    "yarn": re.compile(
        r"\byarn\s+(?:install|add|remove|run|test|exec|init|publish|pack|dlx)\b",
        re.I,
    ),
    "bun": re.compile(
        r"\bbun\s+(?:install|add|remove|run|test|x|init|create)\b",
        re.I,
    ),
    "uv": re.compile(r"\buv\s+(?:sync|run|pip|venv|add|lock|tool)\b", re.I),
    "poetry": re.compile(
        r"\bpoetry\s+(?:install|add|remove|run|shell|build|publish|lock)\b",
        re.I,
    ),
    "pipenv": re.compile(
        r"\bpipenv\s+(?:install|sync|run|shell|update|lock)\b",
        re.I,
    ),
}
_SCRIPT_BUILTINS = frozenset({
    "install", "add", "remove", "update", "upgrade", "init", "create", "dlx",
    "exec", "publish", "pack", "link", "unlink", "why", "list", "outdated",
    "audit", "config", "store", "prune", "rebuild", "root", "bin", "env",
    "import", "patch", "deploy", "i", "x",
})


@dataclass
class _Hunk:
    old_start: int
    new_start: int
    removed: list[tuple[int, str]] = field(default_factory=list)
    added: list[tuple[int, str]] = field(default_factory=list)


@dataclass
class _FileDiff:
    old_path: str = ""
    new_path: str = ""
    added: bool = False
    deleted: bool = False
    renamed: bool = False
    hunks: list[_Hunk] = field(default_factory=list)


@dataclass
class _Cand:
    category: str
    token: str
    diff_file: str
    diff_line: int
    line_text: str
    hunk_key: tuple[str, str, str]


@dataclass
class _Removed:
    category: str
    token: str
    kind: str
    diff_file: str
    diff_line: int
    new_token: Optional[str] = None
    script_type: str = ""
    runtime: str = ""
    version_old: Optional[str] = None
    version_new: Optional[str] = None
    old_constraint: str = ""
    new_constraint: str = ""
    old_path: Optional[str] = None
    new_path: Optional[str] = None
    probes: tuple[str, ...] = ()


@dataclass
class _RuntimeConstraint:
    constraint: str
    line: int


def _run_git(root: Path, args: list[str], timeout: float = 15.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return proc.returncode, proc.stdout


def _parse_unified_diff(text: str) -> list[_FileDiff]:
    diffs: list[_FileDiff] = []
    cur: Optional[_FileDiff] = None
    hunk: Optional[_Hunk] = None
    old_line = 0
    new_line = 0
    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            if cur is not None:
                diffs.append(cur)
            rest = raw[len("diff --git "):]
            old_p = ""
            new_p = ""
            if rest.startswith("a/") and " b/" in rest:
                a, b = rest[2:].split(" b/", 1)
                old_p, new_p = a, b
            cur = _FileDiff(old_path=old_p, new_path=new_p)
            hunk = None
            old_line = 0
            new_line = 0
            continue
        if cur is None:
            continue
        if raw.startswith("@@ "):
            m = _HUNK_RE.match(raw)
            if m:
                old_line = int(m.group(1))
                new_line = int(m.group(3))
                hunk = _Hunk(old_start=old_line, new_start=new_line)
                cur.hunks.append(hunk)
            continue
        if hunk is None:
            if raw.startswith("new file mode"):
                cur.added = True
            elif raw.startswith("deleted file mode"):
                cur.deleted = True
            elif raw.startswith("rename from "):
                cur.old_path = raw[len("rename from "):].strip()
                cur.renamed = True
            elif raw.startswith("rename to "):
                cur.new_path = raw[len("rename to "):].strip()
                cur.renamed = True
            elif raw.startswith("--- "):
                p = raw[4:].strip()
                if p == "/dev/null":
                    cur.added = True
                else:
                    cur.old_path = p[2:] if p.startswith("a/") else p
            elif raw.startswith("+++ "):
                p = raw[4:].strip()
                if p == "/dev/null":
                    cur.deleted = True
                else:
                    cur.new_path = p[2:] if p.startswith("b/") else p
            continue
        if raw.startswith("\\"):
            continue
        if raw.startswith("-"):
            hunk.removed.append((old_line, raw[1:]))
            old_line += 1
        elif raw.startswith("+"):
            hunk.added.append((new_line, raw[1:]))
            new_line += 1
        else:
            old_line += 1
            new_line += 1
    if cur is not None:
        diffs.append(cur)
    return diffs


def _merge_base(root: Path, ref: str) -> Optional[str]:
    rc, out = _run_git(root, ["merge-base", ref, "HEAD"])
    if rc == 0 and out.strip():
        return out.strip().splitlines()[0]
    return None


def _collect_diff_texts(
    root: Path, ref: Optional[str], staged: bool, staged_old_ref: Optional[str]
) -> list[str]:
    texts: list[str] = []
    if staged:
        rc, out = _run_git(
            root,
            ["diff", "-M", "--unified=0", "--no-color", "--no-ext-diff", "--cached"],
        )
        if rc == 0:
            texts.append(out)
        return texts
    if ref is None:
        return texts
    rc, out = _run_git(
        root,
        ["diff", "-M", "--unified=0", "--no-color", "--no-ext-diff", f"{ref}...HEAD"],
    )
    if rc == 0:
        texts.append(out)
    rc2, out2 = _run_git(
        root, ["diff", "-M", "--unified=0", "--no-color", "--no-ext-diff", "HEAD"]
    )
    if rc2 == 0:
        texts.append(out2)
    return texts


def _git_show(root: Path, spec: str) -> Optional[str]:
    rc, out = _run_git(root, ["show", spec], timeout=10.0)
    if rc != 0:
        return None
    return out


def _is_doc_path(rel_path: str) -> bool:
    p = rel_path.replace("\\", "/")
    return is_doc_file(p, posixpath.basename(p))


def _is_doc_ext_only(rel_path: str) -> bool:
    return Path(rel_path).suffix.lower() in DOC_EXTS


def _is_test_path(rel_path: str) -> bool:
    p = rel_path.replace("\\", "/")
    low = p.lower()
    parts = low.split("/")
    if any(
        seg in {"test", "tests", "__tests__", "spec", "specs", "fixtures"}
        for seg in parts[:-1]
    ):
        return True
    name = parts[-1]
    if name.startswith("test_") or name.endswith(("_test.py", "_test.go")):
        return True
    return bool(".test." in name or ".spec." in name)


def _is_code_content_file(rel_path: str) -> bool:
    p = rel_path.replace("\\", "/")
    name = posixpath.basename(p)
    if name in _LOCKFILE_NAMES:
        return False
    if _is_doc_path(rel_path) or _is_doc_ext_only(rel_path):
        return False
    if _is_test_path(rel_path):
        return False
    ext = Path(name).suffix.lower()
    return ext in _CODE_EXTS


def _find_line(lines: list[str], needle: str, default: int = 1) -> int:
    for idx, line in enumerate(lines, start=1):
        if needle in line:
            return idx
    return default


def _find_json_key_line(lines: list[str], key: str, after: Optional[str] = None) -> int:
    pat = re.compile(r'^\s*"' + re.escape(key) + r'"\s*:')
    start = 0
    if after is not None:
        for idx, line in enumerate(lines):
            if after in line:
                start = idx + 1
                break
    for idx in range(start, len(lines)):
        if pat.search(lines[idx]):
            return idx + 1
    for idx, line in enumerate(lines):
        if pat.search(line):
            return idx + 1
    return 1


def _find_toml_key_line(lines: list[str], key: str, sections: tuple[str, ...]) -> int:
    in_section = False
    pat = re.compile(r"^\s*" + re.escape(key) + r"\s*=")
    section_re = re.compile(r"^\s*\[([^\]]+)\]\s*$")
    for idx, line in enumerate(lines, start=1):
        sm = section_re.match(line)
        if sm:
            in_section = sm.group(1).strip() in sections
            continue
        if in_section and pat.match(line):
            return idx
    for idx, line in enumerate(lines, start=1):
        if pat.match(line):
            return idx
    return 1


def _load_json_scripts(text: Optional[str]) -> dict[str, str]:
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    scripts = data.get("scripts")
    if not isinstance(scripts, dict):
        return {}
    return {str(k): str(v) for k, v in scripts.items()}


def _load_toml_scripts(text: Optional[str]) -> dict[str, str]:
    if not text:
        return {}
    try:
        data = tomllib.loads(text)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    sections: list[Any] = []
    project = data.get("project")
    if isinstance(project, dict):
        sections.append(project.get("scripts"))
        eps = project.get("entry-points")
        if isinstance(eps, dict):
            sections.append(eps.get("console_scripts"))
    tool = data.get("tool")
    if isinstance(tool, dict):
        for tool_name in ("poetry", "pdm", "hatch"):
            tool_tbl = tool.get(tool_name)
            if isinstance(tool_tbl, dict):
                sections.append(tool_tbl.get("scripts"))
    for section in sections:
        if isinstance(section, dict):
            for k, v in section.items():
                if k not in out:
                    out[str(k)] = str(v)
    return out


def _parse_make_targets(text: Optional[str]) -> dict[str, tuple[int, str]]:
    targets: dict[str, tuple[int, str]] = {}
    if not text:
        return targets
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if line.startswith(("\t", " ", "#")):
            continue
        m = re.match(r"^([A-Za-z0-9_./%-]+)\s*:(?!=)", line)
        if not m:
            continue
        name = m.group(1)
        if "%" in name or name.startswith("."):
            continue
        body: list[str] = []
        j = idx + 1
        while j < len(lines):
            nxt = lines[j]
            if nxt.startswith(("\t", " ")):
                stripped = nxt.strip()
                if stripped and not stripped.startswith("#"):
                    body.append(stripped)
                j += 1
                continue
            break
        targets[name] = (idx + 1, "\n".join(body[:10]))
    return targets


def _parse_just_targets(text: Optional[str]) -> dict[str, tuple[int, str]]:
    targets: dict[str, tuple[int, str]] = {}
    if not text:
        return targets
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if line.startswith((" ", "\t", "#", "@set", "set ", "alias ", "export ")):
            continue
        m = re.match(r"^@?([A-Za-z0-9_-]+)(?:\s+[^:]*)?\s*:", line)
        if not m:
            continue
        name = m.group(1)
        body: list[str] = []
        j = idx + 1
        while j < len(lines) and (lines[j].startswith((" ", "\t")) or not lines[j].strip()):
            stripped = lines[j].strip()
            if stripped and not stripped.startswith("#"):
                body.append(stripped)
            j += 1
        targets[name] = (idx + 1, "\n".join(body[:10]))
    return targets


def _pair_greedy(
    removed: dict[str, str],
    added: dict[str, str],
    score_fn: Any,
    min_score: float = 0.5,
) -> dict[str, str]:
    if not removed or not added:
        return {}
    scored: list[tuple[float, str, str]] = []
    for old in sorted(removed):
        for new in sorted(added):
            scored.append((score_fn(old, new, removed[old], added[new]), old, new))
    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_old: set[str] = set()
    used_new: set[str] = set()
    pairs: dict[str, str] = {}
    for score, old, new in scored:
        if old in used_old or new in used_new:
            continue
        if score < min_score:
            continue
        pairs[old] = new
        used_old.add(old)
        used_new.add(new)
    # A single replacement in a manifest is treated as a rename even if names differ.
    if not pairs and len(removed) == 1 and len(added) == 1:
        only_old = next(iter(removed))
        only_new = next(iter(added))
        pairs[only_old] = only_new
    return pairs


def _script_score(
    old: str, new: str, old_cmd: str, new_cmd: str
) -> float:
    name_ratio = difflib.SequenceMatcher(None, old.lower(), new.lower()).ratio()
    if old_cmd or new_cmd:
        cmd_ratio = difflib.SequenceMatcher(None, old_cmd, new_cmd).ratio()
        return max(name_ratio, cmd_ratio)
    return name_ratio


def _constraint_version(constraint: str) -> Optional[str]:
    m = re.search(r"\d+(?:\.\d+)*", constraint)
    return m.group(0) if m else None


def _extract_runtime_constraints(
    rel_path: str, text: Optional[str]
) -> dict[str, _RuntimeConstraint]:
    if not text:
        return {}
    name = posixpath.basename(rel_path)
    lower = name.lower()
    lines = text.splitlines()
    out: dict[str, _RuntimeConstraint] = {}
    if lower == "pyproject.toml":
        try:
            data = tomllib.loads(text)
        except Exception:
            data = {}
        proj = data.get("project") if isinstance(data, dict) else None
        if isinstance(proj, dict) and isinstance(proj.get("requires-python"), str):
            val = proj["requires-python"].strip()
            line = _find_toml_key_line(lines, "requires-python", ("project",))
            out["python"] = _RuntimeConstraint(val, line)
        else:
            for pat in (
                r"requires-python\s*=\s*['\"]([^'\"]+)['\"]",
                r"(?m)^\s*python\s*=\s*['\"]([^'\"]+)['\"]",
            ):
                m = re.search(pat, text)
                if m:
                    line = _find_line(lines, "requires-python" if "requires" in pat else "python")
                    out["python"] = _RuntimeConstraint(m.group(1).strip(), line)
                    break
    elif lower == "setup.cfg":
        m = re.search(r"(?m)^\s*python_requires\s*=\s*(\S+)", text)
        if m:
            out["python"] = _RuntimeConstraint(
                m.group(1).strip(), _find_line(lines, "python_requires")
            )
    elif lower == "setup.py":
        m = re.search(r"python_requires\s*=\s*['\"]([^'\"]+)['\"]", text)
        if m:
            out["python"] = _RuntimeConstraint(
                m.group(1).strip(), _find_line(lines, "python_requires")
            )
    elif lower == ".python-version":
        val = text.strip().splitlines()[0].strip() if text.strip() else ""
        if val:
            out["python"] = _RuntimeConstraint(val, 1)
    elif lower == "package.json":
        try:
            data_j: Any = json.loads(text)
        except json.JSONDecodeError:
            data_j = {}
        engines = data_j.get("engines") if isinstance(data_j, dict) else None
        if isinstance(engines, dict) and isinstance(engines.get("node"), str):
            val = engines["node"].strip()
            line = _find_json_key_line(lines, "node", after='"engines"')
            out["node"] = _RuntimeConstraint(val, line)
    elif lower in (".nvmrc", ".node-version"):
        val = text.strip().splitlines()[0].strip() if text.strip() else ""
        if val:
            out["node"] = _RuntimeConstraint(val, 1)
    elif lower == "cargo.toml":
        m = re.search(r"rust-version\s*=\s*['\"]([^'\"]+)['\"]", text)
        if m:
            out["rust"] = _RuntimeConstraint(
                m.group(1).strip(), _find_line(lines, "rust-version")
            )
    elif lower == "go.mod":
        m = re.search(r"(?m)^\s*go\s+(\d+(?:\.\d+)*)\s*$", text)
        if m:
            out["go"] = _RuntimeConstraint(m.group(1).strip(), _find_line(lines, "go "))
    return out


def _package_manager_from_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    pm = data.get("packageManager")
    if not isinstance(pm, str):
        return None
    name = pm.split("@", 1)[0].strip().lower()
    return name if name in _SUPPORTED_MANAGERS else None


def _lockfile_manager(path: str) -> Optional[str]:
    info = LOCKFILE_MANAGERS.get(posixpath.basename(path))
    return info[1] if info else None


def _doc_probes_for_path(old_path: str) -> tuple[str, ...]:
    base = posixpath.basename(old_path)
    stem = posixpath.splitext(base)[0]
    probes: list[str] = [old_path, base]
    if stem and len(stem) >= 3 and stem != base:
        probes.append(stem)
    return tuple(dict.fromkeys(p for p in probes if p))


def _collect_hunk_candidates(
    diffs: list[_FileDiff],
) -> dict[str, list[_Removed]]:
    raw_removed: dict[str, list[_Cand]] = {}
    raw_added: dict[str, list[_Cand]] = {}
    for f in diffs:
        if not f.hunks:
            continue
        file_for_removed = f.old_path if f.deleted or f.renamed else f.new_path
        file_for_added = f.new_path if not f.deleted else f.old_path
        if not _is_code_content_file(file_for_removed):
            continue
        for h_idx, hunk in enumerate(f.hunks):
            hunk_key = (f.old_path, f.new_path, str(h_idx))
            for ln, text in hunk.removed:
                for tok in _extract_content_tokens(text, file_for_removed):
                    cat, token = tok
                    raw_removed.setdefault(cat, []).append(
                        _Cand(cat, token, file_for_removed, ln, text, hunk_key)
                    )
            for ln, text in hunk.added:
                for tok in _extract_content_tokens(text, file_for_added):
                    cat, token = tok
                    raw_added.setdefault(cat, []).append(
                        _Cand(cat, token, file_for_added, ln, text, hunk_key)
                    )

    out: dict[str, list[_Removed]] = {}
    for cat, removed_list in raw_removed.items():
        added_list = raw_added.get(cat, [])
        added_tokens = {c.token for c in added_list}
        removed_tokens = {c.token for c in removed_list}
        filtered_removed = [c for c in removed_list if c.token not in added_tokens]
        filtered_added = [c for c in added_list if c.token not in removed_tokens]
        if not filtered_removed:
            continue

        # Pair removed and added identifiers inside the same hunk (rename suggestion).
        pair_map: dict[str, str] = {}
        by_hunk_removed: dict[tuple[str, str, str], list[_Cand]] = {}
        by_hunk_added: dict[tuple[str, str, str], list[_Cand]] = {}
        for c in filtered_removed:
            by_hunk_removed.setdefault(c.hunk_key, []).append(c)
        for c in filtered_added:
            by_hunk_added.setdefault(c.hunk_key, []).append(c)
        for key, rlist in by_hunk_removed.items():
            alist = by_hunk_added.get(key, [])
            if not alist:
                continue
            r_uniq: dict[str, _Cand] = {}
            a_uniq: dict[str, _Cand] = {}
            for c in rlist:
                r_uniq.setdefault(c.token, c)
            for c in alist:
                a_uniq.setdefault(c.token, c)
            if len(r_uniq) == 1 and len(a_uniq) == 1:
                only_r = next(iter(r_uniq))
                only_a = next(iter(a_uniq))
                if only_r != only_a:
                    pair_map.setdefault(only_r, only_a)
                continue
            scored: list[tuple[float, str, str]] = []
            for old_tok, old_c in r_uniq.items():
                for new_tok, new_c in a_uniq.items():
                    tok_sim = difflib.SequenceMatcher(
                        None, old_tok.lstrip("-"), new_tok.lstrip("-")
                    ).ratio()
                    line_sim = difflib.SequenceMatcher(
                        None, old_c.line_text.replace(old_tok, "\x00"),
                        new_c.line_text.replace(new_tok, "\x00")
                    ).ratio()
                    scored.append((max(tok_sim, line_sim * 0.9), old_tok, new_tok))
            scored.sort(key=lambda it: (-it[0], it[1], it[2]))
            used_a: set[str] = set()
            for score, old_tok, new_tok in scored:
                if score < 0.45 or old_tok in pair_map or new_tok in used_a:
                    continue
                pair_map[old_tok] = new_tok
                used_a.add(new_tok)

        dedup: dict[str, _Removed] = {}
        for c in sorted(filtered_removed, key=lambda x: (x.diff_file, x.diff_line, x.token)):
            if c.token in dedup:
                continue
            kind = (
                ClaimKind.CLI_FLAG.value
                if cat == "flag"
                else ClaimKind.ENV_VAR.value
            )
            dedup[c.token] = _Removed(
                category=cat,
                token=c.token,
                kind=kind,
                diff_file=c.diff_file,
                diff_line=c.diff_line,
                new_token=pair_map.get(c.token),
                probes=(c.token,),
            )
        if dedup:
            out.setdefault(cat, []).extend(dedup.values())
    return out


def _extract_content_tokens(line: str, rel_path: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    for fm in _FLAG_RE.finditer(line):
        tokens.append(("flag", fm.group(0)))
    name = posixpath.basename(rel_path)
    if name.startswith(".env"):
        dm = _DOTENV_RE.match(line)
        if dm:
            tokens.append(("env", dm.group(1)))
    for pat in _ENV_PATTERNS:
        for em in pat.finditer(line):
            tokens.append(("env", em.group(1)))
    return list(dict.fromkeys(tokens))


def _collect_manifest_removals(
    root: Path,
    diffs: list[_FileDiff],
    base_commit: Optional[str],
    staged: bool,
) -> list[_Removed]:
    removed: list[_Removed] = []
    seen_pairs: set[tuple[str, str]] = set()
    changed_pairs: list[tuple[str, str]] = []
    for f in diffs:
        if not f.old_path and not f.new_path:
            continue
        key = (f.old_path, f.new_path)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        changed_pairs.append(key)

    for old_path, new_path in changed_pairs:
        if not old_path or not new_path or old_path == "/dev/null" or new_path == "/dev/null":
            continue
        name = posixpath.basename(new_path)
        lower = name.lower()
        if name != "package.json" and name != "pyproject.toml" and (
            lower not in {"makefile", "gnumakefile", "justfile"}
        ):
            continue

        if staged:
            old_text = _git_show(root, f"HEAD:{old_path}")
            new_text = _git_show(root, f":{new_path}")
        else:
            old_text = (
                _git_show(root, f"{base_commit}:{old_path}") if base_commit else None
            )
            abs_new = root / new_path
            new_text = (
                abs_new.read_text(encoding="utf-8", errors="replace")
                if abs_new.is_file()
                else None
            )
        if old_text is None or new_text is None:
            continue
        old_lines = old_text.splitlines()

        if name == "package.json":
            old_scripts = _load_json_scripts(old_text)
            new_scripts = _load_json_scripts(new_text)
            rem_scripts = {k: v for k, v in old_scripts.items() if k not in new_scripts}
            add_scripts = {k: v for k, v in new_scripts.items() if k not in old_scripts}
            pairs = _pair_greedy(rem_scripts, add_scripts, _script_score)
            for sname in rem_scripts:
                if len(sname) < 2:
                    continue
                ln = _find_json_key_line(old_lines, sname, after='"scripts"')
                removed.append(
                    _Removed(
                        category="script",
                        token=sname,
                        kind=ClaimKind.CLI_COMMAND.value,
                        diff_file=new_path,
                        diff_line=ln,
                        new_token=pairs.get(sname),
                        script_type="package_json",
                        probes=(sname,),
                    )
                )
        elif name == "pyproject.toml":
            old_scripts = _load_toml_scripts(old_text)
            new_scripts = _load_toml_scripts(new_text)
            rem_scripts = {k: v for k, v in old_scripts.items() if k not in new_scripts}
            add_scripts = {k: v for k, v in new_scripts.items() if k not in old_scripts}
            pairs = _pair_greedy(rem_scripts, add_scripts, _script_score)
            for sname in sorted(rem_scripts):
                if len(sname) < 2:
                    continue
                ln = _find_toml_key_line(
                    old_lines,
                    sname,
                    ("project.scripts", "tool.poetry.scripts", "tool.pdm.scripts"),
                )
                removed.append(
                    _Removed(
                        category="script",
                        token=sname,
                        kind=ClaimKind.CLI_COMMAND.value,
                        diff_file=new_path,
                        diff_line=ln,
                        new_token=pairs.get(sname),
                        script_type="console",
                        probes=(sname,),
                    )
                )
        elif lower in {"makefile", "gnumakefile", "justfile"}:
            if lower == "justfile":
                old_targets = _parse_just_targets(old_text)
                new_targets = _parse_just_targets(new_text)
                script_type = "just"
            else:
                old_targets = _parse_make_targets(old_text)
                new_targets = _parse_make_targets(new_text)
                script_type = "make"
            rem_cmd = {k: v[1] for k, v in old_targets.items() if k not in new_targets}
            add_cmd = {k: v[1] for k, v in new_targets.items() if k not in old_targets}
            pairs = _pair_greedy(rem_cmd, add_cmd, _script_score)
            for tname in sorted(rem_cmd):
                if len(tname) < 2:
                    continue
                ln = old_targets[tname][0]
                removed.append(
                    _Removed(
                        category="script",
                        token=tname,
                        kind=ClaimKind.CLI_COMMAND.value,
                        diff_file=new_path,
                        diff_line=ln,
                        new_token=pairs.get(tname),
                        script_type=script_type,
                        probes=(tname,),
                    )
                )

        # Runtime version constraint changes.
        old_rt = _extract_runtime_constraints(old_path, old_text)
        new_rt = _extract_runtime_constraints(new_path, new_text)
        for runtime, old_c in old_rt.items():
            new_c = new_rt.get(runtime)
            if new_c is None:
                continue
            if old_c.constraint == new_c.constraint:
                continue
            old_ver = _constraint_version(old_c.constraint)
            new_ver = _constraint_version(new_c.constraint)
            if not old_ver or not new_ver or old_ver == new_ver:
                continue
            old_major = old_ver.split(".", 1)[0]
            new_major = new_ver.split(".", 1)[0]
            probes = [old_ver]
            if old_major != new_major and old_major not in probes:
                probes.append(old_major)
            label = _RUNTIME_LABELS.get(runtime, runtime.title())
            removed.append(
                _Removed(
                    category="version",
                    token=f"{label} {old_c.constraint}",
                    kind=ClaimKind.VERSION.value,
                    diff_file=new_path,
                    diff_line=old_c.line,
                    runtime=runtime,
                    version_old=old_ver,
                    version_new=new_ver,
                    old_constraint=old_c.constraint,
                    new_constraint=new_c.constraint,
                    probes=tuple(probes),
                )
            )

    # Package manager / lockfile transitions.
    old_managers: set[str] = set()
    new_managers: set[str] = set()
    manager_diff_file = ""
    for f in diffs:
        if f.deleted and f.old_path:
            mgr = _lockfile_manager(f.old_path)
            if mgr:
                old_managers.add(mgr)
                manager_diff_file = manager_diff_file or f.old_path
        if f.added and f.new_path:
            mgr = _lockfile_manager(f.new_path)
            if mgr:
                new_managers.add(mgr)
                manager_diff_file = manager_diff_file or f.new_path
        if f.renamed:
            old_mgr = _lockfile_manager(f.old_path)
            new_mgr = _lockfile_manager(f.new_path)
            if old_mgr:
                old_managers.add(old_mgr)
                manager_diff_file = manager_diff_file or f.old_path
            if new_mgr:
                new_managers.add(new_mgr)
    for old_path, new_path in changed_pairs:
        if posixpath.basename(new_path) != "package.json":
            continue
        if staged:
            old_text = _git_show(root, f"HEAD:{old_path}")
            new_text = _git_show(root, f":{new_path}")
        else:
            old_text = (
                _git_show(root, f"{base_commit}:{old_path}") if base_commit else None
            )
            abs_new = root / new_path
            new_text = (
                abs_new.read_text(encoding="utf-8", errors="replace")
                if abs_new.is_file()
                else None
            )
        old_pm = _package_manager_from_text(old_text)
        new_pm = _package_manager_from_text(new_text)
        if old_pm and new_pm and old_pm != new_pm:
            old_managers.add(old_pm)
            new_managers.add(new_pm)
            manager_diff_file = manager_diff_file or new_path
    for old_mgr in sorted(old_managers):
        if old_mgr in new_managers:
            continue
        targets = sorted(new_managers - {old_mgr})
        if not targets:
            continue
        new_mgr = targets[0]
        removed.append(
            _Removed(
                category="manager",
                token=old_mgr,
                kind=ClaimKind.CLI_COMMAND.value,
                diff_file=manager_diff_file or "package.json",
                diff_line=1,
                new_token=new_mgr,
                probes=(old_mgr,),
            )
        )
    return removed


def _collect_path_removals(
    root: Path, diffs: list[_FileDiff]
) -> list[_Removed]:
    out: list[_Removed] = []
    seen: set[str] = set()
    for f in diffs:
        if not f.old_path:
            continue
        old_path = f.old_path
        new_path = f.new_path if f.renamed else None
        if not f.deleted and not f.renamed:
            continue
        if old_path == new_path:
            continue
        if old_path in seen:
            continue
        seen.add(old_path)
        if (root / old_path).exists():
            # The path still exists in the working tree; it was not removed from the repo.
            continue
        kind = (
            ClaimKind.LINK.value
            if _doc_ext_for_path(old_path)
            else ClaimKind.FILE_PATH.value
        )
        out.append(
            _Removed(
                category="path",
                token=old_path,
                kind=kind,
                diff_file=old_path,
                diff_line=1,
                new_token=new_path,
                old_path=old_path,
                new_path=new_path,
                probes=_doc_probes_for_path(old_path),
            )
        )
    return out


def _list_doc_files(
    root: Path,
    cfg: DockDeskConfig,
    no_ignore: bool,
    paths: tuple[str, ...],
) -> list[str]:
    tracked_cmd = ["ls-files", "-z", "--cached"]
    rc, tracked = _run_git(root, tracked_cmd)
    files: list[str] = []
    if rc == 0 and tracked:
        files.extend(p for p in tracked.split("\0") if p)
    untracked_args = ["ls-files", "-z", "--others"]
    if not no_ignore:
        untracked_args.append("--exclude-standard")
    rc2, untracked = _run_git(root, untracked_args)
    if rc2 == 0 and untracked:
        files.extend(p for p in untracked.split("\0") if p)
    selected: list[str] = []
    seen: set[str] = set()
    resolved_targets = [Path(p).resolve() for p in paths] if paths else []
    for rel in files:
        if rel in seen:
            continue
        seen.add(rel)
        name = posixpath.basename(rel)
        if not is_doc_file(rel, name):
            continue
        if any(
            fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat)
            for pat in cfg.exclude
        ):
            continue
        if cfg.include and not any(
            fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat)
            for pat in cfg.include
        ):
            continue
        abs_path = root / rel
        try:
            if abs_path.stat().st_size > 512 * 1024:
                continue
        except OSError:
            continue
        if resolved_targets:
            ok = False
            for target in resolved_targets:
                if abs_path == target or target in abs_path.parents:
                    ok = True
                    break
            if not ok:
                continue
        selected.append(rel)
    return sorted(selected)


def _token_exists_in_worktree(root: Path, token: str) -> bool:
    try:
        proc = subprocess.run(
            [
                "git", "-c", "core.quotepath=false", "-C", str(root),
                "grep", "-F", "-I", "-l", "--untracked", "-e", token, "--",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if proc.returncode != 0:
        return False
    for raw in proc.stdout.splitlines():
        rel = raw.strip().replace("\\", "/")
        if not rel:
            continue
        if _is_doc_path(rel) or _is_doc_ext_only(rel) or _is_test_path(rel):
            continue
        if (root / rel).exists():
            return True
    return False


def _doc_ext_for_path(path: str) -> Optional[str]:
    ext = Path(path).suffix.lower()
    return ext if ext in _DOC_EXTS_FOR_LINKS else None


_DOC_EXTS_FOR_LINKS = frozenset({".md", ".mdx", ".mdoc", ".rst", ".markdown"})


def _strip_doc_ext(path: str) -> str:
    ext = _doc_ext_for_path(path)
    if ext and path.lower().endswith(ext):
        return path[: -len(ext)]
    return path


def _index_parent(path: str) -> Optional[str]:
    if path.endswith("/index"):
        return path[: -len("/index")]
    return None


def _path_variants(
    old_path: str,
    new_path: Optional[str],
    doc_rel: str,
) -> list[tuple[str, str]]:
    doc_dir = posixpath.dirname(doc_rel) or "."
    def rel(p: str) -> str:
        return posixpath.relpath(p, doc_dir)

    raw: list[tuple[str, Optional[str]]] = []
    raw.append((old_path, new_path))
    r_old = rel(old_path)
    r_new = rel(new_path) if new_path else None
    raw.append((r_old, r_new))
    if not r_old.startswith("../") and not r_old.startswith("./"):
        dot_new = (
            "./" + r_new
            if r_new and not r_new.startswith(("./", "../"))
            else r_new
        )
        raw.append(("./" + r_old, dot_new))
    if _doc_ext_for_path(old_path):
        s_old = _strip_doc_ext(r_old)
        s_new = _strip_doc_ext(r_new) if r_new else None
        raw.append((s_old, s_new))
        if not s_old.startswith("../") and not s_old.startswith("./"):
            dot_snew = (
                "./" + s_new
                if s_new and not s_new.startswith(("./", "../"))
                else s_new
            )
            raw.append(("./" + s_old, dot_snew))
        full_noext = _strip_doc_ext(old_path)
        raw.append((full_noext, _strip_doc_ext(new_path) if new_path else None))
    # Extensionless directory index links (e.g. `guide/` for `guide/index.md`).
    base_old = _strip_doc_ext(old_path) if _doc_ext_for_path(old_path) else old_path
    parent_old = _index_parent(base_old)
    if parent_old is not None:
        base_new = (
            _strip_doc_ext(new_path)
            if new_path and _doc_ext_for_path(new_path)
            else new_path
        )
        parent_new = _index_parent(base_new) if base_new else None
        if parent_old.startswith("docs/") and doc_dir:
            prel_old = posixpath.relpath(parent_old, doc_dir)
            prel_new = posixpath.relpath(parent_new, doc_dir) if parent_new else None
            raw.append((prel_old, prel_new))
            raw.append((prel_old + "/", (prel_new + "/") if prel_new else None))
        raw.append((parent_old, parent_new))
        raw.append((parent_old + "/", (parent_new + "/") if parent_new else None))
    seen: set[str] = set()
    variants: list[tuple[str, str]] = []
    for old_ref, new_ref in raw:
        if not old_ref or old_ref in seen:
            continue
        seen.add(old_ref)
        if new_ref is None:
            variants.append((old_ref, ""))
        else:
            # Preserve leading ./ style when the old variant used it.
            if old_ref.startswith("./") and not new_ref.startswith(("./", "../")):
                new_ref = "./" + new_ref
            variants.append((old_ref, new_ref))
    variants.sort(key=lambda pair: (-len(pair[0]), pair[0]))
    return variants


def _version_reference(
    line: str, tok: _Removed
) -> Optional[tuple[str, str]]:
    alias_re = _RUNTIME_ALIASES.get(tok.runtime)
    if alias_re is None or not alias_re.search(line):
        return None
    if not tok.version_old or not tok.version_new:
        return None
    old_ver = tok.version_old
    new_ver = tok.version_new
    old_major = old_ver.split(".", 1)[0]
    new_major = new_ver.split(".", 1)[0]
    patterns: list[re.Pattern[str]] = []
    if old_major != new_major:
        patterns.append(
            re.compile(r"(?<![\d.])" + re.escape(old_major) + r"(?:\.[0-9]+)*(?![\d])")
        )
    patterns.append(
        re.compile(r"(?<![\d.])" + re.escape(old_ver) + r"(?:\.[0-9]+)?(?![\d])")
    )
    for pat in patterns:
        m = pat.search(line)
        if not m:
            continue
        matched = m.group(0)
        matched_count = len(matched.split("."))
        new_parts = new_ver.split(".")
        if len(new_parts) < matched_count:
            new_parts = new_parts + ["0"] * (matched_count - len(new_parts))
        replacement = ".".join(new_parts[:matched_count])
        if replacement != matched:
            return matched, replacement
    return None


def _manager_reference(line: str, tok: _Removed) -> Optional[tuple[str, str]]:
    pat = _MANAGER_COMMAND_RES.get(tok.token)
    if pat is None or not pat.search(line):
        return None
    m = re.search(r"\b" + re.escape(tok.token) + r"\b", line, re.I)
    if not m:
        return None
    if tok.new_token:
        return m.group(0), tok.new_token
    return m.group(0), ""


def _script_reference(line: str, tok: _Removed) -> Optional[tuple[str, str]]:
    name = tok.token
    escaped = re.escape(name)
    new_name = tok.new_token or ""
    if tok.script_type == "package_json":
        if name in _SCRIPT_BUILTINS:
            pat = (
                r"(?P<pre>\b(?:npm|pnpm|yarn|bun)\s+run\s+)"
                r"(?P<script>" + escaped + r")(?![A-Za-z0-9_:-])"
            )
        else:
            pat = (
                r"(?P<pre>\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?)"
                r"(?P<script>" + escaped + r")(?![A-Za-z0-9_:-])"
            )
        m = re.search(pat, line, re.I)
        if not m:
            return None
        return m.group("script"), new_name
    if tok.script_type == "make":
        pat = (
            r"(?P<pre>\bmake(?:\s+-[^\s]+(?:\s+[^\s-]+)?)*\s+)"
            r"(?P<tgt>" + escaped + r")(?![A-Za-z0-9_.-])"
        )
        m = re.search(pat, line)
        if not m:
            return None
        return m.group("tgt"), new_name
    if tok.script_type == "just":
        pat = (
            r"(?P<pre>\bjust(?:\s+-[^\s]+)*\s+)"
            r"(?P<tgt>" + escaped + r")(?![A-Za-z0-9_-])"
        )
        m = re.search(pat, line)
        if not m:
            return None
        return m.group("tgt"), new_name
    pat = r"(?<![A-Za-z0-9_-])(?P<tgt>" + escaped + r")(?![A-Za-z0-9_-])"
    m = re.search(pat, line)
    if not m:
        return None
    return m.group("tgt"), new_name


def _exact_reference(line: str, token: str, kind: str) -> Optional[tuple[str, str]]:
    if kind == ClaimKind.CLI_FLAG.value:
        pat = r"(?<![A-Za-z0-9_-])" + re.escape(token) + r"(?![A-Za-z0-9_-])"
        m = re.search(pat, line)
    else:
        pat = r"(?<![A-Za-z0-9_])" + re.escape(token) + r"(?![A-Za-z0-9_])"
        m = re.search(pat, line)
    if not m:
        return None
    return m.group(0), ""


def _path_reference(
    line: str, tok: _Removed, doc_rel: str
) -> Optional[tuple[str, str]]:
    if not tok.old_path:
        return None
    for old_ref, new_ref in _path_variants(tok.old_path, tok.new_path, doc_rel):
        pat = (
            r"(?<![A-Za-z0-9_-])"
            + re.escape(old_ref)
            + r"(?![A-Za-z0-9_-])"
        )
        m = re.search(pat, line)
        if m:
            return m.group(0), new_ref
    return None


def _reference_for(
    line: str, tok: _Removed, doc_rel: str
) -> Optional[tuple[str, str]]:
    if tok.category == "flag":
        found = _exact_reference(line, tok.token, ClaimKind.CLI_FLAG.value)
        return (found[0], tok.new_token or "") if found else None
    if tok.category == "env":
        found = _exact_reference(line, tok.token, ClaimKind.ENV_VAR.value)
        return (found[0], tok.new_token or "") if found else None
    if tok.category == "script":
        return _script_reference(line, tok)
    if tok.category == "path":
        return _path_reference(line, tok, doc_rel)
    if tok.category == "version":
        return _version_reference(line, tok)
    if tok.category == "manager":
        return _manager_reference(line, tok)
    return None


def _finding_from_match(
    tok: _Removed,
    doc_rel: str,
    line_no: int,
    line: str,
    matched_text: str,
    new_text: str,
) -> Finding:
    raw_line = line.strip()
    claim = Claim.create(
        kind=tok.kind,
        doc_path=doc_rel,
        line_start=line_no,
        line_end=line_no,
        raw_text=raw_line,
        normalized=tok.token,
        confidence=1.0,
        metadata={
            "category": tok.category,
            "diff": f"{tok.diff_file}:{tok.diff_line}",
        },
    )
    suggestion: Optional[EditSuggestion] = None
    if new_text and new_text != matched_text:
        suggestion = EditSuggestion(
            file=doc_rel,
            line_start=line_no,
            line_end=line_no,
            old_text=matched_text,
            new_text=new_text,
            description=(
                f"Replace removed `{matched_text}` with renamed `{new_text}`"
            ),
        )
    message = (
        f"this change removed {tok.token} ({tok.diff_file}:{tok.diff_line}); "
        f"{doc_rel}:{line_no} still references it"
    )
    return Finding(
        claim=claim,
        status="BROKEN",
        severity="warning",
        message=message,
        evidence=[(tok.diff_file, tok.diff_line)],
        suggestion=suggestion,
        condition=f"diff_removed_{tok.category}",
    )


def run_diff_check(
    root: Path,
    cfg: DockDeskConfig,
    *,
    ref: Optional[str] = None,
    staged: bool = False,
    paths: tuple[str, ...] = (),
    no_ignore: bool = False,
) -> tuple[list[Path], VerifyResult, float]:
    """Run change-scoped verification from git diff without building a FactIndex."""
    import time

    t0 = time.perf_counter()
    staged_old_ref = None
    if staged:
        rc, out = _run_git(root, ["rev-parse", "--verify", "HEAD"])
        staged_old_ref = "HEAD" if rc == 0 and out.strip() else None
    base_commit: Optional[str] = None
    if staged:
        base_commit = staged_old_ref
    elif ref is not None:
        base_commit = _merge_base(root, ref)

    diff_texts = _collect_diff_texts(root, ref, staged, staged_old_ref)
    if staged and staged_old_ref is None:
        # No HEAD yet: index is entirely new files, so there are no removals.
        diff_texts = []
    diffs: list[_FileDiff] = []
    for text in diff_texts:
        diffs.extend(_parse_unified_diff(text))

    doc_rels = _list_doc_files(root, cfg, no_ignore, paths)

    hunk_tokens = _collect_hunk_candidates(diffs)
    inputs = [tok for toks in hunk_tokens.values() for tok in toks]
    inputs.extend(_collect_manifest_removals(root, diffs, base_commit, staged))
    inputs.extend(_collect_path_removals(root, diffs))

    # Deduplicate by category+token deterministically.
    dedup_tokens: dict[tuple[str, str], _Removed] = {}
    for tok in sorted(inputs, key=lambda t: (t.category, t.token, t.diff_file, t.diff_line)):
        dedup_tokens.setdefault((tok.category, tok.token), tok)
    tokens = list(dedup_tokens.values())
    if not tokens:
        empty = VerifyResult(
            findings=[],
            all_outcomes=[],
            total_claims=0,
            verified_count=0,
            broken_count=0,
            unverifiable_count=0,
        )
        return [root / rel for rel in doc_rels], empty, time.perf_counter() - t0

    probes = sorted({p for tok in tokens for p in tok.probes if p})
    candidate_docs: list[tuple[str, str]] = []
    for rel in doc_rels:
        abs_path = root / rel
        try:
            content = abs_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if any(probe in content for probe in probes):
            candidate_docs.append((rel, content))

    if not candidate_docs:
        empty = VerifyResult(
            findings=[],
            all_outcomes=[],
            total_claims=0,
            verified_count=0,
            broken_count=0,
            unverifiable_count=0,
        )
        return [root / rel for rel in doc_rels], empty, time.perf_counter() - t0

    # Existence check only for flag/env tokens that actually appear in a candidate doc.
    candidate_text = "\n".join(content for _, content in candidate_docs)
    active_tokens: list[_Removed] = []
    for tok in tokens:
        if not any(probe in candidate_text for probe in tok.probes):
            continue
        if tok.category in ("flag", "env") and _token_exists_in_worktree(root, tok.token):
            continue
        active_tokens.append(tok)

    findings: list[Finding] = []
    seen_findings: set[tuple[str, int, str, str]] = set()
    for rel, content in candidate_docs:
        doc_tokens = [
            tok
            for tok in active_tokens
            if any(probe in content for probe in tok.probes)
        ]
        if not doc_tokens:
            continue
        for line_no, line in enumerate(content.splitlines(), start=1):
            for tok in doc_tokens:
                if not any(probe in line for probe in tok.probes):
                    continue
                match = _reference_for(line, tok, rel)
                if match is None:
                    continue
                matched_text, new_text = match
                key = (rel, line_no, tok.kind, tok.token)
                if key in seen_findings:
                    continue
                seen_findings.add(key)
                findings.append(
                    _finding_from_match(
                        tok, rel, line_no, line, matched_text, new_text
                    )
                )
    findings.sort(key=lambda f: (f.claim.doc_path, f.claim.line_start, f.claim.normalized))
    result = VerifyResult(
        findings=findings,
        all_outcomes=findings,
        total_claims=len(findings),
        verified_count=0,
        broken_count=len(findings),
        unverifiable_count=0,
    )
    return [root / rel for rel in doc_rels], result, time.perf_counter() - t0

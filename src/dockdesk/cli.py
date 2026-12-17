"""Thin CLI entry point for DockDesk."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import click

from dockdesk import __version__
from dockdesk.baseline import filter_baselined, load_baseline, save_baseline
from dockdesk.config import DockDeskConfig, load_config
from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.impact import (
    changed_files_since,
    compute_impact,
    format_impact_json,
    format_impact_terminal,
    staged_files,
)
from dockdesk.models import FailOn, Finding
from dockdesk.report.github import format_github_annotations, format_github_pr_comment
from dockdesk.report.json_report import format_json
from dockdesk.report.sarif import format_sarif
from dockdesk.report.terminal import print_terminal
from dockdesk.store import LinkStore
from dockdesk.verify.engine import VerifyResult, verify_claims


class DefaultCheckGroup(click.Group):
    """Click group that defaults to `check` when no subcommand is given."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        if not args:
            args = ["check"]
        elif args[0] not in self.commands and args[0] not in ("-h", "--help", "--version"):
            args = ["check", *args]
        return super().parse_args(ctx, args)


def _find_repo_root(start: Path) -> Path:
    cur = start.resolve()
    if cur.is_file():
        cur = cur.parent
    for cand in (cur, *cur.parents):
        if (
            (cand / ".git").exists()
            or (cand / "pyproject.toml").is_file()
            or (cand / "package.json").is_file()
        ):
            return cand
    return cur


def _resolve_root(paths: tuple[str, ...], workspace: Optional[str]) -> Path:
    if workspace:
        root = Path(workspace).resolve()
    elif paths:
        root = _find_repo_root(Path(paths[0]))
    else:
        root = Path(".").resolve()
    if not root.is_dir():
        raise click.ClickException(f"Workspace does not exist: {root}")
    return root


def _run_check_pipeline(
    paths: tuple[str, ...],
    workspace: Optional[str],
    config_path: Optional[str],
    strict: Optional[bool],
    no_ignore: bool,
    since: Optional[str] = None,
    staged: bool = False,
) -> tuple[Path, DockDeskConfig, list[Path], VerifyResult, float]:
    t0 = time.perf_counter()
    root = _resolve_root(paths, workspace)

    cfg_file = Path(config_path).resolve() if config_path else None
    if cfg_file is not None and not cfg_file.is_file():
        raise click.ClickException(f"Config file not found: {cfg_file}")

    cfg = load_config(root, cfg_file)
    respect_gitignore = False if no_ignore else cfg.respect_gitignore

    changed: Optional[list[str]] = None
    if staged:
        changed = staged_files(root)
    elif since:
        changed = changed_files_since(root, since)

    if changed is not None and not changed and not paths:
        empty_res = VerifyResult(
            findings=[],
            all_outcomes=[],
            total_claims=0,
            verified_count=0,
            broken_count=0,
            unverifiable_count=0,
        )
        return root, cfg, [], empty_res, time.perf_counter() - t0

    discovered = Discovery(
        root_dir=root,
        include_patterns=cfg.include or None,
        exclude_patterns=cfg.exclude or None,
        respect_gitignore=respect_gitignore,
    ).discover()

    doc_files = discovered.doc_files
    if paths:
        selected: list[Path] = []
        resolved_targets = [Path(p).resolve() for p in paths]
        for target in resolved_targets:
            if not target.exists():
                raise click.ClickException(f"Path not found: {target}")
            if target.is_file():
                if target not in selected:
                    selected.append(target)
            elif target.is_dir():
                for df in doc_files:
                    if (df == target or target in df.parents) and df not in selected:
                        selected.append(df)
        doc_files = sorted(selected)

    if changed is not None and not changed:
        empty_res = VerifyResult(
            findings=[],
            all_outcomes=[],
            total_claims=0,
            verified_count=0,
            broken_count=0,
            unverifiable_count=0,
        )
        return root, cfg, doc_files, empty_res, time.perf_counter() - t0

    def _git_head_token(repo_root: Path) -> str:
        head_file = repo_root / ".git" / "HEAD"
        try:
            head_txt = head_file.read_text(encoding="utf-8", errors="ignore").strip()
            if head_txt.startswith("ref: "):
                ref_path = repo_root / ".git" / head_txt[5:].strip()
                if ref_path.is_file():
                    return ref_path.read_text(encoding="utf-8", errors="ignore").strip()
            return head_txt
        except OSError:
            return ""

    def _rel_doc_posix(doc: Path) -> str:
        try:
            return doc.relative_to(root).as_posix()
        except ValueError:
            try:
                return doc.resolve().relative_to(root).as_posix()
            except ValueError:
                return doc.as_posix()

    use_strict = cfg.strict if strict is None else strict
    manifest_idx = FactIndex.build_manifests(
        root, discovered.code_files, extra_cli_names=cfg.cli_names
    )
    cli_sig = hashlib.sha256(
        "|".join(sorted(manifest_idx.cli_names)).encode("utf-8")
    ).hexdigest()[:12]

    store: Optional[LinkStore] = None
    cached_facts = None
    cached_doc_claims: dict[str, tuple[int, int, str, list[Claim]]] = {}
    cached_renames: Optional[dict[str, str]] = None
    head_tok = _git_head_token(root)
    try:
        store = LinkStore(root)
        cached_facts = store.load_file_facts()
        cached_doc_claims = store.load_doc_claims()
        if head_tok:
            raw_renames = store.load_meta(f"git_renames:{head_tok}")
            if raw_renames is not None:
                cached_renames = json.loads(raw_renames)
    except (OSError, json.JSONDecodeError):
        store = None

    claims: list[Claim] = []
    uncached_docs: list[tuple[Path, str, int, int]] = []
    for doc in doc_files:
        rel_doc = _rel_doc_posix(doc)
        try:
            st = doc.stat()
            mt, sz = st.st_mtime_ns, st.st_size
        except OSError:
            uncached_docs.append((doc, rel_doc, 0, 0))
            continue
        hit = cached_doc_claims.get(rel_doc)
        if hit is not None and hit[0] == mt and hit[1] == sz and hit[2] == cli_sig:
            claims.extend(hit[3])
        else:
            uncached_docs.append((doc, rel_doc, mt, sz))

    new_doc_entries: list[tuple[str, int, int, str, list[Claim]]] = []
    if len(uncached_docs) > 8:
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
            doc_claim_lists = list(
                pool.map(
                    lambda item: extract_claims_from_file(
                        item[0], root, cli_names=manifest_idx.cli_names
                    ),
                    uncached_docs,
                )
            )
        for (_, rel_doc, mt, sz), dc in zip(uncached_docs, doc_claim_lists):
            claims.extend(dc)
            if mt:
                new_doc_entries.append((rel_doc, mt, sz, cli_sig, dc))
    else:
        for doc, rel_doc, mt, sz in uncached_docs:
            dc = extract_claims_from_file(doc, root, cli_names=manifest_idx.cli_names)
            claims.extend(dc)
            if mt:
                new_doc_entries.append((rel_doc, mt, sz, cli_sig, dc))

    if use_strict:
        active_kinds: Optional[frozenset[str]] = None
        env_tokens: Optional[tuple[bytes, ...]] = None
        skip_git_renames = False
    else:
        kinds_set: set[str] = set()
        env_tok_set: set[bytes] = set()
        has_file_path = False
        for c in claims:
            if c.kind == "env_var":
                kinds_set.add("env")
                norm_u = c.normalized.strip()
                if norm_u:
                    env_tok_set.add(norm_u.encode("utf-8", errors="ignore"))
                    for seg in norm_u.split("_"):
                        if len(seg) >= 4:
                            env_tok_set.add(seg.encode("utf-8", errors="ignore"))
            elif c.kind in ("cli_flag", "cli_command"):
                kinds_set.add("cli")
            elif c.kind == "config_key":
                kinds_set.add("cfg")
            elif c.kind == "file_path":
                has_file_path = True
        active_kinds = frozenset(kinds_set)
        env_tokens = tuple(sorted(env_tok_set)) if "env" in kinds_set else ()
        skip_git_renames = not has_file_path

    index = FactIndex.build(
        root,
        discovered.code_files,
        extra_cli_names=cfg.cli_names,
        active_kinds=active_kinds,
        env_tokens=env_tokens,
        skip_git_renames=skip_git_renames,
        cached_facts=cached_facts,
        manifest_index=manifest_idx,
        cached_renames=cached_renames,
    )

    result = verify_claims(
        claims,
        index,
        config=cfg,
        strict=use_strict,
        precomputed_paths=discovered.all_rel_paths,
    )

    # Persist claim <-> evidence links and caches for warm runs and impact queries
    if store is not None:
        try:
            scanned_rels = {_rel_doc_posix(doc) for doc in doc_files}
            if index._new_cache_entries:
                store.save_file_facts(index._new_cache_entries)
            if new_doc_entries:
                store.save_doc_claims(new_doc_entries)
            if not skip_git_renames and cached_renames is None and head_tok:
                store.save_meta(f"git_renames:{head_tok}", json.dumps(index.git_renames))
            if new_doc_entries or index._new_cache_entries:
                store.save_run(claims, result.all_outcomes, index, scanned_rels)
        except OSError:
            pass
        finally:
            store.close()

    if changed is not None:
        impacted = compute_impact(claims, result.all_outcomes, index, changed)
        impacted_ids = {item.claim.id for item in impacted}
        changed_set = {p.lstrip("./") for p in changed}
        scoped_findings = [
            f
            for f in result.findings
            if f.claim.id in impacted_ids
            or f.claim.doc_path in changed_set
            or any(ef in changed_set for ef, _ in f.evidence)
        ]
        result = VerifyResult(
            findings=scoped_findings,
            all_outcomes=result.all_outcomes,
            total_claims=len(impacted),
            verified_count=result.verified_count,
            broken_count=len(scoped_findings),
            unverifiable_count=result.unverifiable_count,
        )

    elapsed = time.perf_counter() - t0
    return root, cfg, doc_files, result, elapsed


def _should_fail(findings: list[Finding], fail_on: FailOn) -> bool:
    if fail_on == "never":
        return False
    if fail_on == "warning":
        return any(f.severity in ("error", "warning") for f in findings)
    return any(f.severity == "error" for f in findings)


@click.group(cls=DefaultCheckGroup, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(version=__version__, prog_name="dockdesk")
def main() -> None:
    """DockDesk: a deterministic linter for claims in docs and agent files."""


@main.command()
@click.argument("paths", nargs=-1, type=click.Path())
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["terminal", "json", "sarif", "github"], case_sensitive=False),
    default="terminal",
    show_default=True,
    help="Output format.",
)
@click.option(
    "--strict",
    is_flag=True,
    default=False,
    help="Warn on undocumented flags and env vars.",
)
@click.option(
    "--fail-on",
    type=click.Choice(["error", "warning", "never"], case_sensitive=False),
    default=None,
    help="Severity threshold that triggers exit code 1 (default: error).",
)
@click.option("--since", default=None, help="Only check claims impacted since git REF.")
@click.option(
    "--staged",
    is_flag=True,
    default=False,
    help="Only check claims impacted by staged files.",
)
@click.option(
    "--github-comment-out",
    type=click.Path(),
    default=None,
    help="Write PR comment markdown (with suggestion blocks) to PATH.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(),
    default=None,
    help="Path to dockdesk.toml.",
)
@click.option(
    "--workspace",
    "-C",
    type=click.Path(),
    default=None,
    help="Repository root directory.",
)
@click.option("--no-ignore", is_flag=True, default=False, help="Do not apply .gitignore rules.")
@click.option(
    "--no-baseline",
    is_flag=True,
    default=False,
    help="Ignore .dockdesk-baseline.json.",
)
def check(
    paths: tuple[str, ...],
    output_format: str,
    strict: bool,
    fail_on: Optional[str],
    since: Optional[str],
    staged: bool,
    github_comment_out: Optional[str],
    config_path: Optional[str],
    workspace: Optional[str],
    no_ignore: bool,
    no_baseline: bool,
) -> None:
    """Check documentation and agent instruction claims against code."""
    try:
        root, cfg, doc_files, result, elapsed = _run_check_pipeline(
            paths=paths,
            workspace=workspace,
            config_path=config_path,
            strict=True if strict else None,
            no_ignore=no_ignore,
            since=since,
            staged=staged,
        )
    except click.ClickException as exc:
        click.echo(f"error: {exc.message}", err=True)
        sys.exit(2)
    except Exception as exc:  # pragma: no cover - defensive tool error exit
        click.echo(f"tool error: {exc}", err=True)
        sys.exit(2)

    findings = result.findings
    suppressed = 0
    if not no_baseline:
        baseline_ids = load_baseline(root / cfg.baseline_file)
        if baseline_ids:
            filtered = filter_baselined(findings, baseline_ids)
            suppressed = len(findings) - len(filtered)
            findings = filtered

    fmt = output_format.lower()
    if fmt == "json":
        click.echo(
            format_json(
                findings,
                doc_count=len(doc_files),
                total_claims=result.total_claims,
                elapsed_seconds=elapsed,
                suppressed_baseline=suppressed,
            )
        )
    elif fmt == "sarif":
        click.echo(format_sarif(findings))
    elif fmt == "github":
        annotations = format_github_annotations(findings)
        if annotations:
            click.echo(annotations)
        comment_md = format_github_pr_comment(
            findings,
            doc_count=len(doc_files),
            elapsed_seconds=elapsed,
            root=root,
        )
        if github_comment_out:
            Path(github_comment_out).write_text(comment_md + "\n", encoding="utf-8")
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            try:
                with open(summary_path, "a", encoding="utf-8") as fh:
                    fh.write(comment_md + "\n")
            except OSError:
                pass
        if not annotations:
            print_terminal(
                findings,
                doc_count=len(doc_files),
                elapsed_seconds=elapsed,
                suppressed_baseline=suppressed,
            )
    else:
        print_terminal(
            findings,
            doc_count=len(doc_files),
            elapsed_seconds=elapsed,
            suppressed_baseline=suppressed,
        )

    effective_fail_on: Any = fail_on.lower() if fail_on else cfg.fail_on
    sys.exit(1 if _should_fail(findings, effective_fail_on) else 0)


@main.command()
@click.option("--since", required=True, help="Git ref to diff against (e.g. origin/main or HEAD).")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["terminal", "json"], case_sensitive=False),
    default="terminal",
    show_default=True,
    help="Output format.",
)
@click.option(
    "--workspace",
    "-C",
    type=click.Path(),
    default=None,
    help="Repository root directory.",
)
def impact(since: str, output_format: str, workspace: Optional[str]) -> None:
    """List documentation claims impacted by changes since git REF."""
    try:
        root = _resolve_root((), workspace)
        cfg = load_config(root)
        changed = changed_files_since(root, since)
        discovered = Discovery(
            root_dir=root,
            include_patterns=cfg.include or None,
            exclude_patterns=cfg.exclude or None,
            respect_gitignore=cfg.respect_gitignore,
        ).discover()
        index = FactIndex.build(root, discovered.code_files, extra_cli_names=cfg.cli_names)
        claims: list[Claim] = []
        for doc in discovered.doc_files:
            claims.extend(extract_claims_from_file(doc, root, cli_names=index.cli_names))
        result = verify_claims(claims, index, config=cfg)
        items = compute_impact(claims, result.all_outcomes, index, changed)
        if output_format.lower() == "json":
            click.echo(format_impact_json(items, changed))
        else:
            click.echo(format_impact_terminal(items, changed))
    except click.ClickException as exc:
        click.echo(f"error: {exc.message}", err=True)
        sys.exit(2)
    except Exception as exc:  # pragma: no cover
        click.echo(f"tool error: {exc}", err=True)
        sys.exit(2)


@main.command()
@click.argument("paths", nargs=-1, type=click.Path())
@click.option(
    "--workspace",
    "-C",
    type=click.Path(),
    default=None,
    help="Repository root directory.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(),
    default=None,
    help="Path to dockdesk.toml.",
)
@click.option(
    "--strict",
    is_flag=True,
    default=False,
    help="Include strict warnings in baseline.",
)
def baseline(
    paths: tuple[str, ...],
    workspace: Optional[str],
    config_path: Optional[str],
    strict: bool,
) -> None:
    """Snapshot current findings into `.dockdesk-baseline.json`."""
    try:
        root, cfg, _, result, _ = _run_check_pipeline(
            paths=paths,
            workspace=workspace,
            config_path=config_path,
            strict=True if strict else None,
            no_ignore=False,
        )
        bpath = root / cfg.baseline_file
        count = save_baseline(bpath, result.findings)
        click.echo(f"Wrote {count} finding(s) to {bpath.relative_to(root).as_posix()}")
    except click.ClickException as exc:
        click.echo(f"error: {exc.message}", err=True)
        sys.exit(2)
    except Exception as exc:  # pragma: no cover
        click.echo(f"tool error: {exc}", err=True)
        sys.exit(2)


@main.command()
@click.option(
    "--workspace",
    "-C",
    type=click.Path(),
    default=".",
    show_default=True,
    help="Default workspace directory for MCP tool calls.",
)
def mcp(workspace: str) -> None:
    """Start the DockDesk MCP server over stdio."""
    try:
        from dockdesk.mcp_server import serve_stdio

        serve_stdio(workspace=workspace)
    except RuntimeError as exc:
        click.echo(f"error: {exc}", err=True)
        sys.exit(2)

"""Tree-sitter based fact extractor for Python source files."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from tree_sitter import Node

from dockdesk.facts.treesitter import (
    iter_nodes,
    node_text,
    parse_source,
    sha256_bytes,
    strip_quotes,
)
from dockdesk.models import Fact

CONFIG_CLASS_RE = re.compile(r"(Config|Settings|Options|Schema)$")


def extract_python_facts(path: Path, rel_path: str) -> list[Fact]:
    """Extract env var reads, CLI flags/subcommands, and config keys from a Python file."""
    parsed = parse_source(path)
    if parsed is None:
        return []
    tree, data, _ = parsed
    chash = sha256_bytes(data)
    root = tree.root_node
    facts: list[Fact] = []

    _extract_env_reads(root, data, rel_path, chash, facts)
    _extract_cli_definitions(root, data, rel_path, chash, facts)
    _extract_config_classes(root, data, rel_path, chash, facts)
    return facts


def _first_string_arg(call_node: Node, data: bytes) -> Optional[str]:
    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return None
    for child in args_node.named_children:
        if child.type == "string":
            val = strip_quotes(node_text(child, data))
            if val:
                return val
        elif child.type != "comment":
            return None
    return None


def _all_string_args(call_node: Node, data: bytes) -> list[str]:
    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return []
    out: list[str] = []
    for child in args_node.named_children:
        if child.type == "string":
            val = strip_quotes(node_text(child, data))
            if val:
                out.append(val)
    return out


def _kwarg_value(call_node: Node, kw_name: str, data: bytes) -> Optional[str]:
    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return None
    for child in args_node.named_children:
        if child.type == "keyword_argument":
            name_node = child.child_by_field_name("name")
            val_node = child.child_by_field_name("value")
            if node_text(name_node, data) == kw_name and val_node is not None:
                return node_text(val_node, data)
    return None


def _extract_env_reads(
    root: Node, data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    seen: set[tuple[str, int]] = set()

    for call in iter_nodes(root, {"call"}):
        func_node = call.child_by_field_name("function")
        func_txt = node_text(func_node, data)
        if func_txt in {
            "os.getenv",
            "getenv",
            "os.environ.get",
            "os.environ.pop",
            "environ.get",
            "environ.pop",
        }:
            key = _first_string_arg(call, data)
            ln = call.start_point[0] + 1
            if key and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, func_txt, rel_path, ln, chash))

    for sub in iter_nodes(root, {"subscript"}):
        val_txt = node_text(sub.child_by_field_name("value"), data)
        if val_txt in {"os.environ", "environ"}:
            idx_node = sub.child_by_field_name("subscript")
            if idx_node is not None and idx_node.type == "string":
                key = strip_quotes(node_text(idx_node, data))
                ln = sub.start_point[0] + 1
                if key and (key, ln) not in seen:
                    seen.add((key, ln))
                    facts.append(Fact("env_var", key, f"{val_txt}[]", rel_path, ln, chash))

    for comp in iter_nodes(root, {"comparison_operator"}):
        named = comp.named_children
        if len(named) >= 2 and named[0].type == "string":
            rhs_txt = node_text(named[-1], data)
            if rhs_txt in {"os.environ", "environ"}:
                key = strip_quotes(node_text(named[0], data))
                ln = comp.start_point[0] + 1
                if key and (key, ln) not in seen:
                    seen.add((key, ln))
                    facts.append(Fact("env_var", key, "in os.environ", rel_path, ln, chash))


def _record_flag_tokens(
    raw_flag_spec: str, source_framework: str, rel_path: str, ln: int, chash: str, facts: list[Fact]
) -> None:
    """Handle `--flag`, `--foo/--no-foo`, and BooleanOptionalAction specs."""
    for part in raw_flag_spec.split("/"):
        part = part.strip()
        if part.startswith("--") and len(part) > 2:
            facts.append(Fact("cli_flag", part, source_framework, rel_path, ln, chash))


def _extract_cli_definitions(
    root: Node, data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    # Detect click / argparse / typer usage
    for dec in iter_nodes(root, {"decorated_definition"}):
        defn = dec.child_by_field_name("definition")
        func_name = ""
        if defn is not None and defn.type == "function_definition":
            func_name = node_text(defn.child_by_field_name("name"), data)

        has_command_dec = False
        for child in dec.children:
            if child.type != "decorator":
                continue
            call = next((c for c in child.named_children if c.type == "call"), None)
            if call is None:
                continue
            fn = node_text(call.child_by_field_name("function"), data)
            ln = call.start_point[0] + 1

            if fn.endswith(".option") or fn == "option":
                for arg in _all_string_args(call, data):
                    _record_flag_tokens(arg, "click", rel_path, ln, chash, facts)
            elif fn.endswith("version_option") or fn == "version_option":
                facts.append(Fact("cli_flag", "--version", "click", rel_path, ln, chash))
            elif fn.endswith(".command") or fn == "command":
                has_command_dec = True
                explicit_name = _kwarg_value(call, "name", data)
                cmd_name = (
                    strip_quotes(explicit_name)
                    if explicit_name and explicit_name[0] in ("'", '"')
                    else (_first_string_arg(call, data) or func_name)
                )
                if cmd_name:
                    facts.append(
                        Fact(
                            "cli_subcommand",
                            cmd_name.replace("_", "-"),
                            fn,
                            rel_path,
                            ln,
                            chash,
                        )
                    )
                # Check context_settings={"ignore_unknown_options": True, ...}
                ctx = _kwarg_value(call, "context_settings", data)
                if ctx and ("ignore_unknown_options" in ctx or "allow_extra_args" in ctx):
                    facts.append(Fact("cli_allow_unknown", "*", fn, rel_path, ln, chash))

        # Typer function parameter defaults: `foo: bool = typer.Option(..., "--flag")`
        if has_command_dec and defn is not None:
            params = defn.child_by_field_name("parameters")
            if params is not None:
                for pnode in iter_nodes(params, {"typed_default_parameter", "default_parameter"}):
                    pval = pnode.child_by_field_name("value")
                    pname = node_text(pnode.child_by_field_name("name"), data)
                    if pval is not None and "typer.Option" in node_text(pval, data):
                        ln = pnode.start_point[0] + 1
                        explicit_flags = [
                            a for a in _all_string_args(pval, data) if a.startswith("--")
                        ]
                        if explicit_flags:
                            for fl in explicit_flags:
                                _record_flag_tokens(fl, "typer", rel_path, ln, chash, facts)
                        elif pname:
                            facts.append(
                                Fact(
                                    "cli_flag",
                                    f"--{pname.replace('_', '-')}",
                                    "typer",
                                    rel_path,
                                    ln,
                                    chash,
                                )
                            )

    for call in iter_nodes(root, {"call"}):
        fn = node_text(call.child_by_field_name("function"), data)
        ln = call.start_point[0] + 1

        if fn.endswith(".add_argument") or fn == "add_argument":
            action = _kwarg_value(call, "action", data) or ""
            for arg in _all_string_args(call, data):
                if arg.startswith("--"):
                    facts.append(Fact("cli_flag", arg, "argparse", rel_path, ln, chash))
                    if "BooleanOptionalAction" in action:
                        facts.append(
                            Fact("cli_flag", f"--no-{arg[2:]}", "argparse", rel_path, ln, chash)
                        )
        elif fn.endswith(".add_parser") or fn == "add_parser":
            subcmd = _first_string_arg(call, data)
            if subcmd:
                facts.append(Fact("cli_subcommand", subcmd, "argparse", rel_path, ln, chash))
        elif fn.endswith("ArgumentParser") or fn == "ArgumentParser":
            prog = _kwarg_value(call, "prog", data)
            if prog and prog[0] in ("'", '"'):
                facts.append(Fact("cli_name", strip_quotes(prog), "argparse", rel_path, ln, chash))
        elif fn.endswith("parse_known_args"):
            facts.append(Fact("cli_allow_unknown", "*", "argparse", rel_path, ln, chash))
        elif fn == "typer.Typer" or fn.endswith(".Typer"):
            name_val = _kwarg_value(call, "name", data)
            if name_val and name_val[0] in ("'", '"'):
                facts.append(Fact("cli_name", strip_quotes(name_val), "typer", rel_path, ln, chash))


def _extract_config_classes(
    root: Node, data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    """Extract config keys from Config/Settings/Options dataclasses, TypedDicts, and BaseModels."""
    for cls in iter_nodes(root, {"class_definition"}):
        cls_name = node_text(cls.child_by_field_name("name"), data)
        if not CONFIG_CLASS_RE.search(cls_name):
            continue
        body = cls.child_by_field_name("body")
        if body is None:
            continue
        for stmt in body.named_children:
            target_node: Optional[Node] = None
            if stmt.type == "expression_statement" and stmt.named_children:
                inner = stmt.named_children[0]
                if inner.type == "assignment":
                    target_node = inner.child_by_field_name("left")
            elif stmt.type == "assignment":
                target_node = stmt.child_by_field_name("left")

            if target_node is not None and target_node.type == "identifier":
                field_name = node_text(target_node, data)
                if field_name and not field_name.startswith("_"):
                    ln = stmt.start_point[0] + 1
                    facts.append(Fact("config_key", field_name, cls_name, rel_path, ln, chash))

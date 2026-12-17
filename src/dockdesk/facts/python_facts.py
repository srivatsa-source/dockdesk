"""Tree-sitter based fact extractor for Python source files."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from tree_sitter import Node

from dockdesk.facts.treesitter import (
    collect_nodes,
    is_non_product_path,
    language_for_path,
    node_text,
    parse_bytes,
    sha256_bytes,
    strip_quotes,
)
from dockdesk.models import Fact

CONFIG_CLASS_RE = re.compile(r"(Config|Settings)$")

_PY_ENV_TRIGGERS = (b"environ", b"getenv", b"BaseSettings")
_PY_CLI_TRIGGERS = (
    b"add_argument",
    b"add_parser",
    b"ArgumentParser",
    b"parse_known_args",
    b".option",
    b"Option",
    b"version_option",
    b".command",
    b".group",
    b"typer",
)
_PY_CFG_TRIGGERS = (b"Config", b"Settings")
_PY_TRIGGERS = _PY_ENV_TRIGGERS + _PY_CLI_TRIGGERS + _PY_CFG_TRIGGERS
_PY_NON_PRODUCT_ENV_RE = re.compile(b"environ|getenv")


@lru_cache(maxsize=16)
def _py_trigger_re(kinds: frozenset[str]) -> Optional[re.Pattern[bytes]]:
    triggers: list[bytes] = []
    if "env" in kinds:
        triggers.extend(_PY_ENV_TRIGGERS)
    if "cli" in kinds:
        triggers.extend(_PY_CLI_TRIGGERS)
    if "cfg" in kinds:
        triggers.extend(_PY_CFG_TRIGGERS)
    if not triggers:
        return None
    return re.compile(b"|".join(re.escape(t) for t in triggers))


def extract_python_facts(
    path: Path,
    rel_path: str,
    active_kinds: Optional[frozenset[str]] = None,
    env_tokens: Optional[tuple[bytes, ...]] = None,
) -> list[Fact]:
    """Extract env var reads, CLI flags/subcommands, and config keys from a Python file."""
    lang = language_for_path(path)
    if lang is None:
        return []
    kinds = active_kinds if active_kinds is not None else frozenset({"env", "cli", "cfg"})
    if not kinds:
        return []
    non_product = is_non_product_path(rel_path)
    if non_product and ("env" not in kinds or env_tokens == ()):
        return []
    try:
        data = path.read_bytes()
    except OSError:
        return []

    if non_product:
        if _PY_NON_PRODUCT_ENV_RE.search(data) is None:
            return []
        if env_tokens is not None and not any(tok in data for tok in env_tokens):
            return []
    else:
        trig_re = _py_trigger_re(kinds)
        if trig_re is None or trig_re.search(data) is None:
            return []

    tree = parse_bytes(data, lang)
    if tree is None:
        return []
    chash = sha256_bytes(data)
    target_types: set[str] = set()
    if "env" in kinds:
        target_types.update(
            {"assignment", "call", "subscript", "comparison_operator", "class_definition"}
        )
    if "cli" in kinds and not non_product:
        target_types.update({"decorated_definition", "call"})
    if "cfg" in kinds and not non_product:
        target_types.add("class_definition")
    nodes = collect_nodes(tree.root_node, target_types)
    for key in (
        "assignment",
        "call",
        "subscript",
        "comparison_operator",
        "decorated_definition",
        "class_definition",
    ):
        nodes.setdefault(key, [])
    facts: list[Fact] = []

    if "env" in kinds:
        _extract_env_reads(nodes, data, rel_path, chash, facts, non_product)
    if not non_product:
        if "cli" in kinds:
            _extract_cli_definitions(nodes, data, rel_path, chash, facts)
        if "cfg" in kinds:
            _extract_config_classes(nodes, data, rel_path, chash, facts)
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


def _extract_kwarg_strings(call_node: Node, kw_name: str, data: bytes) -> list[str]:
    """Return string literals passed as `kw_name='...'` or `kw_name=['...', ...]`."""
    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return []
    for child in args_node.named_children:
        if child.type == "keyword_argument":
            name_node = child.child_by_field_name("name")
            val_node = child.child_by_field_name("value")
            if node_text(name_node, data) == kw_name and val_node is not None:
                if val_node.type == "string":
                    v = strip_quotes(node_text(val_node, data))
                    return [v] if v else []
                sub_strings = collect_nodes(val_node, {"string"})["string"]
                return [v for s in sub_strings if (v := strip_quotes(node_text(s, data)))]
    return []


def _extract_env_reads(
    nodes: dict[str, list[Node]],
    data: bytes,
    rel_path: str,
    chash: str,
    facts: list[Fact],
    non_product: bool,
) -> None:
    const_strings: dict[str, str] = {}
    for assign in nodes["assignment"]:
        left = assign.child_by_field_name("left")
        right = assign.child_by_field_name("right")
        if (
            left is not None
            and right is not None
            and left.type == "identifier"
            and right.type == "string"
        ):
            val = strip_quotes(node_text(right, data))
            if val:
                const_strings[node_text(left, data)] = val

    if not non_product and b"BaseSettings" in data:
        for cls in nodes["class_definition"]:
            sup = cls.child_by_field_name("superclasses")
            if sup is not None and "BaseSettings" in node_text(sup, data):
                ln_cls = cls.start_point[0] + 1
                facts.append(
                    Fact("dynamic_env", rel_path, "BaseSettings", rel_path, ln_cls, chash)
                )
                break

    if b"environ" not in data and b"getenv" not in data:
        return
    seen: set[tuple[str, int]] = set()

    def _first_arg_node(call_node: Node) -> Optional[Node]:
        args_node = call_node.child_by_field_name("arguments")
        if args_node is None:
            return None
        for ch in args_node.named_children:
            if ch.type != "comment":
                return ch
        return None

    for call in nodes["call"]:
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
            arg0 = _first_arg_node(call)
            ln = call.start_point[0] + 1
            key: Optional[str] = None
            if arg0 is not None and arg0.type == "string":
                key = strip_quotes(node_text(arg0, data))
            elif arg0 is not None and arg0.type == "identifier":
                key = const_strings.get(node_text(arg0, data))
            if key and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, func_txt, rel_path, ln, chash))
            elif not key and not non_product:
                facts.append(Fact("dynamic_env", rel_path, func_txt, rel_path, ln, chash))

    for sub in nodes["subscript"]:
        val_txt = node_text(sub.child_by_field_name("value"), data)
        if val_txt in {"os.environ", "environ"}:
            idx_node = sub.child_by_field_name("subscript")
            ln = sub.start_point[0] + 1
            key = None
            if idx_node is not None and idx_node.type == "string":
                key = strip_quotes(node_text(idx_node, data))
            elif idx_node is not None and idx_node.type == "identifier":
                key = const_strings.get(node_text(idx_node, data))
            if key and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, f"{val_txt}[]", rel_path, ln, chash))
            elif not key and not non_product:
                facts.append(Fact("dynamic_env", rel_path, f"{val_txt}[]", rel_path, ln, chash))

    for comp in nodes["comparison_operator"]:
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
    nodes: dict[str, list[Node]], data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    if b"entry_points" in data or b"pluggy" in data:
        facts.append(Fact("dynamic_cli", rel_path, "plugin_loader", rel_path, 1, chash))

    for dec in nodes["decorated_definition"]:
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
                for ev in _extract_kwarg_strings(call, "envvar", data):
                    facts.append(Fact("env_var", ev, "click:envvar", rel_path, ln, chash))
            elif fn.endswith("version_option") or fn == "version_option":
                facts.append(Fact("cli_flag", "--version", "click", rel_path, ln, chash))
            elif (
                fn.endswith(".command")
                or fn == "command"
                or ((fn.endswith(".group") or fn == "group") and fn != "click.group")
            ):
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
                ctx = _kwarg_value(call, "context_settings", data)
                if ctx and ("ignore_unknown_options" in ctx or "allow_extra_args" in ctx):
                    facts.append(Fact("cli_allow_unknown", "*", fn, rel_path, ln, chash))

        if has_command_dec and defn is not None and b"typer" in data:
            params = defn.child_by_field_name("parameters")
            if params is not None:
                sub_nodes = collect_nodes(
                    params, {"typed_default_parameter", "default_parameter", "typed_parameter"}
                )
                all_pnodes = (
                    sub_nodes["typed_default_parameter"]
                    + sub_nodes["default_parameter"]
                    + sub_nodes["typed_parameter"]
                )
                for pnode in all_pnodes:
                    pname = node_text(pnode.child_by_field_name("name"), data)
                    p_calls = collect_nodes(pnode, {"call"})["call"]
                    for pcall in p_calls:
                        pfn = node_text(pcall.child_by_field_name("function"), data)
                        if "Option" not in pfn and "typer.Option" not in node_text(pcall, data):
                            continue
                        ln = pnode.start_point[0] + 1
                        explicit_flags = [
                            a for a in _all_string_args(pcall, data) if a.startswith("--")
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
                        for ev in _extract_kwarg_strings(pcall, "envvar", data):
                            facts.append(Fact("env_var", ev, "typer:envvar", rel_path, ln, chash))

    for call in nodes["call"]:
        fn = node_text(call.child_by_field_name("function"), data)
        ln = call.start_point[0] + 1

        if fn.endswith((".option", ".Option")) or fn in {"option", "Option"}:
            for arg in _all_string_args(call, data):
                _record_flag_tokens(arg, "click", rel_path, ln, chash, facts)
            for s_node in collect_nodes(call, {"string"})["string"]:
                _record_flag_tokens(
                    strip_quotes(node_text(s_node, data)), "click", rel_path, ln, chash, facts
                )
            for ev in _extract_kwarg_strings(call, "envvar", data):
                facts.append(Fact("env_var", ev, "click:envvar", rel_path, ln, chash))
        elif fn.endswith(".make_parser") or fn == "make_parser":
            facts.append(Fact("dynamic_cli", rel_path, fn, rel_path, ln, chash))
            for arg in _all_string_args(call, data):
                if arg and re.match(r"^[A-Za-z][A-Za-z0-9_]*$", arg):
                    facts.append(
                        Fact(
                            "cli_flag",
                            f"--{arg.replace('_', '-')}",
                            "make_parser",
                            rel_path,
                            ln,
                            chash,
                        )
                    )
        elif fn.endswith(".add_argument") or fn == "add_argument":
            action = _kwarg_value(call, "action", data) or ""
            str_args = _all_string_args(call, data)
            has_literal_flag = False
            for arg in str_args:
                if arg.startswith("--"):
                    has_literal_flag = True
                    facts.append(Fact("cli_flag", arg, "argparse", rel_path, ln, chash))
                    if "BooleanOptionalAction" in action:
                        facts.append(
                            Fact("cli_flag", f"--no-{arg[2:]}", "argparse", rel_path, ln, chash)
                        )
            if not has_literal_flag and _first_string_arg(call, data) is None:
                facts.append(Fact("dynamic_cli", rel_path, "add_argument", rel_path, ln, chash))
            if (
                str_args
                and not any(a.startswith("-") for a in str_args)
                and str_args[0] in {"command", "subcommand", "cmd", "action"}
            ):
                for ch in _extract_kwarg_strings(call, "choices", data):
                    facts.append(
                        Fact("cli_subcommand", ch, "argparse:choices", rel_path, ln, chash)
                    )
        elif fn.endswith(".add_parser") or fn == "add_parser":
            subcmd = _first_string_arg(call, data)
            if subcmd:
                facts.append(Fact("cli_subcommand", subcmd, "argparse", rel_path, ln, chash))
            else:
                facts.append(Fact("dynamic_cli", rel_path, "add_parser", rel_path, ln, chash))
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
    nodes: dict[str, list[Node]], data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    """Extract config keys from Config/Settings/Options dataclasses, TypedDicts, and BaseModels."""
    for cls in nodes["class_definition"]:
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

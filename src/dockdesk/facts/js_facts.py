"""Tree-sitter based fact extractor for JavaScript and TypeScript files."""

from __future__ import annotations

import re
from pathlib import Path

from tree_sitter import Node

from dockdesk.facts.treesitter import (
    collect_nodes,
    language_for_path,
    node_text,
    parse_bytes,
    sha256_bytes,
    strip_quotes,
)
from dockdesk.models import Fact

CONFIG_TYPE_RE = re.compile(r"(Config|Settings|Options|Schema)$")
LONG_FLAG_RE = re.compile(r"--([a-zA-Z0-9][a-zA-Z0-9_-]*)")

_JS_TRIGGERS = (
    b"process.env",
    b"import.meta.env",
    b".option",
    b".requiredOption",
    b".options",
    b".command",
    b".version",
    b"allowUnknownOption",
    b"parseArgs",
    b"Config",
    b"Settings",
    b"Options",
    b"Schema",
)


def extract_js_facts(path: Path, rel_path: str) -> list[Fact]:
    """Extract env var reads, CLI flags/subcommands, and TS config keys from JS/TS files."""
    lang = language_for_path(path)
    if lang is None:
        return []
    try:
        data = path.read_bytes()
    except OSError:
        return []

    if not any(tok in data for tok in _JS_TRIGGERS):
        return []

    tree = parse_bytes(data, lang)
    if tree is None:
        return []
    chash = sha256_bytes(data)
    nodes = collect_nodes(
        tree.root_node,
        {
            "member_expression",
            "subscript_expression",
            "variable_declarator",
            "call_expression",
            "interface_declaration",
            "type_alias_declaration",
        },
    )
    facts: list[Fact] = []

    _extract_js_env_reads(nodes, data, rel_path, chash, facts)
    _extract_js_cli(nodes, data, rel_path, chash, facts)
    _extract_ts_config_keys(nodes, data, rel_path, chash, facts)
    return facts


def _extract_js_env_reads(
    nodes: dict[str, list[Node]], data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    if b"process.env" not in data and b"import.meta.env" not in data:
        return
    seen: set[tuple[str, int]] = set()

    for member in nodes["member_expression"]:
        obj_txt = node_text(member.child_by_field_name("object"), data)
        if obj_txt in ("process.env", "import.meta.env"):
            prop = member.child_by_field_name("property")
            key = node_text(prop, data)
            ln = member.start_point[0] + 1
            if key and key.isidentifier() and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, obj_txt, rel_path, ln, chash))

    for sub in nodes["subscript_expression"]:
        obj_txt = node_text(sub.child_by_field_name("object"), data)
        if obj_txt in ("process.env", "import.meta.env"):
            idx = sub.child_by_field_name("index")
            if idx is not None and idx.type == "string":
                key = strip_quotes(node_text(idx, data))
                ln = sub.start_point[0] + 1
                if key and (key, ln) not in seen:
                    seen.add((key, ln))
                    facts.append(Fact("env_var", key, f"{obj_txt}[]", rel_path, ln, chash))

    for decl in nodes["variable_declarator"]:
        val_txt = node_text(decl.child_by_field_name("value"), data)
        if val_txt not in ("process.env", "import.meta.env"):
            continue
        name_node = decl.child_by_field_name("name")
        if name_node is None or name_node.type != "object_pattern":
            continue
        for ch in name_node.named_children:
            key = ""
            if ch.type == "shorthand_property_identifier_pattern":
                key = node_text(ch, data)
            elif ch.type == "object_assignment_pattern":
                left = ch.child_by_field_name("left")
                if left is not None:
                    key = node_text(left, data)
            elif ch.type == "pair_pattern":
                knode = ch.child_by_field_name("key")
                if knode is not None:
                    key = strip_quotes(node_text(knode, data))
            ln = ch.start_point[0] + 1
            if key and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, f"destructured:{val_txt}", rel_path, ln, chash))


def _extract_js_cli(
    nodes: dict[str, list[Node]], data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    if not any(
        t in data
        for t in (
            b".option", b".requiredOption", b".options", b".command",
            b"allowUnknownOption", b"parseArgs", b".version",
        )
    ):
        return
    for call in nodes["call_expression"]:
        fn_node = call.child_by_field_name("function")
        fn_txt = node_text(fn_node, data)
        args_node = call.child_by_field_name("arguments")
        if args_node is None:
            continue
        ln = call.start_point[0] + 1

        method = fn_txt.rsplit(".", 1)[-1] if "." in fn_txt else fn_txt
        if method == "version":
            facts.append(Fact("cli_flag", "--version", "commander", rel_path, ln, chash))
            continue
        if method == "allowUnknownOption":
            facts.append(Fact("cli_allow_unknown", "*", "commander", rel_path, ln, chash))
            continue

        named_args = args_node.named_children
        if not named_args:
            continue

        if method in ("option", "requiredOption"):
            first = named_args[0]
            if first.type in ("string", "template_string"):
                spec = strip_quotes(node_text(first, data))
                matched_flags = LONG_FLAG_RE.findall(spec)
                if matched_flags:
                    for fl in matched_flags:
                        facts.append(Fact("cli_flag", f"--{fl}", "commander", rel_path, ln, chash))
                elif spec and re.match(r"^[a-zA-Z0-9_-]+$", spec):
                    facts.append(Fact("cli_flag", f"--{spec}", "yargs", rel_path, ln, chash))
        elif method == "options" and named_args[0].type == "object":
            for pair in named_args[0].named_children:
                if pair.type == "pair":
                    k = strip_quotes(node_text(pair.child_by_field_name("key"), data))
                    if k and re.match(r"^[a-zA-Z0-9_-]+$", k):
                        facts.append(Fact("cli_flag", f"--{k}", "yargs", rel_path, ln, chash))
        elif method == "command" and named_args[0].type in ("string", "template_string"):
            spec = strip_quotes(node_text(named_args[0], data)).strip()
            cmd = spec.split()[0] if spec else ""
            if cmd and not cmd.startswith(("<", "[", "-")):
                facts.append(Fact("cli_subcommand", cmd, "commander/yargs", rel_path, ln, chash))
        elif method == "parseArgs" and named_args[0].type == "object":
            for pair in named_args[0].named_children:
                if pair.type == "pair":
                    k = strip_quotes(node_text(pair.child_by_field_name("key"), data))
                    val = pair.child_by_field_name("value")
                    if k == "options" and val is not None and val.type == "object":
                        for opt in val.named_children:
                            if opt.type == "pair":
                                ok = strip_quotes(node_text(opt.child_by_field_name("key"), data))
                                if ok:
                                    facts.append(
                                        Fact(
                                            "cli_flag", f"--{ok}", "parseArgs", rel_path, ln, chash
                                        )
                                    )


def _extract_ts_config_keys(
    nodes: dict[str, list[Node]], data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    for iface in nodes["interface_declaration"] + nodes["type_alias_declaration"]:
        name = node_text(iface.child_by_field_name("name"), data)
        if not CONFIG_TYPE_RE.search(name):
            continue
        sub = collect_nodes(iface, {"property_signature"})
        for prop in sub["property_signature"]:
            k = strip_quotes(node_text(prop.child_by_field_name("name"), data))
            if k:
                ln = prop.start_point[0] + 1
                facts.append(Fact("config_key", k, name, rel_path, ln, chash))

"""Tree-sitter based fact extractor for JavaScript and TypeScript files."""

from __future__ import annotations

import re
from pathlib import Path

from tree_sitter import Node

from dockdesk.facts.treesitter import (
    iter_nodes,
    node_text,
    parse_source,
    sha256_bytes,
    strip_quotes,
)
from dockdesk.models import Fact

CONFIG_TYPE_RE = re.compile(r"(Config|Settings|Options|Schema)$")
LONG_FLAG_RE = re.compile(r"--([a-zA-Z0-9][a-zA-Z0-9_-]*)")


def extract_js_facts(path: Path, rel_path: str) -> list[Fact]:
    """Extract env var reads, CLI flags/subcommands, and TS config keys from JS/TS files."""
    parsed = parse_source(path)
    if parsed is None:
        return []
    tree, data, _ = parsed
    chash = sha256_bytes(data)
    root = tree.root_node
    facts: list[Fact] = []

    _extract_js_env_reads(root, data, rel_path, chash, facts)
    _extract_js_cli(root, data, rel_path, chash, facts)
    _extract_ts_config_keys(root, data, rel_path, chash, facts)
    return facts


def _extract_js_env_reads(
    root: Node, data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    seen: set[tuple[str, int]] = set()

    # process.env.FOO or import.meta.env.FOO
    for member in iter_nodes(root, {"member_expression"}):
        obj_txt = node_text(member.child_by_field_name("object"), data)
        if obj_txt in ("process.env", "import.meta.env"):
            prop = member.child_by_field_name("property")
            key = node_text(prop, data)
            ln = member.start_point[0] + 1
            if key and key.isidentifier() and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, obj_txt, rel_path, ln, chash))

    # process.env["FOO"]
    for sub in iter_nodes(root, {"subscript_expression"}):
        obj_txt = node_text(sub.child_by_field_name("object"), data)
        if obj_txt in ("process.env", "import.meta.env"):
            idx = sub.child_by_field_name("index")
            if idx is not None and idx.type == "string":
                key = strip_quotes(node_text(idx, data))
                ln = sub.start_point[0] + 1
                if key and (key, ln) not in seen:
                    seen.add((key, ln))
                    facts.append(Fact("env_var", key, f"{obj_txt}[]", rel_path, ln, chash))

    # const { FOO, BAR = "x" } = process.env
    for decl in iter_nodes(root, {"variable_declarator"}):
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
    root: Node, data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    for call in iter_nodes(root, {"call_expression"}):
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
    root: Node, data: bytes, rel_path: str, chash: str, facts: list[Fact]
) -> None:
    for iface in iter_nodes(root, {"interface_declaration", "type_alias_declaration"}):
        name = node_text(iface.child_by_field_name("name"), data)
        if not CONFIG_TYPE_RE.search(name):
            continue
        for prop in iter_nodes(iface, {"property_signature"}):
            k = strip_quotes(node_text(prop.child_by_field_name("name"), data))
            if k:
                ln = prop.start_point[0] + 1
                facts.append(Fact("config_key", k, name, rel_path, ln, chash))

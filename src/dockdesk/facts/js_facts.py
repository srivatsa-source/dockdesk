"""Tree-sitter based fact extractor for JavaScript and TypeScript files."""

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

CONFIG_TYPE_RE = re.compile(r"(Config|Settings)$")
LONG_FLAG_RE = re.compile(r"--([a-zA-Z0-9][a-zA-Z0-9_-]*)")

_JS_ENV_TRIGGERS = (
    b"process.env",
    b"import.meta.env",
    b"environmentVariable",
    b"envVar",
)
_JS_CLI_TRIGGERS = (
    b".option",
    b".requiredOption",
    b".options",
    b".command",
    b".version",
    b"allowUnknownOption",
    b"parseArgs",
)
_JS_CFG_TRIGGERS = (b"Config", b"Settings")
_JS_NON_PRODUCT_ENV_RE = re.compile(b"|".join(re.escape(t) for t in _JS_ENV_TRIGGERS))


@lru_cache(maxsize=16)
def _js_trigger_re(kinds: frozenset[str]) -> Optional[re.Pattern[bytes]]:
    triggers: list[bytes] = []
    if "env" in kinds:
        triggers.extend(_JS_ENV_TRIGGERS)
    if "cli" in kinds:
        triggers.extend(_JS_CLI_TRIGGERS)
    if "cfg" in kinds:
        triggers.extend(_JS_CFG_TRIGGERS)
    if not triggers:
        return None
    return re.compile(b"|".join(re.escape(t) for t in triggers))


def extract_js_facts(
    path: Path,
    rel_path: str,
    active_kinds: Optional[frozenset[str]] = None,
    env_tokens: Optional[tuple[bytes, ...]] = None,
) -> list[Fact]:
    """Extract env var reads, CLI flags/subcommands, and TS config keys from JS/TS files."""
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
        if _JS_NON_PRODUCT_ENV_RE.search(data) is None:
            return []
        if env_tokens is not None and not any(tok in data for tok in env_tokens):
            return []
    else:
        trig_re = _js_trigger_re(kinds)
        if trig_re is None or trig_re.search(data) is None:
            return []

    tree = parse_bytes(data, lang)
    if tree is None:
        return []
    chash = sha256_bytes(data)
    target_types: set[str] = set()
    if "env" in kinds:
        target_types.update(
            {"member_expression", "subscript_expression", "variable_declarator", "pair"}
        )
    if "cli" in kinds and not non_product:
        target_types.add("call_expression")
    if "cfg" in kinds and not non_product:
        target_types.update({"interface_declaration", "type_alias_declaration"})
    nodes = collect_nodes(tree.root_node, target_types)
    for key in (
        "member_expression",
        "subscript_expression",
        "variable_declarator",
        "pair",
        "call_expression",
        "interface_declaration",
        "type_alias_declaration",
    ):
        nodes.setdefault(key, [])
    facts: list[Fact] = []

    if "env" in kinds:
        _extract_js_env_reads(nodes, data, rel_path, chash, facts, non_product)
    if not non_product:
        if "cli" in kinds:
            _extract_js_cli(nodes, data, rel_path, chash, facts)
        if "cfg" in kinds:
            _extract_ts_config_keys(nodes, data, rel_path, chash, facts)
    return facts


_ENV_PROP_KEYS = frozenset({
    "environmentVariableName",
    "environmentVariable",
    "envVar",
    "envVariable",
    "apiKeyEnvVar",
})


def _extract_js_env_reads(
    nodes: dict[str, list[Node]],
    data: bytes,
    rel_path: str,
    chash: str,
    facts: list[Fact],
    non_product: bool,
) -> None:
    seen: set[tuple[str, int]] = set()

    for pair in nodes["pair"]:
        k = strip_quotes(node_text(pair.child_by_field_name("key"), data))
        vnode = pair.child_by_field_name("value")
        if k in _ENV_PROP_KEYS and vnode is not None and vnode.type == "string":
            key = strip_quotes(node_text(vnode, data))
            ln = pair.start_point[0] + 1
            if key and key.isidentifier() and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, f"prop:{k}", rel_path, ln, chash))

    if b"process.env" not in data and b"import.meta.env" not in data:
        return

    const_strings: dict[str, str] = {}
    for decl in nodes["variable_declarator"]:
        name_node = decl.child_by_field_name("name")
        val_node = decl.child_by_field_name("value")
        if (
            name_node is not None
            and name_node.type == "identifier"
            and val_node is not None
            and val_node.type in ("string", "template_string")
        ):
            v = strip_quotes(node_text(val_node, data))
            if v:
                const_strings[node_text(name_node, data)] = v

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
            ln = sub.start_point[0] + 1
            key = ""
            if idx is not None and idx.type == "string":
                key = strip_quotes(node_text(idx, data))
            elif idx is not None and idx.type == "identifier":
                key = const_strings.get(node_text(idx, data), "")
            if key and (key, ln) not in seen:
                seen.add((key, ln))
                facts.append(Fact("env_var", key, f"{obj_txt}[]", rel_path, ln, chash))
            elif not key and not non_product:
                facts.append(Fact("dynamic_env", rel_path, f"{obj_txt}[]", rel_path, ln, chash))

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
        if method == "allowUnknownOption":
            facts.append(Fact("cli_allow_unknown", "*", "commander", rel_path, ln, chash))
            continue

        named_args = args_node.named_children
        if not named_args:
            continue

        if (
            method == "version"
            and "." in fn_txt
            and named_args[0].type in ("string", "template_string")
        ):
            facts.append(Fact("cli_flag", "--version", "commander", rel_path, ln, chash))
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
                    if (
                        len(named_args) >= 2
                        and not spec.startswith("no-")
                        and "boolean" in node_text(named_args[1], data)
                    ):
                        facts.append(
                            Fact("cli_flag", f"--no-{spec}", "yargs", rel_path, ln, chash)
                        )
        elif method == "options" and named_args[0].type == "object":
            for pair in named_args[0].named_children:
                if pair.type == "pair":
                    k = strip_quotes(node_text(pair.child_by_field_name("key"), data))
                    if k and re.match(r"^[a-zA-Z0-9_-]+$", k):
                        facts.append(Fact("cli_flag", f"--{k}", "yargs", rel_path, ln, chash))
                        val_node = pair.child_by_field_name("value")
                        if (
                            val_node is not None
                            and not k.startswith("no-")
                            and "boolean" in node_text(val_node, data)
                        ):
                            facts.append(
                                Fact("cli_flag", f"--no-{k}", "yargs", rel_path, ln, chash)
                            )
        elif method == "command":
            if named_args[0].type in ("string", "template_string"):
                spec = strip_quotes(node_text(named_args[0], data)).strip()
                cmd = spec.split()[0] if spec else ""
                if cmd and not cmd.startswith(("<", "[", "-")):
                    facts.append(
                        Fact("cli_subcommand", cmd, "commander/yargs", rel_path, ln, chash)
                    )
            else:
                facts.append(Fact("dynamic_cli", rel_path, "js:command", rel_path, ln, chash))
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

"""Non-executing, span-based adapters for declared scalar and flat-list fields.

Unsupported syntax stays read-only. No adapter serializes an entire application
configuration just to change one field, or evaluates PHP/JavaScript code.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import math
import re
from typing import Any

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode


FORMATS = ("yaml", "json", "jsonc", "env", "properties", "ini", "conf", "php", "javascript")


@dataclass(frozen=True)
class Field:
    value: Any
    start: int
    end: int
    remove_start: int
    remove_end: int
    style: str = ""
    editable: bool = True


def selector(value: object) -> tuple[str | int, ...]:
    if isinstance(value, str):
        parts: list[str | int] = value.split(".")
    elif isinstance(value, list):
        parts = value
    else:
        raise ValueError("seed_configuration_selector_invalid")
    if not parts or any(not isinstance(p, (str, int)) or isinstance(p, bool) or p == "" for p in parts):
        raise ValueError("seed_configuration_selector_invalid")
    return tuple(parts)


def _yaml_fields(text: str) -> dict[tuple[str | int, ...], Field]:
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        raise ValueError("seed_configuration_parse_failed") from exc
    result = {}
    seen: set[int] = set()

    def walk(current: object, path: tuple[str | int, ...], removal: tuple[int, int] | None = None) -> None:
        if id(current) in seen:
            raise ValueError("seed_configuration_yaml_alias_unsupported")
        seen.add(id(current))
        if isinstance(current, MappingNode):
            keys = set()
            for key, value in current.value:
                if not isinstance(key, ScalarNode) or key.value in keys or key.value == "<<":
                    raise ValueError("seed_configuration_duplicate_or_complex_key")
                keys.add(key.value)
                start = text.rfind("\n", 0, key.start_mark.index) + 1
                end = text.find("\n", value.end_mark.index)
                end = len(text) if end < 0 else end + 1
                if value.end_mark.column == 0:
                    end = value.end_mark.index
                # Flow mappings require punctuation-aware removal; scalar
                # replacement is safe but removal is intentionally unsupported.
                if current.flow_style:
                    start, end = -1, -1
                walk(value, (*path, key.value), (start, end))
        elif isinstance(current, SequenceNode):
            for index, value in enumerate(current.value):
                walk(value, (*path, index), (-1, -1))
            start, end = current.start_mark.index, current.end_mark.index
            if not current.flow_style and current.value:
                end = current.value[-1].end_mark.index
            values = [result.get((*path, i)) for i in range(len(current.value))]
            # Whole-list edits cannot silently discard comments or anchors.
            editable = all(v is not None and v.editable and not isinstance(v.value, list) for v in values)
            try:
                editable = editable and not any(isinstance(t, (yaml.tokens.AnchorToken, yaml.tokens.TagToken)) for t in yaml.scan(text[start:end]))
            except yaml.YAMLError:
                editable = False
            if any(line.strip().startswith('#') or re.search(r'\s+#', line) for line in text[start:end].splitlines()):
                editable = False
            removal_start, removal_end = removal or (-1, -1)
            result[path] = Field([v.value for v in values] if editable else None, start, end,
                                 removal_start, removal_end, "", editable)
        elif isinstance(current, ScalarNode):
            if current.tag not in {"tag:yaml.org,2002:" + t for t in ("str", "int", "float", "bool", "null")}:
                return
            value = yaml.safe_load(text[current.start_mark.index:current.end_mark.index])
            start, end = removal or (-1, -1)
            result[path] = Field(value, current.start_mark.index, current.end_mark.index, start, end, current.style or "")
    if node is not None:
        walk(node, ())
    return result


LEXEME_PATTERN = re.compile(
    r"(?P<space>\s+)|(?P<comment>//[^\n]*|/\*[\s\S]*?\*/|\#[^\n]*)|"
    r"(?P<template>`(?:\\.|[^`\\])*`)|"
    r"(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
    r"(?P<number>-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)|"
    r"(?P<arrow>=>)|(?P<word>[A-Za-z_$][\w$]*)|(?P<punct>[^\s])"
)


def _literal(value: str, kind: str, fmt: str) -> tuple[Any, bool]:
    if kind == "number":
        number = float(value) if any(c in value for c in ".eE") else int(value)
        return number, math.isfinite(number)
    if kind == "string":
        if fmt == "php":
            if value.startswith('"') and "$" in value:
                return None, False
            if value.startswith("'"):
                return value[1:-1].replace("\\'", "'").replace("\\\\", "\\"), True
        try:
            parsed = json.loads(value) if value.startswith('"') else ast.literal_eval(value)
            return parsed, isinstance(parsed, str)
        except (ValueError, SyntaxError):
            return None, False
    simple = {"true": True, "false": False, "null": None}
    name = value.lower() if fmt == "php" else value
    return simple.get(name), name in simple


def _object_fields(text: str, fmt: str, containers: dict | None = None) -> dict[tuple[str | int, ...], Field]:
    if fmt == "json":
        try:
            json.loads(text)
        except ValueError as exc:
            raise ValueError("seed_configuration_parse_failed") from exc
    tokens = [(m.group(), m.lastgroup, m.start(), m.end()) for m in LEXEME_PATTERN.finditer(text)
              if m.lastgroup not in {"space", "comment"}]
    # Recognize the real top-level export, never a regex match inside a string,
    # comment, function, or template literal. Dynamic module preludes need an
    # explicit adapter rather than guessing which object the application uses.
    words = [t[0] for t in tokens]
    if fmt == "php":
        if words[:4] != ["<", "?", "php", "return"]:
            raise ValueError("seed_configuration_literal_root_required")
        tokens = tokens[4:]
        if not tokens or tokens[0][0] not in {"[", "array"}:
            raise ValueError("seed_configuration_literal_root_required")
    elif fmt == "javascript":
        # Only syntactic imports may precede the literal export. Their modules
        # are never loaded. Tokens retain original offsets for minimal edits.
        while len(tokens) >= 4 and [t[0] for t in tokens[:1]] == ["import"]:
            if tokens[1][1] != "word" or tokens[2][0] != "from" or tokens[3][1] != "string":
                raise ValueError("seed_configuration_module_prelude_unsupported")
            tokens = tokens[4:]
            if tokens and tokens[0][0] == ";":
                tokens = tokens[1:]
        words = [t[0] for t in tokens]
        if words[:2] == ["export", "default"]:
            tokens = tokens[2:]
        elif words[:4] == ["module", ".", "exports", "="]:
            tokens = tokens[4:]
        else:
            raise ValueError("seed_configuration_literal_root_required")
        if not tokens or tokens[0][0] != "{" or any(t[0] == "`" for t in tokens):
            raise ValueError("seed_configuration_literal_root_required")
    fields: dict[tuple[str | int, ...], Field] = {}
    index = 0

    def parse(path: tuple[str | int, ...]) -> tuple[int, int, Any, bool]:
        nonlocal index
        if index >= len(tokens):
            raise ValueError("seed_configuration_parse_failed")
        start = tokens[index][2]
        if tokens[index][0] == "array" and fmt == "php":
            index += 1
            if index >= len(tokens) or tokens[index][0] != "(":
                raise ValueError("seed_configuration_parse_failed")
        opening = tokens[index][0]
        if opening in {"{", "[", "("}:
            opening_end = tokens[index][3]
            closing = {"{": "}", "[": "]", "(": ")"}[opening]
            mapping = opening == "{" or fmt == "php"
            index += 1
            keys: set[str | int] = set()
            sequence_index = 0
            sequence_values = []
            sequence_editable = True
            previous_comma: int | None = None
            while index < len(tokens) and tokens[index][0] != closing:
                entry_start = tokens[index][2]
                php_sequence = fmt == "php" and (index + 1 >= len(tokens) or tokens[index + 1][0] != "=>")
                if mapping and not php_sequence:
                    raw, kind, _, _ = tokens[index]
                    if kind == "string":
                        key, valid = _literal(raw, kind, fmt)
                        if not valid:
                            raise ValueError("seed_configuration_complex_key")
                    elif kind == "word" and fmt == "javascript":
                        key = raw
                    elif kind == "number" and fmt == "php" and re.fullmatch(r"-?\d+", raw):
                        key = int(raw)
                    else:
                        raise ValueError("seed_configuration_complex_key")
                    if fmt == "php" and isinstance(key, str) and re.fullmatch(r"0|-?[1-9]\d*", key):
                        key = int(key)
                    if fmt == "php" and isinstance(key, int):
                        sequence_index = max(sequence_index, key + 1)
                    index += 1
                    if index >= len(tokens) or tokens[index][0] != ("=>" if fmt == "php" else ":"):
                        raise ValueError("seed_configuration_parse_failed")
                    index += 1
                else:
                    key = sequence_index
                    sequence_index += 1
                if key in keys:
                    raise ValueError("seed_configuration_duplicate_or_complex_key")
                keys.add(key)
                value_start, value_end, value, editable = parse((*path, key))
                sequence_editable = sequence_editable and key == len(sequence_values) and editable and value is not _CONTAINER and not isinstance(value, list)
                sequence_values.append(value)
                has_comma = index < len(tokens) and tokens[index][0] == ","
                removal_start = entry_start if has_comma or previous_comma is None else previous_comma
                removal_end = tokens[index][3] if has_comma else value_end
                if value is not _CONTAINER:
                    fields[(*path, key)] = Field(value, value_start, value_end, removal_start, removal_end,
                                               text[value_start:value_start + 1], editable)
                if has_comma:
                    previous_comma = tokens[index][2]
                    index += 1
                elif index >= len(tokens) or tokens[index][0] != closing:
                    raise ValueError("seed_configuration_parse_failed")
            if index >= len(tokens):
                raise ValueError("seed_configuration_parse_failed")
            end = tokens[index][3]
            if containers is not None:
                containers[path] = {"start": opening_end, "end": tokens[index][2], "mapping": mapping,
                    "has_items": bool(keys), "trailing_comma": tokens[index - 1][0] == ","}
            index += 1
            if opening == "[" and fmt != "php" or fmt == "php" and keys == set(range(len(keys))):
                has_comments = any(m.lastgroup == "comment" for m in LEXEME_PATTERN.finditer(text[start:end]))
                sequence_editable = sequence_editable and not has_comments
                return start, end, sequence_values if sequence_editable else None, sequence_editable
            return start, end, _CONTAINER, False
        raw, kind, start, end = tokens[index]
        value, editable = _literal(raw, str(kind), fmt)
        index += 1
        # Consume dynamic expressions as opaque spans, never evaluate them.
        depth = 0
        while index < len(tokens):
            raw = tokens[index][0]
            if depth == 0 and raw in {",", "}", "]", ")"}:
                break
            if raw in {"(", "[", "{"}:
                depth += 1
            elif raw in {")", "]", "}"}:
                depth -= 1
            end = tokens[index][3]
            index += 1
            editable = False
            value = None
        return start, end, value, editable

    if not tokens or (fmt in {"json", "jsonc"} and tokens[0][0] not in {"{", "["}):
        raise ValueError("seed_configuration_parse_failed")
    parse(())
    remaining = [t[0] for t in tokens[index:]]
    if remaining and remaining not in ([";"], [";", "?", ">"]):
        raise ValueError("seed_configuration_trailing_code_unsupported")
    return fields


_CONTAINER = object()


def _line_fields(text: str, fmt: str) -> dict[tuple[str | int, ...], Field]:
    result = {}
    section = "DEFAULT"
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";", "!")):
            offset += len(line)
            continue
        header = re.fullmatch(r"\s*\[([^]\r\n]+)\]\s*(?:[#;].*)?", line.strip())
        if header and fmt in {"ini", "conf"}:
            section = header[1]
            offset += len(line)
            continue
        match = re.fullmatch(r"(?P<prefix>\s*(?:export\s+)?(?P<key>[^\s=:#]+)\s*[=:]\s*)(?P<value>[^\r\n]*)(?:\r?\n)?", line)
        if not match:
            raise ValueError("seed_configuration_line_syntax_unsupported")
        key = match["key"]
        path = (section, key.lower()) if fmt in {"ini", "conf"} else (key,)
        if path in result:
            raise ValueError("seed_configuration_duplicate_or_complex_key")
        value = match["value"].rstrip()
        raw = value
        editable = not (raw.endswith("\\") or "${" in raw or "$(" in raw or "%(" in raw)
        if fmt == "properties" and ("\\" in raw or "\\" in key):
            editable = False
        if fmt == "env" and raw[:1] in {"'", '"'}:
            parsed, valid = _literal(raw, "string", "javascript")
            value, editable = parsed, editable and valid
        elif fmt == "env":
            comment = re.search(r"\s+#", raw)
            if comment:
                raw = raw[:comment.start()]
                value = raw
        start = offset + len(match["prefix"])
        result[path] = Field(value, start, start + len(raw), offset, offset + len(line), raw[:1], editable)
        offset += len(line)
    return result


def fields(text: str, fmt: str) -> dict[tuple[str | int, ...], Field]:
    if fmt == "yaml":
        return _yaml_fields(text)
    if fmt in {"json", "jsonc", "php", "javascript"}:
        return _object_fields(text, fmt)
    if fmt in {"env", "properties", "ini", "conf"}:
        return _line_fields(text, fmt)
    raise ValueError("seed_configuration_format_unsupported")


def validate_value(value: object, schema: dict[str, Any]) -> None:
    kind = schema.get("type", "string")
    if kind == "array":
        if not isinstance(value, list) or len(value) > min(schema.get("maxItems", 200), 200) or len(value) < schema.get("minItems", 0):
            raise ValueError("seed_configuration_value_type_invalid")
        for item in value:
            validate_value(item, schema.get("items") or {"type": "string"})
        return
    valid = {"string": isinstance(value, str), "integer": type(value) is int,
             "number": type(value) in {float, int} and math.isfinite(value),
             "boolean": type(value) is bool, "null": value is None}.get(kind, False)
    if not valid:
        raise ValueError("seed_configuration_value_type_invalid")
    if isinstance(value, str) and (len(value) > min(int(schema.get("maxLength", 2000)), 20000) or "\x00" in value):
        raise ValueError("seed_configuration_value_length_invalid")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("seed_configuration_value_not_allowed")
    if type(value) in {int, float}:
        if "minimum" in schema and value < schema["minimum"] or "maximum" in schema and value > schema["maximum"]:
            raise ValueError("seed_configuration_value_out_of_range")


def _php_literal(value: object) -> str:
    if isinstance(value, str):
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    if isinstance(value, list):
        return "[" + ", ".join(_php_literal(item) for item in value) + "]"
    return json.dumps(value, allow_nan=False)


def replace_field(text: str, fmt: str, path: tuple[str | int, ...], value: object, *, remove: bool = False) -> str:
    if isinstance(value, list) and fmt in {"env", "properties", "ini", "conf"}:
        raise ValueError("seed_configuration_list_format_unsupported")
    available = fields(text, fmt)
    field = available.get(path)
    if field is None:
        if remove:
            raise ValueError("seed_configuration_field_missing")
        return insert_field(text, fmt, path, value)
    if not field.editable:
        raise ValueError("seed_configuration_expression_readonly")
    if not remove and type(field.value) is type(value) and field.value == value:
        return text
    if remove:
        if field.remove_start < 0:
            raise ValueError("seed_configuration_remove_unsupported")
        proposed = text[:field.remove_start] + text[field.remove_end:]
    else:
        if fmt == "yaml":
            rendered = yaml.safe_dump(value, allow_unicode=True, default_flow_style=True).strip()
            rendered = re.sub(r"\n\.\.\.$", "", rendered)
            if isinstance(value, str):
                rendered = json.dumps(value, ensure_ascii=False)
        elif fmt in {"json", "jsonc", "javascript"}:
            rendered = json.dumps(value, ensure_ascii=False, allow_nan=False)
            if fmt == "javascript" and isinstance(value, str) and text[field.start:field.start + 1] == "'":
                # Keep the declared literal's quote style, including when a
                # temporary value is changed back during acceptance.
                rendered = "'" + rendered[1:-1].replace('\\"', '"').replace("'", "\\'") + "'"
        elif fmt == "php":
            rendered = _php_literal(value)
        else:
            rendered = str(value).lower() if isinstance(value, bool) else str(value)
            if any(c in rendered for c in "\r\n\x00"):
                raise ValueError("seed_configuration_multiline_unsupported")
            if fmt == "env" and (any(c.isspace() for c in rendered) or any(c in rendered for c in "#$'\"")):
                rendered = "'" + rendered.replace("\\", "\\\\").replace("'", "\\'") + "'"
        if fmt == "yaml" and text[field.start:field.end].endswith("\n"):
            rendered += "\n"
        proposed = text[:field.start] + rendered + text[field.end:]
    checked = fields(proposed, fmt)
    if remove:
        if path in checked:
            raise ValueError("seed_configuration_readback_failed")
    else:
        actual = checked.get(path)
        expected = str(value).lower() if isinstance(value, bool) else str(value)
        if actual is None or not actual.editable or (actual.value != value and not (fmt in {"env", "properties", "ini", "conf"} and actual.value == expected)):
            raise ValueError("seed_configuration_readback_failed")
    return proposed


def insert_field(text: str, fmt: str, path: tuple[str | int, ...], value: object) -> str:
    """Re-establish a declared override after reset without serializing its file."""
    if isinstance(value, list) and fmt in {"env", "properties", "ini", "conf"}:
        raise ValueError("seed_configuration_list_format_unsupported")
    if path in fields(text, fmt) or not isinstance(path[-1], str):
        raise ValueError("seed_configuration_insert_unsupported")
    newline = "\r\n" if "\r\n" in text else "\n"
    if fmt in {"json", "jsonc", "javascript", "php"}:
        containers = {}; _object_fields(text, fmt, containers)
        parent = containers.get(path[:-1])
        if not parent or not parent["mapping"]:
            raise ValueError("seed_configuration_insert_unsupported")
        quote = lambda item: "'" + item.replace("\\", "\\\\").replace("'", "\\'") + "'"
        name = quote(path[-1]) if fmt == "php" else json.dumps(path[-1], ensure_ascii=False)
        rendered = _php_literal(value) if fmt == "php" else json.dumps(value, ensure_ascii=False, allow_nan=False)
        comma = "," if parent["has_items"] and not parent["trailing_comma"] else ""
        insertion = comma + newline + name + (" => " if fmt == "php" else ": ") + rendered + newline
        offset = parent["end"]
    elif fmt == "yaml":
        parent = yaml.compose(text, Loader=yaml.SafeLoader)
        for part in path[:-1]:
            if not isinstance(parent, MappingNode):
                raise ValueError("seed_configuration_insert_unsupported")
            parent = next((v for k, v in parent.value if isinstance(k, ScalarNode) and k.value == part), None)
        if not isinstance(parent, MappingNode):
            raise ValueError("seed_configuration_insert_unsupported")
        entry = json.dumps(path[-1], ensure_ascii=False) + ": " + json.dumps(value, ensure_ascii=False, allow_nan=False)
        if parent.flow_style:
            offset = parent.end_mark.index - 1
            insertion = (", " if parent.value else "") + entry
        else:
            offset = parent.end_mark.index
            insertion = (newline if offset and text[offset - 1] != "\n" else "") + " " * parent.start_mark.column + entry + newline
    elif fmt in {"env", "properties", "ini", "conf"}:
        if not re.fullmatch(r"[^\s=:#]+", path[-1]):
            raise ValueError("seed_configuration_insert_unsupported")
        rendered = str(value).lower() if isinstance(value, bool) else str(value)
        if any(c in rendered for c in "\r\n\x00"):
            raise ValueError("seed_configuration_multiline_unsupported")
        if fmt == "env" and (any(c.isspace() for c in rendered) or any(c in rendered for c in "#$'\"")):
            rendered = "'" + rendered.replace("\\", "\\\\").replace("'", "\\'") + "'"
        offset = len(text)
        if fmt in {"ini", "conf"}:
            if len(path) != 2:
                raise ValueError("seed_configuration_insert_unsupported")
            headers = list(re.finditer(r"(?m)^\s*\[([^]\r\n]+)\][^\r\n]*(?:\r?\n|$)", text))
            section = next((i for i, match in enumerate(headers) if match[1] == path[0]), None)
            if section is None:
                raise ValueError("seed_configuration_insert_unsupported")
            offset = headers[section + 1].start() if section + 1 < len(headers) else len(text)
        elif len(path) != 1:
            raise ValueError("seed_configuration_insert_unsupported")
        insertion = (newline if offset and text[offset - 1] != "\n" else "") + path[-1] + "=" + rendered + newline
    else:
        raise ValueError("seed_configuration_insert_unsupported")
    proposed = text[:offset] + insertion + text[offset:]
    actual = fields(proposed, fmt).get(path)
    expected = str(value).lower() if isinstance(value, bool) else str(value)
    if actual is None or not actual.editable or (actual.value != value and not (fmt in {"env", "properties", "ini", "conf"} and actual.value == expected)):
        raise ValueError("seed_configuration_readback_failed")
    return proposed

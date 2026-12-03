"""Schema-declared configuration fields; application files remain authoritative."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import fnmatch
import json
import os
from pathlib import Path
import secrets
from typing import Any

import yaml

from .catalog import catalog, contract_fingerprint
from .changes import _apply_fields, _apply_paths, _mapping_value, _parse, plan_change_set
from .config_adapters import FORMATS, fields, insert_field, replace_field, selector, validate_value
from .file_transactions import bounded_path, digest, read_text
from .component_governance import KEY, SENSITIVE, _commands, command_has_secret, _component_context, _mapping, _revision, _git, governance_guard


def _declarations(context: dict[str, Any], *, validate_formats: bool = True) -> list[dict[str, Any]]:
    refs = _mapping(context["descriptor"].get("configuration")).get("component_refs", [])
    keys = {str(c.get("key") or c.get("app_key")) for c in context["projection"].get("configs", {}).get(".maw/components.yaml", {}).get("components", []) if isinstance(c, dict)}
    if not isinstance(refs, list) or len(refs) > 200 or any(not isinstance(ref, str) or not KEY.fullmatch(ref) or ref not in keys for ref in refs):
        raise ValueError("seed_configuration_component_refs_invalid")
    items = _mapping(context["descriptor"].get("configuration")).get("items", [])
    if not isinstance(items, list) or len(items) > 200:
        raise ValueError("seed_configuration_declarations_invalid")
    observer = _mapping(context["descriptor"].get("configuration")).get("observer_app_key", "")
    if observer:
        if not isinstance(observer, str) or not KEY.fullmatch(observer):
            raise ValueError("seed_configuration_observer_not_declared")
        app = context["projection"]["configs"].get(".maw/app-runtime.yaml", {}).get("app_runtime", {}).get("apps", {}).get(observer)
        if not isinstance(observer, str) or not KEY.fullmatch(observer) or not app or app.get("component_ref") != context["component"]["key"]:
            raise ValueError("seed_configuration_observer_not_declared")
    ids = set()
    for item in items:
        if not isinstance(item, dict) or not KEY.fullmatch(str(item.get("id") or "")) or item["id"] in ids:
            raise ValueError("seed_configuration_identity_invalid")
        ids.add(item["id"])
        from .component_runtime_index import validate_index
        validate_index(context, item.get("runtime_index"))
        if validate_formats and item.get("format") not in FORMATS:
            raise ValueError("seed_configuration_format_unsupported")
        selector(item.get("selector"))
        if item.get("merge_strategy", "first_match") not in {"first_match", "last_wins"}:
            raise ValueError("seed_configuration_merge_strategy_invalid")
        sources = item.get("sources") or [item.get("target")]
        if not isinstance(sources, list) or not 1 <= len(sources) <= 16:
            raise ValueError("seed_configuration_sources_invalid")
        for source in sources:
            if not isinstance(source, dict) or source.get("root_ref") not in {"engineering", "source", "governance"}:
                raise ValueError("seed_configuration_target_invalid")
            relative = str(source.get("relative_path") or "")
            if not relative or Path(relative).is_absolute() or ".." in Path(relative).parts or ".git" in Path(relative).parts or "\\" in relative:
                raise ValueError("seed_configuration_target_invalid")
        schema = _mapping(item.get("value_schema"))
        if schema.get("type", "string") not in {"string", "integer", "number", "boolean", "null", "array"}:
            raise ValueError("seed_configuration_value_type_invalid")
        if schema.get("type") == "array":
            item_schema = schema.get("items", {"type": "string"})
            if not isinstance(item_schema, dict) or item_schema.get("type", "string") not in {"string", "integer", "number", "boolean", "null"}:
                raise ValueError("seed_configuration_value_schema_invalid")
            if set(item_schema) - {"type"}:
                raise ValueError("seed_configuration_value_schema_invalid")
            if any(type(schema[f]) is not int or not 0 <= schema[f] <= 200 for f in ("minItems", "maxItems") if f in schema):
                raise ValueError("seed_configuration_value_schema_invalid")
            if schema.get("minItems", 0) > schema.get("maxItems", 200):
                raise ValueError("seed_configuration_value_schema_invalid")
        if "maxLength" in schema and (type(schema["maxLength"]) is not int or not 0 <= schema["maxLength"] <= 20000):
            raise ValueError("seed_configuration_value_schema_invalid")
        if any(type(schema[f]) not in {int, float} for f in ("minimum", "maximum") if f in schema):
            raise ValueError("seed_configuration_value_schema_invalid")
        if "enum" in schema and (not isinstance(schema["enum"], list) or len(schema["enum"]) > 100 or any(isinstance(v, (dict, list)) for v in schema["enum"])):
            raise ValueError("seed_configuration_value_schema_invalid")
        if item.get("write_source", 0) not in range(len(sources)):
            raise ValueError("seed_configuration_write_source_invalid")
    return items


def _target(context: dict[str, Any], target: dict[str, Any], *, writing: bool = False) -> Path:
    root_ref = str(target.get("root_ref") or "")
    root = context["roots"].get(root_ref)
    if root is None:
        raise ValueError("seed_component_source_unbound")
    relative = str(target.get("relative_path") or "")
    path = bounded_path(root, relative)
    if writing:
        if not os.access(path, os.W_OK) or not os.access(path.parent, os.W_OK) or path.exists() and not path.stat().st_mode & 0o222:
            raise ValueError("seed_configuration_file_readonly")
        if ".local" in Path(relative).parts or ".ssh" in Path(relative).parts:
            raise ValueError("seed_configuration_path_forbidden")
        external = context["source"].get("mode") == "external_git" and root_ref in {"source", "engineering"}
        boundaries = _mapping(context["descriptor"].get("boundaries"))
        if external:
            allowed = _mapping(context["descriptor"].get("configuration")).get("source_write_paths", [])
            if not isinstance(allowed, list) or not any(fnmatch.fnmatchcase(relative, str(pattern)) for pattern in allowed):
                raise ValueError("seed_configuration_source_write_scope_required")
            worktree = context["roots"]["worktree"]
            if _git(worktree, "rev-parse", "--verify", "HEAD") and not _git(worktree, "symbolic-ref", "--quiet", "HEAD"):
                raise ValueError("seed_configuration_detached_worktree_readonly")
        else:
            project_relative = str(path.relative_to(context["root"]))
            allowed = boundaries.get("allowed_paths", [])
            forbidden = boundaries.get("forbidden_paths", [])
            if not isinstance(allowed, list) or not any(fnmatch.fnmatchcase(project_relative, str(pattern)) for pattern in allowed):
                raise ValueError("seed_configuration_path_not_allowed")
            if any(fnmatch.fnmatchcase(project_relative, str(pattern)) for pattern in forbidden):
                raise ValueError("seed_configuration_path_forbidden")
    return path


def _is_sensitive(item: dict[str, Any]) -> bool:
    return bool(item.get("sensitive")) or bool(SENSITIVE.search(" ".join(map(str, selector(item["selector"])))))


def configuration_items(context: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    try:
        declarations = _declarations(context, validate_formats=False)
    except ValueError as exc:
        return [{"id": "declarations", "label": "配置声明", "status": "invalid", "editable": False,
            "reason": str(exc), "layers": [], "value": None, "effective_source": None,
            "effective_value_status": "unknown", "value_schema": {"type": "string"}, "write_source": 0}]
    for item in declarations:
        private_value = None
        sensitive = _is_sensitive(item)
        sources = item.get("sources") or [item["target"]]
        selected = int(item.get("write_source", 0))
        layers = []
        found = False
        origin = None
        origin_unknown = False
        status, reason = "valid", ""
        list_unsupported = _mapping(item.get("value_schema")).get("type") == "array" and item["format"] in {"env", "properties", "ini", "conf"}
        for index, target in enumerate(sources):
            layer = {"index": index, "target": {k: v for k, v in target.items() if k in {"root_ref", "relative_path", "scope"}}, "present": False, "scope": str(target.get("scope") or item.get("scope") or "shared")}
            source_read = False
            try:
                if item["format"] not in FORMATS:
                    raise ValueError("seed_configuration_format_unsupported")
                path = _target(context, target)
                text, _, exists = read_text(path)
                field = fields(text, str(item["format"])).get(selector(item["selector"])) if exists else None
                source_read = True
                if field:
                    layer.update(present=True, editable=field.editable)
                    if not found or item.get("merge_strategy") == "last_wins":
                        private_value, origin, found = field.value if field.editable else None, index, True
                        origin_unknown = not field.editable
                    if not field.editable:
                        layer["reason"] = "seed_configuration_expression_readonly"
                    else:
                        layer["value"] = None if sensitive else field.value
                if index == selected:
                    if not exists:
                        raise ValueError("seed_configuration_file_missing")
                    if field is None:
                        if len(sources) < 2:
                            raise ValueError("seed_configuration_field_missing")
                        sample = {"integer": 0, "number": 0, "boolean": False, "null": None, "array": []}.get(_mapping(item.get("value_schema")).get("type"), "")
                        insert_field(text, item["format"], selector(item["selector"]), sample)
                    if field is not None and not field.editable:
                        raise ValueError("seed_configuration_expression_readonly")
                    _target(context, target, writing=True)
            except (ValueError, OSError, UnicodeError) as exc:
                code = str(exc) if str(exc).startswith("seed_") else "seed_configuration_file_unavailable"
                layer["reason"] = code
                if not source_read and (not found or item.get("merge_strategy") == "last_wins"):
                    # An unreadable winning layer may contain this field. Do
                    # not present a lower layer as effective by assuming absence.
                    private_value, origin, found, origin_unknown = None, index, True, True
                if index == selected:
                    status, reason = "invalid", code
            layers.append(layer)
        if list_unsupported:
            reason = "seed_configuration_list_format_unsupported"
        if sensitive:
            reason = "seed_configuration_credential_binding_required"
        if not context["projection"].get("editable"):
            reason = "seed_change_project_not_editable"
        public_schema = {k: v for k, v in _mapping(item.get("value_schema")).items() if k in {"type", "enum", "minimum", "maximum", "maxLength", "items", "minItems", "maxItems"}}
        if sensitive:
            public_schema.pop("enum", None)
        result.append({"id": item["id"], "label": str(item.get("label") or item["id"]),
                       "category": str(item.get("category") or "业务配置"), "format": item["format"],
                       "selector": list(selector(item["selector"])), "value_schema": public_schema or {"type": "string"},
                       "value": None if sensitive else private_value, "sensitive": sensitive,
                       "status": status, "editable": not reason and item.get("editable", True) is True,
                       "reason": reason, "layers": layers, "effective_source": origin,
                       "effective_value_status": "hidden" if sensitive else "unknown" if origin_unknown else "resolved" if found else "absent",
                       "write_source": selected, "merge_strategy": item.get("merge_strategy", "first_match"),
                       "scope": str(item.get("scope") or "shared"), "environment": str(item.get("environment") or ""),
                       "effect": str(item.get("effect") or "reload_required"), "effect_status": "not_verified"})
        from .component_runtime_index import index_view
        result[-1]["runtime_index"] = index_view(context, item, None if sensitive else private_value,
            not sensitive and result[-1]["effective_value_status"] == "resolved")
    return result


def _write(path: Path, context: dict[str, Any], proposed: str, *, source_target: bool = False) -> dict[str, Any]:
    original, mode, exists = read_text(path)
    # A managed external checkout may live below the project's ignored .local
    # directory; filesystem ancestry does not make it part of the project Git.
    root = context["roots"]["worktree"] if source_target else context["root"]
    relative = str(path.relative_to(root))
    return {"source_ref": relative, "root_path": str(root), "expected_hash": digest(original),
            "proposed_hash": digest(proposed), "original_text": original,
            "proposed_text": proposed, "mode": mode, "existed": exists}


def plan_component_governance(root: Path | str, key: str, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    context = _component_context(Path(root).expanduser().resolve(strict=True), key)
    projection = context["projection"]
    if not projection.get("editable"):
        raise ValueError("seed_change_project_not_editable")
    if payload.get("revision") != _revision(context):
        raise ValueError("seed_component_revision_conflict")
    if any(d["code"] == "seed_component_descriptor_identity_conflict" for d in context["diagnostics"]):
        raise ValueError("seed_component_identity_conflict")
    action = str(payload.get("action") or "")
    writes: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []
    descriptor = context["descriptor"]
    if action == "configuration.index.repair":
        from .component_runtime_index import plan_index_repair
        return plan_index_repair(context, payload)
    if action in {"configuration.declare", "commands.update"}:
        path = context["descriptor_path"]
        text, _, exists = read_text(path)
        if not exists:
            raise ValueError("seed_component_descriptor_missing")
        _, node = _parse(text)
        if action == "configuration.declare":
            declaration = payload.get("configuration")
            if not isinstance(declaration, dict) or set(declaration) - {"items", "source_write_paths", "observer_app_key", "component_refs"}:
                raise ValueError("seed_configuration_declarations_invalid")
            try:
                original_items = {i["id"]: i for i in _declarations(context, validate_formats=False)}
            except ValueError:
                # An explicit declaration replacement can repair an invalid
                # declaration; the private plan retains its exact original.
                original_items = {}
            if isinstance(declaration.get("items"), list):
                allowed_fields = {"id", "label", "category", "format", "selector", "target", "sources", "value_schema", "write_source", "merge_strategy", "scope", "environment", "effect", "sensitive", "editable", "runtime_index"}
                merged_items = []
                for item in declaration["items"]:
                    if not isinstance(item, dict) or set(item) - allowed_fields:
                        raise ValueError("seed_configuration_declarations_invalid")
                    schema = item.get("value_schema", {})
                    if not isinstance(schema, dict) or set(schema) - {"type", "enum", "minimum", "maximum", "maxLength", "items", "minItems", "maxItems"}:
                        raise ValueError("seed_configuration_value_schema_invalid")
                    for target in item.get("sources") or [item.get("target")]:
                        if not isinstance(target, dict) or set(target) - {"root_ref", "relative_path", "scope"}:
                            raise ValueError("seed_configuration_target_invalid")
                    original = original_items.get(item.get("id"), {})
                    merged = {**original, **item}
                    if item.get("sources"):
                        merged.pop("target", None)
                    elif item.get("target"):
                        merged.pop("sources", None)
                    if "value_schema" in item:
                        merged["value_schema"] = {**{k: v for k, v in _mapping(original.get("value_schema")).items()
                            if k not in {"type", "enum", "minimum", "maximum", "maxLength", "items", "minItems", "maxItems"}}, **schema}
                        if not merged["value_schema"] and "value_schema" not in original:
                            merged.pop("value_schema")
                    merged_items.append(merged)
                declaration = {**declaration, "items": merged_items}
            declaration = {**_mapping(descriptor.get("configuration")), **declaration}
            candidate = {**context, "descriptor": {**descriptor, "configuration": declaration}}
            for item in _declarations(candidate, validate_formats=False):
                if item["format"] not in FORMATS and item != original_items.get(item["id"]):
                    raise ValueError("seed_configuration_format_unsupported")
            for pattern in declaration.get("source_write_paths", []):
                if not isinstance(pattern, str) or ".." in Path(pattern).parts or pattern.startswith(("/", "\\")) or ".git" in pattern:
                    raise ValueError("seed_configuration_source_scope_invalid")
            proposed = _apply_paths(text, node, {"configuration": declaration}, 0)
            changes = [{"field": "configuration", "operation": "declare", "item_count": len(declaration.get("items", [])),
                        "component_refs": declaration.get("component_refs", []),
                        "source_write_paths": declaration.get("source_write_paths", []),
                        "declarations": [{k: item[k] for k in ("id", "format", "selector", "target", "sources", "write_source", "merge_strategy", "environment", "scope") if k in item}
                                         for item in declaration.get("items", [])]}]
        else:
            commands = payload.get("commands")
            if not isinstance(commands, dict) or len(commands) > 30:
                raise ValueError("seed_component_commands_invalid")
            originals = _mapping(descriptor.get("commands"))
            views = {item["key"]: item for item in _commands(context)}
            updates = {}
            removed = set(originals) - set(commands)
            if any(views[k].get("sensitive") for k in removed):
                raise ValueError("seed_component_command_credential_forbidden")
            for command_key, item in commands.items():
                if not KEY.fullmatch(command_key) or not isinstance(item, dict) or set(item) - {"command", "mode", "cwd"}:
                    raise ValueError("seed_component_commands_invalid")
                view = views.get(command_key, {})
                if view and item == {k: view[k] for k in ("command", "mode", "cwd")}:
                    continue  # Preserve raw legacy declarations, including masked commands.
                if view.get("sensitive"):
                    raise ValueError("seed_component_command_credential_forbidden")
                if item.get("mode") not in {"shell", "manual", "external_tool"}:
                    raise ValueError("seed_component_command_mode_invalid")
                command = str(item.get("command") or "")
                if not command or len(command) > 2000 or "\x00" in command:
                    raise ValueError("seed_component_command_invalid")
                if command_has_secret(command):
                    raise ValueError("seed_component_command_credential_forbidden")
                cwd = _mapping(item.get("cwd"))
                if set(cwd) - {"root_ref", "relative_path"}:
                    raise ValueError("seed_component_command_cwd_invalid")
                base = context["roots"].get(str(cwd.get("root_ref") or ""))
                if base is None:
                    raise ValueError("seed_component_command_cwd_invalid")
                relative = str(cwd.get("relative_path") or ".")
                if relative != ".":
                    bounded_path(base, relative)
                updates[command_key] = {**_mapping(originals.get(command_key)), **item}
            command_node = _mapping_value(node, "commands")
            proposed = text
            if not isinstance(command_node, yaml.MappingNode) or command_node.flow_style:
                merged = {k: v for k, v in originals.items() if k not in removed}
                merged.update(updates)
                if updates or removed:
                    proposed = _apply_paths(text, node, {"commands": merged}, 0)
            else:
                # Work on literal command keys (which may contain dots), never
                # dotted paths or a public projection containing masked values.
                for removed_key in sorted(removed):
                    _, current = _parse(proposed)
                    mapping = _mapping_value(current, "commands")
                    entries = mapping.value
                    index = next(i for i, (k, _) in enumerate(entries) if k.value == removed_key)
                    start = proposed.rfind("\n", 0, entries[index][0].start_mark.index) + 1
                    end = entries[index + 1][0].start_mark.index if index + 1 < len(entries) else mapping.end_mark.index
                    end = proposed.rfind("\n", 0, end) + 1 if end < len(proposed) else end
                    if len(entries) == 1:
                        proposed = _apply_paths(proposed, current, {"commands": {}}, 0)
                    else:
                        proposed = proposed[:start] + proposed[end:]
                if updates:
                    _, current = _parse(proposed)
                    mapping = _mapping_value(current, "commands")
                    if mapping.flow_style:
                        proposed = _apply_paths(proposed, current, {"commands": updates}, 0)
                    else:
                        proposed = _apply_fields(proposed, mapping, updates, mapping.start_mark.column)
            if yaml.safe_load(proposed).get("commands") != {**{k: v for k, v in originals.items() if k not in removed}, **updates}:
                raise ValueError("seed_component_commands_invalid")
            changes = [{"field": "commands", "operation": "replace", "commands": commands, "executes_commands": False}]
            if not descriptor.get("engineering_root") and context["provenance"] in {"descriptor.commands.cd_src", "descriptor.env_and_manual_import"}:
                # Editing a legacy command must not silently relocate existing
                # configuration fields. Freeze its previously resolved root.
                engineering_root = {"root_ref": "governance", "relative_path": str(context["roots"]["engineering"].relative_to(context["roots"]["governance"]))}
                _, current = _parse(proposed)
                proposed = _apply_paths(proposed, current, {"engineering_root": engineering_root}, 0)
                changes.append({"field": "engineering_root", "operation": "preserve", "target": engineering_root})
        writes.append(_write(path, context, proposed))
    elif action == "configuration.patch":
        patch = payload.get("values")
        resets = payload.get("reset", [])
        if not isinstance(patch, dict) or not isinstance(resets, list) or not patch and not resets:
            raise ValueError("seed_configuration_patch_required")
        declarations = {item["id"]: item for item in _declarations(context, validate_formats=False)}
        modified: dict[Path, str] = {}
        source_targets: set[Path] = set()
        for field_id in [*patch, *resets]:
            item = declarations.get(field_id)
            if not item or item.get("editable", True) is not True or _is_sensitive(item):
                raise ValueError("seed_configuration_field_readonly")
            if item["format"] not in FORMATS:
                raise ValueError("seed_configuration_format_unsupported")
            remove = field_id in resets
            if remove and field_id in patch:
                raise ValueError("seed_configuration_patch_ambiguous")
            sources = item.get("sources") or [item["target"]]
            target = sources[int(item.get("write_source", 0))]
            path = _target(context, target, writing=True)
            if context["source"].get("mode") == "external_git" and target["root_ref"] in {"source", "engineering"}:
                source_targets.add(path)
            if remove and len(sources) < 2:
                raise ValueError("seed_configuration_reset_requires_inheritance")
            value = patch.get(field_id)
            if not remove:
                validate_value(value, _mapping(item.get("value_schema")))
            text = modified.get(path, read_text(path)[0])
            if len(sources) < 2 and selector(item["selector"]) not in fields(text, item["format"]):
                raise ValueError("seed_configuration_field_missing")
            modified[path] = replace_field(text, item["format"], selector(item["selector"]), value, remove=remove)
            changes.append({"field": field_id, "label": str(item.get("label") or field_id),
                            "target": {k: v for k, v in target.items() if k in {"root_ref", "relative_path", "scope"}}, "operation": "reset" if remove else "set", "value": value,
                            "effect": item.get("effect", "reload_required")})
        writes = [_write(path, context, proposed, source_target=path in source_targets) for path, proposed in modified.items()]
    elif action in {"metadata.update", "runtime.update"}:
        values = payload.get("values")
        runtime = action == "runtime.update"
        allowed = set(catalog()["targets"]["runtime_app"]["fields"]) - {"app_key", "component_ref"} if runtime else {"name", "type", "subproject_ref", "guide"}
        if not isinstance(values, dict) or set(values) - allowed:
            raise ValueError("seed_component_metadata_fields_invalid")
        target_key = str(payload.get("runtime_app_key") or key) if runtime else key
        scope = str(payload.get("scope") or "shared") if runtime else "shared"
        if scope not in {"shared", "local"}:
            raise ValueError("seed_component_scope_invalid")
        if runtime:
            existing = projection["configs"].get(".maw/app-runtime.yaml", {}).get("app_runtime", {}).get("apps", {}).get(target_key)
            if existing and existing.get("component_ref") != key:
                raise ValueError("seed_component_runtime_identity_conflict")
            if not existing:
                if scope != "shared":
                    raise ValueError("seed_component_runtime_shared_declaration_required")
                values = {**values, "app_key": target_key, "component_ref": key, "enabled": values.get("enabled", False)}
            for value in values.values():
                import re
                if re.search(r"://[^/\s]+:[^/\s]+@|(?:token|password|secret)=", str(value), re.I):
                    raise ValueError("seed_component_command_credential_forbidden")
        public, private = plan_change_set(context["root"], {
            "schema": "mawflow.seed_change_set.v2", "base_projection_fingerprint": projection["fingerprint"],
            "base_contract_fingerprint": contract_fingerprint(), "reason": "编辑组件基础信息",
            "operations": [{"op": "runtime.app.upsert" if runtime else "component.update", "key": target_key, "scope": scope, "values": values}],
        })
        private["governance_guard"] = governance_guard(context)
        public.update(component_key=key, action=action, capability="mawflow.component_governance.v1",
                      changes=[{"field": field, "operation": "set", "value": value} for field, value in values.items()])
        public["writes"] = [{"root_ref": "project", **write} for write in public["writes"]]
        return public, private
    else:
        raise ValueError("seed_component_governance_action_invalid")
    writes = [write for write in writes if write["original_text"] != write["proposed_text"]]
    if not writes:
        raise ValueError("seed_change_no_changes")
    now = datetime.now(timezone.utc)
    plan_key = "seedchange-" + secrets.token_hex(12)
    public = {
        "schema": "mawflow.seed_change_plan.v2", "capability": "mawflow.component_governance.v1",
        "status": "previewed", "plan_key": plan_key, "component_key": key, "action": action,
        "risk": "high", "changes": changes, "operations": [{"op": action, "key": key}],
        "writes": [{"source_ref": w["source_ref"], "root_ref": "project" if Path(w["root_path"]) == context["root"] else "worktree",
                    "expected_hash": w["expected_hash"], "proposed_hash": w["proposed_hash"], "existed": w["existed"]} for w in writes],
        "base_projection_fingerprint": projection["fingerprint"], "base_contract_fingerprint": contract_fingerprint(),
        "confirmation_required": "APPLY " + plan_key[-8:].upper(),
        "created_at": now.isoformat(), "expires_at": (now + timedelta(minutes=30)).isoformat(),
        "reason": "编辑组件声明或业务配置", "effect_status": "pending",
        "trust_boundary": {"executes_commands": False, "credential_values_returned": False, "cross_repository_atomic_commit": False},
    }
    guard = governance_guard(context)
    if action == "configuration.patch":
        guard["configuration_field_ids"] = list(dict.fromkeys([*payload["values"], *payload.get("reset", [])]))
    return public, {**public, "private_writes": writes, "governance_guard": guard}

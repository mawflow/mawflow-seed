"""Portable component detail and rooted-source contract consumed by CLI and Host."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
from typing import Any

import yaml

from .compiler import compile_project_definition
from .repository_identity import shared_binding_key
from .catalog import catalog, component_governance_contract
from .components import _validate_external_directory
from .file_transactions import bounded_path, digest, read_text


CAPABILITY = "mawflow.component_governance.v1"
KEY = re.compile(r"^[a-z0-9][a-z0-9._-]{0,159}$")
SENSITIVE = re.compile(r"password|passwd|(?:^|[_\s])pwd|secret|token|credential|private.?key|api.?key|auth.?key|access.?key|connection.?string", re.I)


def _mapping(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _load(path: Path) -> dict[str, Any]:
    try:
        text, _, exists = read_text(path)
        value = yaml.safe_load(text) if exists else {}
        if not isinstance(value, dict):
            raise ValueError("seed_component_descriptor_invalid")
        return value
    except (yaml.YAMLError, UnicodeError, OSError) as exc:
        raise ValueError("seed_component_descriptor_invalid") from exc


def _load_descriptor(path: Path, projection: dict[str, Any]) -> dict[str, Any]:
    # Request-scoped only: collection rows and dependency inspection share the
    # same parsed descriptors, while the next query observes external edits.
    cache = projection.setdefault("_governance_descriptor_cache", {})
    key = str(path)
    if key not in cache:
        try:
            cache[key] = (True, _load(path))
        except ValueError as exc:
            cache[key] = (False, str(exc))
    valid, value = cache[key]
    if not valid:
        raise ValueError(value)
    return value


def _git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                                text=True, timeout=3, check=False,
                                env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"})
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def git_observation(root: Path) -> dict[str, Any]:
    head = _git(root, "rev-parse", "--verify", "HEAD")
    branch = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    dirty = _git(root, "status", "--porcelain", "--untracked-files=normal")
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    return {"head": head, "branch": branch, "status": "unavailable" if not git_dir else
            "detached" if head and not branch else "dirty" if dirty else "clean",
            "changed_files": len(dirty.splitlines()), "worktree_kind": "linked" if (root / ".git").is_file() else "ordinary",
            "checked_at": datetime.now(timezone.utc).isoformat(), "remote_checked": False}


def _inside(root: Path, relative: str) -> Path:
    return root if relative in {"", "."} else bounded_path(root, relative)


def _component_context(root: Path, key: str, projection: dict[str, Any] | None = None, resolution_cache: dict | None = None) -> dict[str, Any]:
    if not KEY.fullmatch(key):
        raise ValueError("seed_component_key_invalid")
    projection = projection or compile_project_definition(root)
    configs = projection.get("configs", {})
    matches = [c for c in configs.get(".maw/components.yaml", {}).get("components", [])
               if isinstance(c, dict) and str(c.get("key") or c.get("app_key")) == key]
    if not matches:
        raise ValueError("seed_component_missing")
    if len(matches) != 1:
        raise ValueError("seed_component_identity_conflict")
    component = matches[0]
    relative = str(component.get("path") or "")
    governance = bounded_path(root, relative)
    descriptor_path = governance / ".maw.component.yaml"
    roots: dict[str, Path] = {"project": root, "governance": governance}
    diagnostics: list[dict[str, str]] = []
    branch_roles = _mapping(_mapping(_mapping(configs.get(".maw/project-lifecycle.yaml")).get("project_lifecycle")).get("git")).get("branch_roles", {})
    if isinstance(branch_roles, dict) and branch_roles.get("development_integration") and branch_roles.get("development_integration") == branch_roles.get("formal_release"):
        diagnostics.append({"code": "seed_component_branch_roles_overlap", "field": "project_git_policy"})
    try:
        descriptor = _load_descriptor(descriptor_path, projection) if descriptor_path.exists() else {}
    except ValueError as exc:
        descriptor = {}
        diagnostics.append({"code": str(exc), "field": "descriptor"})
    descriptor_identity = _mapping(descriptor.get("component"))
    for field in ("key", "app_key"):
        if descriptor_identity.get(field) and descriptor_identity[field] != component.get(field, key):
            diagnostics.append({"code": "seed_component_descriptor_identity_conflict", "field": field})
    if descriptor_identity.get("type") and descriptor_identity["type"] != component.get("type"):
        diagnostics.append({"code": "seed_component_descriptor_type_difference", "field": "type"})
    if not descriptor and not any(item["field"] == "descriptor" for item in diagnostics):
        diagnostics.append({"code": "seed_component_descriptor_missing", "field": "descriptor"})
    source = _mapping(component.get("source"))
    source_mode = str(source.get("mode") or "embedded")
    repository_ref = str(source.get("repository_ref") or "")
    registered = _mapping(configs.get(".maw/code-sources.yaml", {}).get("code_sources", {}).get(repository_ref))
    binding = (_mapping(configs.get(".maw/code-source-bindings.yaml", {}).get("code_source_bindings", {}).get(repository_ref))
               if shared_binding_key(source) else _mapping(configs.get(".maw/component-sources.yaml", {}).get("component_sources", {}).get(key)))
    status, provenance = "embedded", "component.path"
    try:
        if source_mode == "external_git":
            if repository_ref and not registered:
                raise ValueError("seed_component_source_registry_entry_missing")
            if not binding.get("directory_path"):
                raise ValueError("seed_component_source_unbound")
            raw_directory = Path(str(binding["directory_path"])).expanduser().absolute()
            if any(p.is_symlink() for p in (raw_directory, *raw_directory.parents)):
                raise ValueError("seed_change_symlink_forbidden")
            cache_key = (str(raw_directory), str(registered.get("repository_url") or source.get("repository_url") or ""), str(source.get("branch_ref") or ""))
            cache = resolution_cache if resolution_cache is not None else {}
            if cache_key not in cache:
                directory, _ = _validate_external_directory(str(raw_directory), repository_url=cache_key[1], branch_ref=cache_key[2], repository_subpath="", project_root=root)
                cache[cache_key] = directory
            directory = cache[cache_key]
            from .repository_identity import repository_identity
            if binding.get("bound_repository_identity") != repository_identity(cache_key[1]):
                diagnostics.append({"code": "seed_component_binding_identity_legacy", "field": "binding"})
            roots["worktree"] = directory
            roots["engineering"] = _inside(directory, str(source.get("repository_subpath") or ""))
            if not roots["engineering"].is_dir():
                raise ValueError("seed_component_source_subpath_missing")
            roots["source"] = _inside(roots["engineering"], str(component.get("source_root") or ""))
            status, provenance = "bound", "source.repository_subpath"
        elif source_mode == "embedded":
            roots["worktree"] = root
            explicit = str(component.get("source_root") or "")
            business_root = str(component.get("business_config_root") or "")
            apps = configs.get(".maw/app-runtime.yaml", {}).get("app_runtime", {}).get("apps", {})
            hints = {str(a.get("code_path") or "") for a in apps.values() if isinstance(a, dict) and a.get("component_ref") == key}
            hints.discard("")
            hints.discard(relative)
            if explicit:
                # Both historical project-relative and component-relative roots
                # exist. A prefix match is an explicit base, not an exists guess.
                roots["engineering"] = bounded_path(root, explicit) if explicit.startswith(relative + "/") else _inside(governance, explicit)
                provenance = "component.source_root"
                roots["engineering"].relative_to(governance)
                if business_root and business_root != relative and bounded_path(root, business_root) != roots["engineering"]:
                    raise ValueError("seed_component_path_ambiguous")
            elif business_root and business_root != relative:
                roots["engineering"] = bounded_path(root, business_root)
                roots["engineering"].relative_to(governance)
                provenance = "component.business_config_root"
            elif len(hints) == 1:
                roots["engineering"] = bounded_path(root, next(iter(hints)))
                roots["engineering"].relative_to(governance)
                provenance = "runtime.code_path"
            elif len(hints) > 1:
                raise ValueError("seed_component_path_ambiguous")
            elif any(re.match(r"^\s*cd\s+src\s*&&", c if isinstance(c, str) else str(_mapping(c).get("command") or ""))
                     and (isinstance(c, str) or _mapping(_mapping(c).get("cwd")).get("root_ref", "governance") == "governance"
                          and _mapping(_mapping(c).get("cwd")).get("relative_path", ".") == ".")
                     for c in _mapping(descriptor.get("commands")).values()):
                roots["engineering"] = bounded_path(governance, "src")
                provenance = "descriptor.commands.cd_src"
            elif str(_mapping(descriptor.get("env")).get("local_file") or "").startswith("src/") and any(
                (command if isinstance(command, str) else str(_mapping(command).get("command") or "")).startswith("HBuilderX")
                and relative + "/src" in (command if isinstance(command, str) else str(_mapping(command).get("command") or ""))
                for command in _mapping(descriptor.get("commands")).values()
            ):
                roots["engineering"] = bounded_path(governance, "src")
                provenance = "descriptor.env_and_manual_import"
            else:
                roots["engineering"] = governance
            roots["source"] = roots["engineering"]
        else:
            raise ValueError("seed_component_source_mode_invalid")
        explicit_root = _mapping(descriptor.get("engineering_root"))
        if explicit_root:
            base = str(explicit_root.get("root_ref") or "")
            if base not in {"project", "governance", "worktree"} or base not in roots:
                raise ValueError("seed_component_path_base_invalid")
            roots["engineering"] = _inside(roots[base], str(explicit_root.get("relative_path") or "."))
            if source_mode == "external_git":
                roots["engineering"].relative_to(roots["worktree"])
            else:
                roots["engineering"].relative_to(governance)
            roots["source"] = roots["engineering"]
            provenance = "descriptor.engineering_root"
    except (ValueError, OSError) as exc:
        code = str(exc) if str(exc).startswith("seed_") else "seed_component_path_invalid"
        status = "unbound" if code.endswith("unbound") else "invalid"
        diagnostics.append({"code": code, "field": "source"})
        roots.pop("engineering", None)
        roots.pop("source", None)
    if roots.get("engineering") and not roots["engineering"].is_dir():
        diagnostics.append({"code": "seed_component_engineering_directory_missing", "field": "engineering_root"})
        status = "missing"
    return {"root": root, "projection": projection, "component": component,
            "descriptor": descriptor, "descriptor_path": descriptor_path,
            "roots": roots, "source": source, "registered_source": registered,
            "binding": binding, "binding_status": status, "provenance": provenance,
            "diagnostics": diagnostics}


def resolve_component_uri(root: Path | str, uri: str) -> Path:
    match = re.fullmatch(r"mawsource://component/([a-z0-9][a-z0-9._-]{0,159})(?:/(.*))?", uri)
    if not match:
        raise ValueError("seed_component_source_uri_invalid")
    context = _component_context(Path(root).resolve(strict=True), match[1])
    source = context["roots"].get("source")
    if source is None:
        if context["source"].get("branch_ref"):
            for detail in context["diagnostics"]:
                if detail["field"] == "source":
                    raise ValueError(detail["code"])
        raise ValueError("seed_component_source_unbound")
    return _inside(source, match[2] or ".")


def _commands(context: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for key, raw in _mapping(context["descriptor"].get("commands")).items():
        item = _mapping(raw)
        command = raw if isinstance(raw, str) else str(item.get("command") or "")
        method = str(item.get("mode") or ("manual" if command.startswith("HBuilderX") else "shell"))
        cwd = _mapping(item.get("cwd"))
        provenance = "declared"
        if not cwd:
            provenance = "legacy_command"
            if re.match(r"^\s*cd\s+src\s*&&", command):
                cwd = {"root_ref": "governance", "relative_path": "."}
            elif "ops/" in command:
                cwd = {"root_ref": "project", "relative_path": "."}
            elif method == "manual":
                cwd = {"root_ref": "engineering", "relative_path": "."}
        sensitive = command_has_secret(command)
        result.append({"key": str(key), "command": "[敏感命令已隐藏]" if sensitive else command[:2000],
                       "mode": method, "cwd": cwd, "provenance": provenance, "sensitive": sensitive,
                       "executable": False, "reason": "独立执行入口验证后运行" if cwd else "请先声明工作目录"})
    return result


def command_has_secret(command: str) -> bool:
    if re.search(r"://[^/\s]+:[^/\s]+@|sk-[\w-]{12,}", command):
        return True
    for match in re.finditer(r"(?i)[\w-]*(?:password|passwd|secret|token|api[_-]?key|auth[_-]?key|access[_-]?key|credential)[\w-]*\s*(?:[:=]\s*|\s+)([^\s]+)", command):
        literal = match[1].lstrip("\"'")
        if literal and not literal.startswith(("$", "<", "mawlocal://", "mawcredential://")):
            return True
    return False


def component_references(context: dict[str, Any]) -> list[dict[str, Any]]:
    key = str(context["component"]["key"])
    configs = context["projection"].get("configs", {})
    result: list[dict[str, Any]] = []
    for owner, dependency in _configuration_dependencies(context).items():
        if owner == key:
            continue
        if dependency["status"] != "known" or key in dependency["component_refs"]:
            result.append({"kind": "configuration", "key": owner, "component_key": owner,
                "blocking": True, "source_ref": dependency["source_ref"],
                "action": "先修复依赖组件描述符" if dependency["status"] != "known" else "先在依赖组件的配置声明中解除引用"})
    for item in configs.get(".maw/modules.yaml", {}).get("modules", []):
        if isinstance(item, dict) and key in item.get("component_refs", []):
            result.append({"kind": "module", "key": str(item.get("key") or ""), "blocking": True,
                           "source_ref": ".maw/modules.yaml", "action": "先调整模块组件引用"})
    apps = configs.get(".maw/app-runtime.yaml", {}).get("app_runtime", {}).get("apps", {})
    for app_key, app in apps.items():
        if isinstance(app, dict) and app.get("component_ref") == key:
            result.append({"kind": "runtime", "key": app_key, "blocking": False,
                           "source_ref": ".maw/app-runtime.yaml", "action": "移除计划联动运行声明"})
    # Known reference fields only: app_key in a release target is a separate
    # identity and must not be rewritten by matching arbitrary text.
    def visit(value: object, trail: str, filename: str) -> None:
        if isinstance(value, dict):
            for field, child in value.items():
                location = f"{trail}.{field}" if trail else str(field)
                if field in {"component_ref", "component_refs", "default_release_components"}:
                    refs = child if isinstance(child, list) else str(child).split(",")
                    if key in [str(r).strip() for r in refs]:
                        result.append({"kind": "reference", "key": location, "blocking": True,
                                       "source_ref": filename, "action": "先在所属领域处理引用"})
                elif field in {"components", "component_mirrors"} and isinstance(child, dict) and key in child:
                    result.append({"kind": "repository", "key": location + "." + key, "blocking": True,
                                   "source_ref": filename, "action": "先处理组件仓库映射"})
                visit(child, location, filename)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{trail}[{index}]", filename)
    for filename, value in _reference_documents(context).items():
        visit(value, "", filename)
    repository_ref = context["source"].get("repository_ref")
    if repository_ref:
        result.append({"kind": "code_source", "key": repository_ref, "blocking": False,
            "source_ref": ".maw/code-sources.yaml", "action": "保留共享来源和其他组件"})
    return result


def _configuration_dependencies(context: dict[str, Any]) -> dict[str, Any]:
    """Only registered governance descriptors; never scan application files."""
    projection = context["projection"]
    cache_key = "_governance_configuration_dependencies"
    if cache_key in projection:
        return projection[cache_key]
    result = {}
    for component in projection.get("configs", {}).get(".maw/components.yaml", {}).get("components", []):
        if not isinstance(component, dict):
            continue
        owner = str(component.get("key") or component.get("app_key") or "")
        relative = str(Path(str(component.get("path") or "")) / ".maw.component.yaml")
        safe_reference = relative if not Path(relative).is_absolute() and ".." not in Path(relative).parts and "\\" not in relative else "component-descriptor-unavailable"
        refs, status = [], "unknown"
        try:
            descriptor = _load_descriptor(bounded_path(context["root"], relative), projection)
            refs = _mapping(descriptor.get("configuration")).get("component_refs", [])
            if not isinstance(refs, list) or len(refs) > 200 or any(not isinstance(ref, str) or not KEY.fullmatch(ref) for ref in refs):
                raise ValueError("seed_configuration_component_refs_invalid")
            status = "known"
        except (ValueError, OSError):
            refs = []
        result[owner] = {"source_ref": safe_reference, "component_refs": refs, "status": status}
    projection[cache_key] = result
    return result


def _reference_documents(context: dict[str, Any]) -> dict[str, Any]:
    projection = context["projection"]
    if "_governance_reference_documents" in projection:
        return projection["_governance_reference_documents"]
    result = {}
    for stem in ("deployments", "releases", "repositories", "environments", "app-runtime"):
        paths = set((context["root"] / ".maw").glob(stem + "*.yaml"))
        paths.update((context["root"] / ".maw" / (stem + ".d")).glob("*.yaml"))
        for path in sorted(paths):
            relative = str(path.relative_to(context["root"]))
            if path.name.endswith(".local.yaml") or relative == ".maw/app-runtime.yaml":
                continue
            bounded_path(context["root"], relative)
            result[relative] = _load(path)
    projection["_governance_reference_documents"] = result
    return result


def _revision(context: dict[str, Any]) -> str:
    descriptor = context["descriptor_path"]
    try:
        descriptor_hash = digest(read_text(descriptor)[0])
    except (ValueError, OSError, UnicodeError):
        descriptor_hash = "unavailable"
    return digest(json.dumps({"projection": context["projection"]["fingerprint"],
                              "descriptor": descriptor_hash,
                              "reference_documents": _reference_documents(context),
                              "configuration_dependencies": _configuration_dependencies(context),
                              "roots": {k: str(v) for k, v in context["roots"].items()},
                              "binding": context["binding"]}, sort_keys=True))


def governance_guard(context: dict[str, Any]) -> dict[str, Any]:
    roots = context["roots"]
    expected_branch = context["source"].get("branch_ref") if context["binding_status"] == "bound" else ""
    return {"component_key": context["component"]["key"], "revision": _revision(context),
            "expected_branch_ref": expected_branch,
            "worktree_heads": {str(path): _git(path, "rev-parse", "--verify", "HEAD")
                               for path in {context["root"], roots.get("worktree", context["root"])}}}


def verify_governance_guard(root: Path, guard: dict[str, Any]) -> None:
    context = _component_context(root, str(guard["component_key"]))
    if guard.get("expected_branch_ref") and (
            context["source"].get("branch_ref") != guard["expected_branch_ref"] or context["binding_status"] != "bound"):
        raise ValueError("seed_component_source_branch_mismatch")
    if _revision(context) != guard["revision"]:
        raise ValueError("seed_component_revision_conflict")
    if guard.get("binding_candidate"):
        candidate = guard["binding_candidate"]
        worktree, _ = _validate_external_directory(candidate["directory_path"], repository_url=candidate["repository_url"],
            repository_subpath=candidate.get("repository_subpath", ""), branch_ref=candidate.get("branch_ref", ""), project_root=root)
        if _git(worktree, "rev-parse", "--verify", "HEAD") != candidate["head"]:
            raise ValueError("seed_component_worktree_conflict")
    if guard.get("configuration_field_ids"):
        from .component_configuration import _declarations, _target, _is_sensitive
        items = {item["id"]: item for item in _declarations(context, validate_formats=False)}
        for key in guard["configuration_field_ids"]:
            item = items.get(key)
            if not item or _is_sensitive(item) or item.get("editable", True) is not True:
                raise ValueError("seed_configuration_field_readonly")
            sources = item.get("sources") or [item["target"]]
            _target(context, sources[int(item.get("write_source", 0))], writing=True)
    for entry in guard.get("configuration_read_guards", []):
        from .component_configuration import _target
        if digest(read_text(_target(context, entry["target"]))[0]) != entry["hash"]:
            raise ValueError("seed_change_config_conflict")
    for path, head in guard.get("worktree_heads", {}).items():
        if _git(Path(path), "rev-parse", "--verify", "HEAD") != head:
            raise ValueError("seed_component_worktree_conflict")


def _detail(context: dict[str, Any], git_cache: dict[str, dict[str, Any]], *, include_configuration: bool) -> dict[str, Any]:
    component = context["component"]
    key = str(component["key"])
    root = context["root"]
    roots = context["roots"]
    worktree = roots.get("worktree")
    observation = {"status": "unavailable", "remote_checked": False}
    if worktree:
        observation = git_cache.setdefault(str(worktree), {})
        if not observation:
            observation.update(git_observation(worktree))
    editable = bool(context["projection"].get("editable"))
    blocking_diagnostic = next((d for d in context["diagnostics"] if d["code"] in {
        "seed_component_descriptor_identity_conflict", "seed_component_descriptor_invalid", "seed_change_symlink_forbidden"}), None)
    writable = editable and blocking_diagnostic is None
    reason = "seed_change_project_not_editable" if not editable else blocking_diagnostic["code"] if blocking_diagnostic else ""
    references = component_references(context)
    paths: dict[str, Any] = {"governance": {"root_ref": "project", "relative_path": component.get("path", "")}}
    for name in ("engineering", "source"):
        if name in roots:
            base = roots.get("worktree", root)
            paths[name] = {"root_ref": "worktree" if context["source"].get("mode") == "external_git" else "project",
                           "relative_path": str(roots[name].relative_to(base)) or ".", "provenance": context["provenance"]}
    source = context["source"]
    profile_ref = str(context["binding"].get("git_access_profile_ref") or "")
    if not re.fullmatch(r"mawgit://(?:local|system|profile)/[A-Za-z0-9._/-]{1,180}", profile_ref):
        profile_ref = ""
    record: dict[str, Any] = {
        "schema": CAPABILITY, "key": key, "app_key": str(component.get("app_key") or key),
        "name": str(component.get("name") or key), "type": str(component.get("type") or "custom"),
        "declared_state": "enabled" if component.get("enabled") is True else "optional" if component.get("enabled") == "optional" else "disabled",
        "subproject_ref": str(component.get("subproject_ref") or "default"),
        "revision": _revision(context), "paths": paths, "binding_status": context["binding_status"],
        "source": {"mode": str(source.get("mode") or "embedded"), "ref": str(source.get("ref") or ""),
                   "repository_ref": str(source.get("repository_ref") or ""),
                   "repository_subpath": str(source.get("repository_subpath") or ""),
                   "default_branch": str(context["registered_source"].get("default_branch") or source.get("default_branch") or ""),
                   "branch_ref": source.get("branch_ref", ""),
                   "source_head_sha": observation.get("head", "") if source.get("branch_ref") and context["binding_status"] == "bound" else "",
                   "binding_model": "code_source" if shared_binding_key(source) else "component",
                   "git_access_profile_ref": profile_ref,
                   "profile_bound": bool(context["binding"].get("git_access_profile_ref"))},
        "git": observation, "runtime": {"status": "unknown", "verified": False},
        "commands": _commands(context), "references": references, "diagnostics": context["diagnostics"],
        "capabilities": {op: {"supported": True, "allowed": writable, "reason": reason}
                         for op in ("metadata.edit", "state.change", "configuration.declare", "commands.edit")},
        "seed": {"editable": editable, "migration_required": bool(context["projection"].get("migration_required"))},
    }
    policy = _mapping(_mapping(_mapping(context["projection"].get("configs", {}).get(".maw/project-lifecycle.yaml")).get("project_lifecycle")).get("git"))
    record["project_git_policy"] = {key: str(_mapping(policy.get("branch_roles")).get(key) or "")
                                    for key in ("development_integration", "formal_release")}
    blockers = [r for r in references if r["blocking"]]
    if record["declared_state"] != "enabled" and context["binding_status"] not in {"bound", "embedded"}:
        record["capabilities"]["state.change"] = {"supported": True, "allowed": False,
            "reason": reason or "seed_component_enable_source_not_ready"}
    record["capabilities"]["component.remove"] = {"supported": True, "allowed": writable and not blockers,
                                                   "reason": reason or ("请先处理组件引用" if blockers else "")}
    if include_configuration:
        record["contract"] = component_governance_contract()
        runtime_fields = catalog()["targets"]["runtime_app"]["fields"]
        apps = context["projection"]["configs"].get(".maw/app-runtime.yaml", {}).get("app_runtime", {}).get("apps", {})
        record["runtime_apps"] = [{"key": app_key, "values": {field: value for field, value in app.items()
            if field in runtime_fields and not re.search(r"://[^/\s]+:[^/\s]+@|(?:token|password|secret)=", str(value), re.I)}}
            for app_key, app in apps.items() if isinstance(app, dict) and app.get("component_ref") == key]
        record["runtime_fields"] = runtime_fields
        from .component_configuration import configuration_items, _declarations
        record["configuration"] = configuration_items(context)
        try:
            declared = _declarations(context, validate_formats=False)
            allowed_fields = {"id", "label", "category", "format", "selector", "target", "sources", "value_schema", "write_source", "merge_strategy", "scope", "environment", "effect", "sensitive", "editable", "runtime_index"}
            public_items = [{k: v for k, v in item.items() if k in allowed_fields} for item in declared]
            for item in public_items:
                if item.get("target"):
                    item["target"] = {k: v for k, v in item["target"].items() if k in {"root_ref", "relative_path", "scope"}}
                if item.get("sources"):
                    item["sources"] = [{k: v for k, v in target.items() if k in {"root_ref", "relative_path", "scope"}} for target in item["sources"]]
                schema = _mapping(item.get("value_schema"))
                item["value_schema"] = {k: v for k, v in schema.items() if k in {"type", "enum", "minimum", "maximum", "maxLength", "items", "minItems", "maxItems"}}
                from .component_configuration import _is_sensitive
                if _is_sensitive(item):
                    item["value_schema"].pop("enum", None)
            record["configuration_declaration"] = {"items": public_items, "component_refs": _mapping(context["descriptor"].get("configuration")).get("component_refs", []), "observer_app_key": _mapping(context["descriptor"].get("configuration")).get("observer_app_key", ""), "source_write_paths":
                _mapping(context["descriptor"].get("configuration")).get("source_write_paths", [])}
        except ValueError:
            record["configuration_declaration"] = {"items": [], "source_write_paths": []}
    return record


def inspect_component_governance(root: Path | str, key: str | None = None, *, include_configuration: bool = True) -> dict[str, Any]:
    project_root = Path(root).expanduser().resolve(strict=True)
    projection = compile_project_definition(project_root)
    keys = [str(c.get("key") or c.get("app_key")) for c in projection.get("configs", {}).get(".maw/components.yaml", {}).get("components", []) if isinstance(c, dict)]
    git_cache: dict[str, dict[str, Any]] = {}
    resolution_cache: dict = {}
    if key is not None:
        return _detail(_component_context(project_root, key, projection), git_cache, include_configuration=include_configuration)
    records = []
    for component_key in keys:
        try:
            records.append(_detail(_component_context(project_root, component_key, projection, resolution_cache), git_cache, include_configuration=False))
        except ValueError as exc:
            records.append({"key": component_key, "name": component_key, "diagnostics": [{"code": str(exc)}], "capabilities": {}})
    return {"schema": CAPABILITY, "project_key": projection.get("project", {}).get("key", ""),
            "components": records, "count": len(records), "editable": bool(projection.get("editable")),
            "component_types": catalog()["targets"]["component"]["fields"]["type"]["options"],
            "contract": component_governance_contract(),
            "code_sources": [{"key": source_key, "name": item.get("name") or source_key}
                for source_key, item in projection["configs"].get(".maw/code-sources.yaml", {}).get("code_sources", {}).items()]}

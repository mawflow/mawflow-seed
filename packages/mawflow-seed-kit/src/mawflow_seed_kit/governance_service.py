"""Portable component operations and private plan storage shared by CLI and Host."""
from __future__ import annotations

import json
import fnmatch
import os
from pathlib import Path
import re
from typing import Any

from .changes import apply_change_plan, _require_ignored
from .components import (apply_component_plan, plan_component_init, plan_component_remove,
                         plan_component_source_binding, plan_component_source_unbind, plan_component_state)
from .component_configuration import plan_component_governance
from .component_governance import (_component_context, _revision, component_references,
                                   governance_guard, inspect_component_governance)
from .file_transactions import atomic_write, bounded_path, read_text, recover_file_transaction, public_transaction_file
from .repository_identity import shared_binding_key
from .project_topology import plan_code_source_binding, plan_code_source_unbind, plan_source_registry_consolidation


def plan_governance_operation(root: Path, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    action = str(payload.get("action") or "")
    key = str(payload.get("key") or "")
    if action in {"source.clone", "source.refresh"}:
        from .component_network import plan_network
        return plan_network(root, payload)
    if action == "component.create":
        public, private = plan_component_init(
            root, key=key, component_type=str(payload.get("type") or "custom"),
            name=str(payload.get("name") or key), path=payload.get("path"),
            subproject_ref=str(payload.get("subproject_ref") or "default"),
            source_mode=str(payload.get("source_mode") or "embedded"),
            repository_ref=str(payload.get("repository_ref") or ""),
            repository_url=str(payload.get("repository_url") or ""),
            repository_subpath=str(payload.get("repository_subpath") or ""),
            default_branch=str(payload.get("default_branch") or ""),
            branch_ref=payload.get("branch_ref", ""),
            source_root=str(payload.get("source_root") or ""), adopt=payload.get("adopt") is True, enabled=False)
    else:
        context = _component_context(root, key)
        if not context["projection"].get("editable"):
            raise ValueError("seed_change_project_not_editable")
        if any(d["field"] == "descriptor" and d["code"] != "seed_component_descriptor_missing" for d in context["diagnostics"]):
            raise ValueError("seed_component_descriptor_invalid")
        if payload.get("revision") != _revision(context):
            raise ValueError("seed_component_revision_conflict")
        if action in {"component.enable", "component.disable"}:
            if action == "component.enable" and context["binding_status"] not in {"bound", "embedded"}:
                raise ValueError("seed_component_enable_source_not_ready")
            public, private = plan_component_state(root, key=key, enabled=action == "component.enable")
        elif action == "component.remove":
            if any(r["blocking"] for r in component_references(context)):
                raise ValueError("seed_component_references_block_removal")
            public, private = plan_component_remove(root, key=key)
        elif action == "source.bind":
            repository_ref = shared_binding_key(context["source"])
            planner = plan_code_source_binding if repository_ref else plan_component_source_binding
            public, private = planner(
                root, key=repository_ref or key, directory_path=str(payload.get("directory_path") or ""),
                git_access_profile_ref=str(payload.get("git_access_profile_ref") or ""))
        elif action == "source.unbind":
            repository_ref = shared_binding_key(context["source"])
            planner = plan_code_source_unbind if repository_ref else plan_component_source_unbind
            public, private = planner(root, key=repository_ref or key)
        elif action == "source.consolidate":
            public, private = plan_source_registry_consolidation(root)
        else:
            return plan_component_governance(root, key, payload)
        guard = governance_guard(context)
        if action == "source.bind":
            from .component_governance import _git
            candidate = Path(str(payload.get("directory_path") or "")).expanduser().resolve(strict=True)
            guard["binding_candidate"] = {"directory_path": str(candidate),
                "repository_url": context["registered_source"].get("repository_url") or context["source"].get("repository_url"),
                "repository_subpath": context["source"].get("repository_subpath", ""),
                "branch_ref": context["source"].get("branch_ref", ""),
                "head": _git(candidate, "rev-parse", "--verify", "HEAD")}
        private.get("seed_change_plan", private)["governance_guard"] = guard
    # Legacy lifecycle plans may contain resolved local paths. Public operation
    # previews expose only the affected identities and rooted file names.
    public = {k: v for k, v in public.items() if k in {
        "schema", "plan_key", "status", "confirmation_required", "expires_at", "created_at", "action", "key"}}
    private_change = private.get("seed_change_plan", private)
    public.update(capability="mawflow.component_governance.v1", component_key=key, action=action,
                  risk="high" if action.startswith("source.") or action == "component.remove" else "medium",
                  changes=[{"operation": action, "component_key": key}],
                  writes=[{"source_ref": w["source_ref"], "root_ref": "project", "existed": w["existed"]}
                          for w in [*private_change.get("private_writes", []), *private.get("private_file_writes", [])]],
                  effect_status="not_verified", source_files_deleted=False)
    if action in {"source.bind", "source.unbind"}:
        repository_ref = shared_binding_key(context["source"])
        public["affected_components"] = [c["key"] for c in context["projection"]["configs"][".maw/components.yaml"]["components"]
            if c.get("key") == key or repository_ref and shared_binding_key(c.get("source") or {}) == repository_ref]
    if action == "source.consolidate":
        public["affected_components"] = [c["key"] for c in context["projection"]["configs"][".maw/components.yaml"]["components"]
            if (c.get("source") or {}).get("mode") == "external_git"]
    return public, private


class ComponentGovernanceService:
    def __init__(self, root: Path | str, *, store_root: Path | str | None = None, visible_projects=None):
        self.root = Path(root).expanduser().resolve(strict=True)
        self.visible_projects = visible_projects
        self.store = Path(store_root).expanduser().absolute() if store_root else self.root / ".local/component-governance"
        if store_root is None:
            # Seed intentionally unignores directories to distribute examples;
            # verify the private file boundary, not the directory placeholder.
            _require_ignored(self.root, ".local/component-governance/private-plan.json")
        if any(p.is_symlink() for p in (self.store, *self.store.parents)):
            raise ValueError("seed_change_symlink_forbidden")

    def inspect(self, key: str | None = None) -> dict[str, Any]:
        result = inspect_component_governance(self.root, key)
        if key:
            result["operations"] = self.history(key)
            result["worktree_references"] = self.worktree_references(key)
        return result

    def worktree_references(self, key, candidate=None):
        from .component_worktree_references import visible_worktree_references
        projects = self.visible_projects() if self.visible_projects else []
        result = visible_worktree_references(self.root, key, projects, candidate)
        result["scope"] = "registered_local_projects" if self.visible_projects else "current_project"
        return result

    def _verify_worktree_references(self, record):
        expected = record.get("worktree_reference_guard")
        if expected is None:
            return
        current = self.worktree_references(record["public"]["component_key"], record.get("worktree_candidate"))
        if current["status"] != "complete":
            raise ValueError("seed_component_reference_scan_incomplete")
        if current["fingerprint"] != expected:
            raise ValueError("seed_component_worktree_references_changed")

    def history(self, component_key: str) -> list[dict[str, Any]]:
        if not self.store.is_dir():
            return []
        result = []
        for path in sorted(self.store.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                record = self._read(path.stem)
                public = record["public"]
                if public.get("component_key") != component_key:
                    continue
                result.append({"plan_key": path.stem, "action": public.get("action"),
                    "created_at": public.get("created_at"), **self.operation(path.stem)})
            except (ValueError, OSError, KeyError):
                continue
            if len(result) == 30:
                break
        return result

    def _plan_path(self, key: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", key):
            raise ValueError("seed_change_plan_invalid")
        self.store.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.store, 0o700)
        path = bounded_path(self.store, key + ".json")
        if path.is_relative_to(self.root):
            _require_ignored(self.root, str(path.relative_to(self.root)))
        return path

    def preview(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("module_key") and payload.get("action") in {"source.clone", "source.refresh", "source.consolidate", "source.bind", "source.unbind", "component.create"}:
            raise ValueError("seed_component_module_scope_forbidden")
        public, private = plan_governance_operation(self.root, payload)
        module_key = str(payload.get("module_key") or "")
        if module_key:
            context = _component_context(self.root, str(payload.get("key") or ""))
            modules = context["projection"]["configs"][".maw/modules.yaml"]["modules"]
            module = next((m for m in modules if m.get("key") == module_key), None)
            if not module or payload.get("key") not in module.get("component_refs", []):
                raise ValueError("seed_component_module_scope_forbidden")
            scope_paths = [p for field in ("owned_paths", "frontend_paths", "backend_paths", "config_paths", "test_paths")
                for p in module.get(field, []) if isinstance(p, str)]
            forbidden = module.get("forbidden_paths", [])
            def matches(path, pattern):
                return path == pattern or path.startswith(pattern.rstrip("/") + "/") or fnmatch.fnmatchcase(path, pattern)
            change = private.get("seed_change_plan", private)
            for write in [*change.get("private_writes", []), *private.get("private_file_writes", [])]:
                write_root = Path(write.get("root_path") or self.root)
                path = write_root / write["source_ref"]
                if write_root == self.root:
                    logical = str(path.relative_to(self.root))
                else:
                    source = context["roots"].get("source")
                    if source is None or not path.is_relative_to(source):
                        raise ValueError("seed_component_module_scope_forbidden")
                    logical = "mawsource://component/" + str(payload["key"]) + "/" + str(path.relative_to(source))
                if not any(matches(logical, p) for p in scope_paths) or any(matches(logical, p) for p in forbidden):
                    raise ValueError("seed_component_module_scope_forbidden")
            change["governance_guard"]["module_key"] = module_key
            public["module_key"] = module_key
        record = {"root": str(self.root), "public": public, "private": private}
        if payload.get("action") in {"source.bind", "source.unbind", "source.refresh", "component.remove", "configuration.patch", "configuration.index.repair"}:
            candidate = payload.get("directory_path") if payload.get("action") == "source.bind" else None
            references = self.worktree_references(str(payload["key"]), candidate)
            if references["status"] != "complete":
                raise ValueError("seed_component_reference_scan_incomplete")
            public["worktree_references"] = references
            record["worktree_reference_guard"] = references["fingerprint"]
            record["worktree_candidate"] = candidate
        atomic_write(self._plan_path(public["plan_key"]), json.dumps(record, ensure_ascii=False), 0o600)
        return public

    def _read(self, key: str) -> dict[str, Any]:
        text, _, exists = read_text(self._plan_path(key))
        if not exists:
            raise ValueError("seed_change_plan_not_found")
        record = json.loads(text)
        if not isinstance(record, dict) or record.get("root") != str(self.root):
            raise ValueError("seed_change_project_conflict")
        return record

    def confirm(self, key: str, confirmation: str, *, network_executor=None) -> dict[str, Any]:
        record = self._read(key)
        plan = record["private"]
        if self.operation(key)["status"] != "applied":
            self._verify_worktree_references(record)
        if "network_operation" in plan:
            from .component_network import confirm_network
            return confirm_network(self, key, confirmation, network_executor)
        apply = apply_component_plan if "seed_change_plan" in plan else apply_change_plan
        journal = self.store / "transactions" / plan.get("seed_change_plan", plan)["plan_key"] / "transaction.json"
        if journal.is_relative_to(self.root):
            _require_ignored(self.root, str(journal.relative_to(self.root)))
        result = apply(self.root, plan, confirmation, backup_root=self.store / "transactions")
        change = result.get("change", result)
        # Projection contains device-private config. Read models are the only
        # public data surface, including when apply is retried after a timeout.
        return {"status": result["status"], "plan_key": key, "component_key": record["public"].get("component_key"),
                "change_key": change.get("change_key"), "record_ref": change.get("record_ref"),
                "audit_status": change.get("audit_status", "recorded"),
                "effect_status": "persisted" if record["public"].get("action") == "configuration.patch" else "not_verified"}

    def observe(self, key: str) -> dict[str, Any]:
        from .component_effects import observe_effect
        return observe_effect(self, key)

    def cancel(self, key: str) -> dict[str, Any]:
        from .component_network import cancel_network
        return cancel_network(self, key)

    def operation(self, key: str, *, recover: bool = False) -> dict[str, Any]:
        record = self._read(key)
        private = record["private"]
        if "network_operation" in private:
            status = record.get("network_status", "previewed")
            if bounded_path(self.store, key + ".cancel").exists():
                status = {"running": "cancel_requested", "previewed": "cancelled"}.get(status, status)
            return {"plan_key": key, "status": status, "files": [],
                "remote_checked_at": record.get("network_result", {}).get("remote_checked_at")}
        transaction_key = private.get("seed_change_plan", private)["plan_key"]
        relative = "transactions/" + transaction_key + "/transaction.json"
        journal_path = bounded_path(self.store, relative)
        if not journal_path.exists():
            return {"plan_key": key, "status": "previewed", "files": record["public"].get("writes", [])}
        if recover:
            return recover_file_transaction(self.root, journal_path)
        journal = json.loads(read_text(journal_path)[0])
        result = {"plan_key": key, "status": journal["status"],
                "files": [public_transaction_file(self.root, entry) for entry in journal["entries"]]}
        if journal["status"] == "applied" and record["public"].get("action") == "configuration.patch":
            from .component_effects import persisted_effect
            result["effect"] = persisted_effect(self, record, journal_path)
        return result

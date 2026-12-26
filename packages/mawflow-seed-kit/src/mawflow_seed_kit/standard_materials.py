"""Read-only checks for explicitly named deliverables and non-Git sources."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .standard_evidence import SHA256, nonempty
from .standard_scope import normalize_scope_path

MATERIALS = "mawflow.material_inventory.v1"
OWNERSHIP = "mawflow.delivery_ownership.v1"


def inspect_materials(data: dict, consumer_capability: str, digest) -> dict:
    """Project only identity and current evidence links, never open an original."""
    fields = {"schema", "project_key", "purpose", "materials", "evidence"}
    items, evidence = data.get("materials"), data.get("evidence", [])
    if (set(data) - fields or data.get("schema") != MATERIALS
            or not nonempty(data.get("project_key")) or not nonempty(data.get("purpose"))
            or not isinstance(items, list) or not items or not isinstance(evidence, list)):
        raise ValueError("material_inventory_invalid")
    linked = {}
    for ref in evidence:
        if (not isinstance(ref, dict) or set(ref) != {"key", "binding_hash"}
                or not nonempty(ref["key"]) or ref["key"] in linked
                or not SHA256.fullmatch(str(ref["binding_hash"]))):
            raise ValueError("material_evidence_invalid")
        linked[ref["key"]] = ref["binding_hash"]
    supported = consumer_capability == MATERIALS
    results = {}
    for item in items:
        if (not isinstance(item, dict)
                or set(item) != {"key", "version", "content_hash", "purpose", "authorization_ref", "status"}
                or not all(nonempty(v) for v in item.values())
                or not SHA256.fullmatch(item["content_hash"])
                or item["status"] not in ("active", "revoked") or item["key"] in results):
            raise ValueError("material_source_invalid")
        key = item["key"]
        binding = digest(json.dumps([MATERIALS, data["project_key"], item], sort_keys=True).encode())
        if item["status"] == "revoked" or item["purpose"] != data["purpose"]:
            state = "revoked" if item["status"] == "revoked" else "outside_purpose"
        elif not supported:
            state = "upgrade_required"
        elif key not in linked:
            state = "unverified"
        else:
            state = "current" if linked[key] == binding else "stale"
        results[key] = {"key": key, "version": item["version"], "binding_hash": binding, "status": state}
    for key in sorted(linked.keys() - results.keys()):
        results[key] = {"key": key, "status": "missing"}
    issues = sorted({r["status"] for r in results.values()} - {"current", "unverified"})
    return {"status": "needs_review" if issues else "declaration_validated", "issues": issues,
            "materials": list(results.values()), "required_capability": MATERIALS,
            "read_only": True, "authorization_granted": False, "changed_paths": [],
            "summary": "仅核对显式资料版本、摘要与用途声明，未读原件。旧工具须升级后才能复用引用。"
                       if not supported else "离线核对资料声明与引用；不证明原件内容或真实授权。"}


def _registered_paths(root, domain, key, read_mapping, safe_path):
    ref = f".maw/{domain}.yaml"
    if not safe_path(root, ref).is_file():
        return []
    entries = read_mapping(root, ref).get(domain)
    if not isinstance(entries, list):
        return []
    matches = [e for e in entries if isinstance(e, dict) and e.get("key") == key]
    if len(matches) != 1:
        return []
    entry = matches[0]
    paths = []
    for field in ("owned_paths", "source_paths"):
        if isinstance(entry.get(field), list):
            paths.extend(entry[field])
    if domain == "components":
        paths.extend([entry.get("path"), entry.get("source_root")])
    for candidate in paths:
        try:
            yield normalize_scope_path(candidate)
        except ValueError:
            continue


def inspect_ownership(root: Path, data: dict, for_delivery: bool, read_mapping, safe_path) -> dict[str, Any]:
    """No discovery or directory walk. Shared ownership needs an explicit record."""
    rows = data.get("directories")
    if (data.get("schema") != OWNERSHIP or not isinstance(rows, list) or not rows):
        raise ValueError("delivery_directories_required")
    results = {}
    for row in rows:
        if not isinstance(row, dict) or not nonempty(row.get("path")) or "*" in row["path"]:
            raise ValueError("delivery_directory_invalid")
        ref = normalize_scope_path(row["path"])
        if ref in results:
            raise ValueError("delivery_directory_duplicate")
        issues = []
        if not safe_path(root, ref).is_dir():
            issues.append("directory_missing")
        if not nonempty(row.get("owner")):
            issues.append("owner_missing")
        if not nonempty(row.get("validation_ref")) or not safe_path(root, row["validation_ref"]).is_file():
            issues.append("validation_missing")
        sources = [f for f in ("module_ref", "component_ref", "shared_ref", "exemption_ref") if f in row]
        if not sources:
            issues.append("ownership_missing")
        for field in sources:
            key = row[field]
            if not nonempty(key):
                issues.append(field + "_invalid")
            elif field in ("shared_ref", "exemption_ref"):
                if not safe_path(root, key).is_file():
                    issues.append(field + "_missing")
            else:
                domain = "modules" if field == "module_ref" else "components"
                paths = _registered_paths(root, domain, key, read_mapping, safe_path)
                if not any(ref == path or ref.startswith(path + "/") for path in paths):
                    issues.append(field + "_mismatch")
        results[ref] = {"path": ref, "sources": sources, "issues": issues}
    gaps = [r for r in results.values() if r["issues"]]
    return {"status": ("blocked" if for_delivery else "needs_review") if gaps else "declaration_validated",
            "directories": list(results.values()), "issues": ["delivery_ownership_incomplete"] if gaps else [],
            "authorization_granted": False, "changed_paths": [],
            "summary": "仅核对指定交付目录和引用，不创建组件，不执行测试或交付。"}

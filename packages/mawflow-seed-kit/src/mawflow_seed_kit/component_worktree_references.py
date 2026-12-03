"""References within an explicitly supplied, device-local project registry.

The Seed owns matching and revalidation. Consumers supply registered identities
and roots, never client-supplied search directories or a filesystem crawl.
"""
from pathlib import Path
import hashlib
import json

from .compiler import compile_project_definition
from .component_governance import KEY, _component_context


def visible_worktree_references(root, component_key, projects, candidate=None):
    context = _component_context(root, component_key)
    targets = {context["roots"].get("worktree")}
    if candidate:
        targets.add(Path(candidate).expanduser().resolve(strict=True))
    targets.discard(None)
    if not targets:
        return {"status": "complete", "references": [], "unavailable_projects": [], "fingerprint": "unbound"}
    records = list(projects)
    if len(records) > 200:
        raise ValueError("seed_component_reference_registry_limit")
    if not any(Path(item["root"]).resolve() == root for item in records):
        records.append({"project_ref": "current", "root": root})
    references, unavailable, identities = [], [], []
    for item in records:
        project_ref = str(item.get("project_ref") or "")
        if not KEY.fullmatch(project_ref):
            raise ValueError("seed_component_reference_registry_invalid")
        try:
            project_root = Path(item["root"]).expanduser().resolve(strict=True)
            projection = compile_project_definition(project_root)
            components = projection.get("configs", {}).get(".maw/components.yaml", {}).get("components", [])
            cache = {}
            for component in components:
                key = str(component.get("key") or component.get("app_key") or "")
                other = _component_context(project_root, key, projection, cache)
                worktree = other["roots"].get("worktree")
                if worktree not in targets:
                    continue
                references.append({"project_ref": project_ref, "component_key": key,
                    "source_ref": other["source"].get("repository_ref") or key,
                    "current_project": project_root == root,
                    "relation": "shared_worktree", "source_files_deleted": False})
                identities.append([project_ref, key, str(project_root), str(worktree)])
        except (ValueError, OSError, KeyError):
            unavailable.append(project_ref)
    references.sort(key=lambda item: (item["project_ref"], item["component_key"]))
    fingerprint = hashlib.sha256(json.dumps(sorted(identities), sort_keys=True).encode()).hexdigest()
    return {"status": "incomplete" if unavailable else "complete", "references": references,
        "unavailable_projects": sorted(set(unavailable)), "fingerprint": fingerprint}

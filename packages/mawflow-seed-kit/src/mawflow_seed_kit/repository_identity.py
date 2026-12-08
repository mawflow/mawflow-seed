"""Repository and ref validation for Seed consumers."""
from .git_identity import (
    legacy_repository_identity, literal_head_ref, repository_identity, repository_url_valid,
)


def checked_branch_ref(value: str) -> str:
    """Only a literal full branch ref may constrain a component checkout."""
    if value == "":
        return ""
    from .catalog import catalog, component_governance_contract
    feature = "component_source_branch_ref_v1"
    if (feature not in catalog().get("component_sources", {}).get("capabilities", [])
            or component_governance_contract().get("branch_source_refs", {}).get("capability") != feature):
        raise ValueError("seed_component_branch_ref_unsupported")
    if not isinstance(value, str) or not literal_head_ref(value):
        raise ValueError("seed_component_branch_ref_invalid")
    return value


def shared_binding_key(source: dict) -> str:
    """A branch-scoped component owns its worktree even with a registry URL."""
    return "" if source.get("branch_ref") else str(source.get("repository_ref") or "")

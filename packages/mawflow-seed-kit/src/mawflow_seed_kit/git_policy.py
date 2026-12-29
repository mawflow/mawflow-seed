"""Read-only Git delivery decisions. Project files describe scope, never caller trust."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import yaml

from .git_identity import literal_head_ref, repository_identity
from .governance import project_governance
from .standards import safe_path
from .template import PROJECT_KEY_PATTERN

POLICY = ".maw/git-policy.yaml"
ACTIONS = {"commit", "integrate", "push_fast_forward"}
TARGET = {"repository_ref", "remote", "target_ref", "destination_hash"}
REQUEST = TARGET | {"project_key", "task_ref", "operation_mode", "action", "validation_passed", "task_changes_only"}
OPTIONAL = {"allowed_actions", "denied_actions", "expected_policy_hash", "expected_grant_hash"}
KEY = r"[a-z0-9][a-z0-9._-]{0,119}"
TASK = r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}"
REPOSITORY = r"project|mawsource://code-source/[a-z0-9][a-z0-9._-]{0,159}"
DIGEST = r"sha256:[0-9a-f]{64}"
READ_ERRORS = (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError, yaml.YAMLError)


class _UniqueLoader(yaml.SafeLoader):
    """An ambiguous declaration must not silently select its last grant."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("alias_not_supported")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("duplicate_key")
        return result


def _read(root: Path, ref: str) -> dict:
    path = safe_path(root, ref)
    if not path.is_file() or path.stat().st_size > 262144:
        raise ValueError("invalid_file")
    data = yaml.load(path.read_bytes(), Loader=_UniqueLoader)
    if not isinstance(data, dict):
        raise ValueError("invalid_mapping")
    return data


def _hash(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def destination_hash(url: str) -> str:
    """Hash the effective push destination, retaining transport and SSH account."""
    if not isinstance(url, str) or not url or url != url.strip() or any(ord(c) < 32 for c in url):
        raise ValueError("git_destination_invalid")
    if url.startswith("file://"):
        parsed = urlsplit(url)
        if parsed.netloc or parsed.query or parsed.fragment or "%" in parsed.path or not Path(parsed.path).is_absolute():
            raise ValueError("git_destination_invalid")
        url = parsed.path
    if Path(url).is_absolute():
        try:
            target = Path(url).resolve(strict=True)
            if target.is_dir():
                return _hash(["local", str(target)])
        except (OSError, RuntimeError):
            pass
        raise ValueError("git_destination_invalid")
    identity = repository_identity(url)
    if "://" in url:
        parsed = urlsplit(url)
        scheme, user = parsed.scheme, parsed.username or ""
    else:
        prefix = url.split(":", 1)[0]
        scheme, user = "ssh", prefix.partition("@")[0] if "@" in prefix else ""
    return _hash([scheme, user, identity])


def _match(pattern: str, value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(pattern, value))


def _check_scope(key: str, grant: dict) -> None:
    required = {"id", "duration", "actions", "repositories"}
    optional = {"confirmation_ref", "source_hash", "task_ref"}
    if (not _match(PROJECT_KEY_PATTERN.pattern, key) or not isinstance(grant, dict) or not required <= grant.keys() <= required | optional
            or not _match(r"[a-z0-9][a-z0-9._-]{0,115}", grant["id"])):
        raise ValueError("git_grant_invalid")
    if grant["duration"] == "task":
        if not _match(TASK, grant.get("task_ref")):
            raise ValueError("git_task_required")
    elif grant["duration"] != "until_revoked" or "task_ref" in grant:
        raise ValueError("git_duration_invalid")
    actions = grant["actions"]
    if (not isinstance(actions, list) or not 1 <= len(actions) <= len(ACTIONS)
            or any(not isinstance(a, str) or a not in ACTIONS for a in actions) or len(set(actions)) != len(actions)):
        raise ValueError("git_actions_invalid")
    repos = grant["repositories"]
    if not isinstance(repos, list) or not 1 <= len(repos) <= 64:
        raise ValueError("git_repositories_invalid")
    seen = set()
    for target in repos:
        if (not isinstance(target, dict) or set(target) != TARGET
                or not _match(REPOSITORY, target.get("repository_ref"))
                or not _match(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", target.get("remote"))
                or not _match(DIGEST, target.get("destination_hash"))
                or not _match(r"refs/heads/[A-Za-z0-9._/-]+", target.get("target_ref"))
                or not literal_head_ref(target["target_ref"])):
            raise ValueError("git_target_invalid")
        identity = (target["repository_ref"], target["remote"], target["target_ref"])
        if identity in seen:
            raise ValueError("git_target_duplicate")
        seen.add(identity)


def confirmation_scope(project_key: str, grant: dict) -> str:
    """Human confirmation binds the complete scope before the source receipt exists."""
    _check_scope(project_key, grant)
    scope = {k: v for k, v in grant.items() if k not in {"confirmation_ref", "source_hash"}}
    return "git-delivery:" + _hash({"schema_version": 1, "project_key": project_key, "grant": scope})


def _source_issue(key: str, grant: dict, item: dict | None) -> str:
    if not item or not item.get("business"):
        return "git_source_missing"
    if item["source_hash"] != grant["source_hash"]:
        return "git_source_changed"
    if item.get("business_status") != "current":
        return "git_source_" + item.get("business_status", "unconfirmed")
    confirmation, source, business = item.get("confirmation") or {}, item.get("source") or {}, item["business"]
    if (item["decision_status"] != "confirmed" or source.get("kind") != "user_statement"
            or confirmation.get("basis") != "explicit_user" or not confirmation.get("ref")
            or source.get("ref") != confirmation["ref"] or not item.get("owner")
            or business.get("key") != "git." + grant["id"] or business.get("scope") != "project"
            or business.get("effect") != "define" or item.get("modules")
            or (item.get("qa") or {}).get("claim_type") != "requirement"
            or confirmation.get("scope") != confirmation_scope(key, grant)):
        return "git_confirmation_mismatch"
    return ""


def _target_issue(roles: dict, registry: dict, grant: dict, target: dict) -> str:
    development = roles.get("development_integration", "")
    release = roles.get("formal_release", "")
    branch = target["target_ref"].removeprefix("refs/heads/")
    if not development or not release or release == development or branch in {"main", release}:
        return "git_release_protected"
    if branch != development:
        pattern = roles.get("task_branch_pattern", "")
        if (grant["duration"] != "task" or pattern.count("{task_key}") != 1
                or branch != pattern.replace("{task_key}", grant["task_ref"])):
            return "git_branch_role_mismatch"
    ref = target["repository_ref"]
    if ref != "project":
        source = registry.get(ref.split("/")[-1])
        if not isinstance(source, dict):
            return "git_repository_unregistered"
        try:
            match = destination_hash(source.get("repository_url")) == target["destination_hash"]
        except READ_ERRORS:
            match = False
        if not match:
            return "git_repository_changed"
    return ""


def _inspect(root: Path, result: dict) -> None:
    doc = _read(root, POLICY)
    key = _read(root, ".maw/project.yaml")["project"]["key"]
    grants = doc["grants"]
    if (not {"schema_version", "grants"} <= doc.keys() <= {"schema_version", "project_key", "grants"}
            or type(doc["schema_version"]) is not int or doc["schema_version"] != 1 or not _match(PROJECT_KEY_PATTERN.pattern, key)
            or not isinstance(grants, list) or len(grants) > 64
            or doc.get("project_key", "" if grants else key) != key):
        raise ValueError("git_policy_invalid")
    result["project_key"] = key
    if not grants:
        result["policy_hash"] = _hash(doc)
        return
    for grant in grants:
        _check_scope(key, grant)
        if not _match(rf"{KEY}#{KEY}", grant.get("confirmation_ref")) or not _match(r"[0-9a-f]{64}", grant.get("source_hash")):
            raise ValueError("git_confirmation_invalid")
    if len({g["id"] for g in grants}) != len(grants):
        raise ValueError("git_grant_duplicate")
    lifecycle = _read(root, ".maw/project-lifecycle.yaml")["project_lifecycle"]["git"]
    roles = lifecycle["branch_roles"]
    if any(not isinstance(roles.get(k), str) for k in ("development_integration", "formal_release")):
        raise ValueError("git_branch_roles_invalid")
    registry = {}
    if any(t["repository_ref"] != "project" for g in grants for t in g["repositories"]):
        try:
            registry = _read(root, ".maw/code-sources.yaml")["code_sources"]
        except READ_ERRORS:
            registry = {}
    state = project_governance(root, key).read()
    if state["partial"] or state["adoption"]["status"] != "adopted":
        result["issues"].append("git_sources_incomplete")
        return
    items = {i["id"]: i for i in state["items"]}
    for g in grants:
        item = items.get(g["confirmation_ref"])
        issue = _source_issue(key, g, item)
        target_issues = [_target_issue(roles, registry, g, t) for t in g["repositories"]]
        problems = [code for code in [issue, *target_issues] if code]
        row = {**g, "status": "blocked" if problems else "ready", "issues": problems,
               "target_issues": target_issues, "source_issue": issue,
               "evidence_freshness": item.get("freshness") if item else "missing",
               "grant_hash": _hash({"scope": confirmation_scope(key, g), "confirmation_ref": g["confirmation_ref"],
                                    "source_hash": g["source_hash"]})}
        result["grants"].append(row)
        result["issues"].extend(problems)
    # Keep unrelated handbook edits out of authorization identity.
    result["policy_hash"] = _hash([doc, lifecycle, result["issues"]])


def policy_summary(root: Path | str) -> dict:
    """Return only validated identifiers, never URLs, local paths or source text."""
    result = {"schema": "mawflow.git_policy_summary.v1", "status": "not_adopted", "policy_hash": "",
              "project_key": "", "issues": [], "grants": [], "authorization_granted": False}
    try:
        root = Path(root).resolve()
        if not safe_path(root, POLICY).exists():
            return result
        _inspect(root, result)
    except (*READ_ERRORS, RuntimeError):
        result.update(issues=["git_policy_invalid"], grants=[], policy_hash="")
    result["status"] = "blocked" if result["issues"] else "ready"
    return result


def decide_git_action(root: Path | str, request: dict, *, trusted_grants=()) -> dict:
    """Re-read all relevant sources. Only the trusted executor can supply live receipts."""
    snapshot = policy_summary(root)
    result = {"schema": "mawflow.git_action_decision.v1", "allowed": False, "status": "blocked",
              "policy_hash": snapshot["policy_hash"], "grant_hash": "", "confirmation_ref": "", "source_hash": ""}

    def block(reason: str) -> dict:
        return {**result, "reason": reason, "issues": [reason]}

    if not isinstance(request, dict) or request.get("operation_mode") != "modify":
        return block("git_modify_required")
    action = request.get("action")
    if not isinstance(action, str) or action not in ACTIONS:
        return block("git_action_unsupported")
    if not REQUEST <= request.keys() <= REQUEST | OPTIONAL or not _match(TASK, request.get("task_ref")):
        return block("git_request_invalid")
    for field in ("denied_actions", "allowed_actions"):
        values = request.get(field, [] if field == "denied_actions" else list(ACTIONS))
        if not isinstance(values, list) or any(not isinstance(x, str) or x not in ACTIONS | {"push"} for x in values):
            return block("git_request_invalid")
        matches = action in values or (action == "push_fast_forward" and "push" in values)
        if matches == (field == "denied_actions"):
            return block("git_task_restricted")
    if request["validation_passed"] is not True or request["task_changes_only"] is not True:
        return block("git_conditions_unmet")
    if snapshot["status"] == "not_adopted":
        result["status"] = "not_adopted"
        return block("git_policy_not_adopted")
    if not snapshot["policy_hash"]:
        return block(snapshot["issues"][0])
    if request.get("expected_policy_hash", snapshot["policy_hash"]) != snapshot["policy_hash"]:
        return block("git_policy_changed")
    if request["project_key"] != snapshot["project_key"]:
        return block("git_project_mismatch")
    candidates = []
    for grant in snapshot["grants"]:
        if action not in grant["actions"] or (grant["duration"] == "task" and grant["task_ref"] != request["task_ref"]):
            continue
        for index, target in enumerate(grant["repositories"]):
            if all(request[field] == target[field] for field in TARGET):
                candidates.append((grant, index))
    if not candidates:
        return block("git_grant_missing")
    if len(candidates) != 1:
        return block("git_grant_conflict")
    grant, index = candidates[0]
    result.update({name: grant[name] for name in ("grant_hash", "confirmation_ref", "source_hash")})
    if grant["source_issue"] or grant["target_issues"][index]:
        return block(grant["source_issue"] or grant["target_issues"][index])
    if request.get("expected_grant_hash", grant["grant_hash"]) != grant["grant_hash"]:
        return block("git_grant_changed")
    if not isinstance(trusted_grants, (list, tuple, set, frozenset)) or grant["grant_hash"] not in trusted_grants:
        return block("git_human_confirmation_required")
    return {**result, "allowed": True, "status": "allowed", "reason": "git_grant_verified", "issues": []}

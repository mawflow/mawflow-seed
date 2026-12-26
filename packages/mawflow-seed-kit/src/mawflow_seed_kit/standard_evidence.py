"""Opt-in evidence provenance, with explicit reuse rather than implicit replay."""
from __future__ import annotations

from datetime import datetime
import re
from typing import Any

SCHEMA = "mawflow.task_evidence_policy.v1"
SHA256 = re.compile(r"sha256:[0-9a-f]{64}")


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def timestamp(value: Any) -> bool:
    try:
        return isinstance(value, str) and datetime.fromisoformat(value).utcoffset() is not None
    except (ValueError, TypeError):
        return False


def candidate_valid(value: Any, revision: str) -> bool:
    if not isinstance(value, dict) or set(value) != {"kind", "value"}:
        return False
    if value.get("kind") == "commit":
        return value.get("value") == revision and bool(re.fullmatch(r"[0-9a-f]{40}", str(revision)))
    return value.get("kind") in {"working_tree", "artifact"} and bool(SHA256.fullmatch(str(value.get("value", ""))))


def policy_issues(task: dict) -> list[str]:
    if "evidence_policy" not in task:
        return []
    policy = task["evidence_policy"]
    if not isinstance(policy, dict) or policy.get("schema") != SCHEMA or not nonempty(policy.get("run_ref")):
        return ["evidence_policy_invalid"]
    lifecycle = task.get("lifecycle")
    if isinstance(lifecycle, dict) and policy["run_ref"] != lifecycle.get("run_ref"):
        return ["evidence_policy_run_mismatch"]
    scope = task.get("scope")
    if not isinstance(scope, dict) or not candidate_valid(scope.get("candidate"), scope.get("source_revision", "")):
        return ["evidence_candidate_missing_or_invalid"]
    return []


def evidence_issues(task: dict, item: dict) -> list[str]:
    if "evidence_policy" not in task:
        return []
    policy = task["evidence_policy"]
    if policy_issues(task):
        return ["evidence_policy_invalid"]
    issues = []
    scope = task.get("scope", {})
    candidate = scope.get("candidate")
    if not candidate_valid(candidate, scope.get("source_revision", "")):
        issues.append("evidence_candidate_missing_or_invalid")
    elif item.get("candidate") != candidate:
        issues.append("evidence_candidate_stale")
    if not nonempty(item.get("method")) or not timestamp(item.get("observed_at")):
        issues.append("evidence_method_or_time_missing")
    if item.get("task_ref") != task.get("task_ref") or not nonempty(item.get("run_ref")):
        issues.append("evidence_task_or_run_mismatch")
    lifecycle = task.get("lifecycle")
    if isinstance(lifecycle, dict) and (type(item.get("scope_revision")) is not int
                                      or item.get("scope_revision") != lifecycle.get("scope_revision")):
        issues.append("evidence_scope_revision_stale")
    if item.get("run_ref") != policy["run_ref"]:
        reuse = item.get("reuse")
        if (not isinstance(reuse, dict) or reuse.get("from_run_ref") != item.get("run_ref")
                or reuse.get("to_run_ref") != policy["run_ref"]
                or not all(nonempty(reuse.get(field)) for field in ("reason", "record_ref"))
                or not timestamp(reuse.get("checked_at"))):
            issues.append("evidence_reuse_basis_missing")
        elif timestamp(item.get("observed_at")) and datetime.fromisoformat(reuse["checked_at"]) < datetime.fromisoformat(item["observed_at"]):
            issues.append("evidence_reuse_precedes_observation")
    elif "reuse" in item:
        issues.append("evidence_reuse_same_run")
    return issues


def resolve_run(task: dict) -> tuple[str | None, str]:
    """A legacy projection remains readable without inventing an attempt."""
    refs = set()
    for field in ("lifecycle", "evidence_policy"):
        declaration = task.get(field)
        if isinstance(declaration, dict) and nonempty(declaration.get("run_ref")):
            refs.add(declaration["run_ref"])
    if len(refs) > 1:
        return None, "conflict"
    if refs:
        return refs.pop(), "declared"
    return None, "unknown"


def _receipt_matches(task: dict, evidence: dict, receipt: Any, key: str, command_ref: str) -> bool:
    """Check the controller's Test Contract receipt against its bound evidence.

    Untyped logs and producer summaries can still be reviewed separately. A
    commit-only receipt cannot attest to a working tree or artifact digest.
    """
    if not isinstance(receipt, dict) or receipt.get("schema") != "maw.test_evidence.v1":
        return False
    scope = task["scope"]
    if (receipt.get("task_key") != task["task_ref"] or not nonempty(receipt.get("attempt_id"))
            or receipt.get("run_ref") != evidence["run_ref"]
            or receipt.get("environment") != scope["environment"]
            or receipt.get("source_revision") != scope["source_revision"]):
        return False
    candidate = receipt.get("candidate", {"kind": "commit", "value": receipt["source_revision"]})
    if candidate != scope["candidate"]:
        return False
    overall = receipt.get("overall")
    entries = receipt.get("suites")
    if (not isinstance(overall, dict) or overall.get("automatic_status") != "passed"
            or not isinstance(entries, list) or not all(isinstance(s, dict) for s in entries)):
        return False
    matches = [s for s in entries if s.get("key") == key]
    if len(matches) != 1:
        return False
    row = matches[0]
    if (row.get("command_ref") != command_ref or row.get("status") != "passed"
            or type(row.get("exit_code")) is not int or row["exit_code"] != 0):
        return False
    # A build can have no test counters. A skipped-only or failing suite cannot pass.
    counts = row.get("counts", {})
    return (isinstance(counts, dict)
            and all(type(v) is int and v >= 0 for v in counts.values())
            and not counts.get("failed") and (not counts.get("skipped") or bool(counts.get("passed"))))


def formal_verification(root, task, states, suites, receipts, safe_path, read_mapping) -> dict:
    """Resolve existing registration and execution evidence without running tools."""
    import yaml
    from .testing import validate_contract

    if not suites or states.get("verification") != "passed":
        return {"status": "not_run" if not suites else "not_passed", "suites": []}
    path = ".maw/testing.yaml"
    try:
        contract = read_mapping(root, path) if safe_path(root, path).is_file() else {}
        if validate_contract(contract, contract_path=path):
            return {"status": "invalid_registry", "suites": []}
        registry = {item["key"]: item["command_ref"] for item in contract.get("suites", [])}
    except (ValueError, TypeError, KeyError, OSError, yaml.YAMLError):
        return {"status": "invalid_registry", "suites": []}
    rows = []
    for suite in suites:
        if not isinstance(suite, dict) or not nonempty(suite.get("key")) or suite.get("status") != "passed":
            return {"status": "not_passed", "suites": rows}
        key, refs = suite["key"], suite.get("evidence_refs")
        if key not in registry:
            status = "unregistered"
        elif "evidence_policy" not in task:
            status = "unbound"
        elif (isinstance(refs, list) and any(
                isinstance(ref, str) and ref in receipts
                and _receipt_matches(task, *receipts[ref], key, registry[key]) for ref in refs)):
            status = "passed"
        else:
            status = "missing_receipt"
        rows.append({"key": key, "status": status})
    return {"status": next((r["status"] for r in rows if r["status"] != "passed"), "passed"),
            "suites": rows}

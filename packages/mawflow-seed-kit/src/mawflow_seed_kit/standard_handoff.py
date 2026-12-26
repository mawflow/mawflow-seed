"""Read-only comparison of existing task snapshots and public review receipts."""
from __future__ import annotations

import json
from pathlib import Path
import sys

from .agent_context import _safe_path, resolve_agent_adapter
from .governance import project_governance
from .standard_evidence import SHA256, nonempty, resolve_run
from . import standards as s


def _mapping(root: Path, ref: str) -> dict:
    if not nonempty(ref) or not ref.endswith((".yaml", ".yml", ".json")):
        raise ValueError("handoff_ref_invalid")
    _safe_path(root, ref)
    return s.read_mapping(root, ref)


def _snapshot(root, ref):
    task = _mapping(root, ref)
    snapshot_hash = s.digest(s.safe_path(root, ref).read_bytes())
    report = s.validate_task(root, ref)
    if (report["status"] != "declaration_validated"
            or any(report[key] != "declaration_validated" for key in
                   ("standards_binding_status", "lifecycle_status", "evidence_policy_status"))
            or resolve_run(task)[1] != "declared" or task != _mapping(root, ref)
            or snapshot_hash != s.digest(s.safe_path(root, ref).read_bytes())):
        raise ValueError("handoff_snapshot_invalid_or_unbound")
    return task, report, snapshot_hash


def _public_inputs(root, project_key, task_ref, run_ref, checkpoint):
    # Use the installed review code and the same live source snapshot for both
    # checks. A cached summary cannot stand in for a removed or stale source.
    service = project_governance(root, project_key)
    snapshot = service.read()
    bundle = service.review(task_ref=task_ref, run_ref=run_ref, snapshot=snapshot)["materials"]
    sources = {e["id"] + "@" + e["source_hash"] for e in bundle["events"]}
    if (snapshot["partial"] or not bundle["original_goal"] or checkpoint not in sources
            or any(item["freshness"] != "current" or item["lifecycle"] != "active"
                   for item in snapshot["tasks"] if item["id"] + "@" + item["source_hash"] in sources)):
        raise ValueError("handoff_source_unavailable")
    return bundle["input_hash"]


def _resume_matches(binding):
    # Only opaque, controller-issued comparisons, never a private session id.
    keys = {"account_config", "model", "task_binding", "session"}
    return (isinstance(binding, dict) and set(binding) == {"previous", "current"}
            and isinstance(binding["previous"], dict) and set(binding["previous"]) == keys
            and all(SHA256.fullmatch(str(value)) for value in binding["previous"].values())
            and binding["current"] == binding["previous"])


def _review(root, ref, task_ref, scope_hash, excluded):
    if ref is None:
        return "pending", None
    task, report, snapshot_hash = _snapshot(root, ref)
    run = task["lifecycle"]["run_ref"]
    if (task["task_ref"] != task_ref or report["scope_hash"] != scope_hash or run in excluded
            or report["formal_verification"]["status"] != "passed"
            or any(item.get("run_ref") != run or "reuse" in item
                   for item in task["evidence"] if item.get("axis") == "verification")):
        raise ValueError("handoff_review_not_independent")
    # A different run does not authenticate a different person.
    return "separate_test_receipt_identity_unverified", snapshot_hash


def inspect_handoff(root: Path, ref: str, *, expected: str | None = None) -> dict:
    """Compare a public projection; no writes, auth, session access or dispatch."""
    if ref == "-":
        raw = sys.stdin.read(s.MAX_BYTES + 1)
        if len(raw.encode()) > s.MAX_BYTES:
            raise ValueError("source_budget_exceeded")
        request = json.loads(raw)
    else:
        request = _mapping(root, ref)
    required = {"project_key", "from_agent", "to_agent", "mode", "previous_snapshot",
                "receiver_snapshot", "readback"}
    if (not isinstance(request, dict) or not required <= request.keys()
            or set(request) - required - {"review_snapshot"}
            or request["mode"] not in ("handoff", "resume")
            or not all(nonempty(request[key]) for key in required - {"readback"})):
        raise ValueError("handoff_request_invalid")
    key = request["project_key"]
    if key != _mapping(root, ".maw/project.yaml")["project"]["key"]:
        raise ValueError("handoff_project_mismatch")
    agents = [resolve_agent_adapter(request[k])["agent"] for k in ("from_agent", "to_agent")]
    if "generic_ai" in agents:
        raise ValueError("handoff_agent_unknown")
    before, producer, previous_hash = _snapshot(root, request["previous_snapshot"])
    after, receiver, receiver_hash = _snapshot(root, request["receiver_snapshot"])
    old, new = before["lifecycle"], after["lifecycle"]
    link = new.get("continuation")
    if (before["task_ref"] != after["task_ref"] or old["run_ref"] == new["run_ref"]
            or not isinstance(link, dict) or link["previous_run_ref"] != old["run_ref"]):
        raise ValueError("handoff_task_or_run_mismatch")
    if (old["stage"] != "ended" or old["task_closure"] in ("closed", "cancelled")
            or old["resource_cleanup_status"] not in ("passed", "not_applicable")
            or new["stage"] not in ("scoped", "preparing") or new["condition"] != "active"):
        raise ValueError("handoff_attempt_not_reconciled")
    if (producer["scope_hash"] != receiver["scope_hash"] or old["scope_revision"] != new["scope_revision"]
            or before["authorization"]["mode"] != after["authorization"]["mode"]
            or not set(after["authorization"]["allowed_actions"]) <= set(before["authorization"]["allowed_actions"])):
        raise ValueError("handoff_scope_mismatch")
    task_ref = before["task_ref"]
    current_hash = _public_inputs(root, key, task_ref, old["run_ref"], link["checkpoint_ref"])
    observed = request["readback"]
    bindings = {"from_agent": agents[0], "to_agent": agents[1],
                "project_key": key, "task_ref": task_ref, "run_ref": new["run_ref"],
                "previous_run_ref": old["run_ref"], "ownership_check_ref": link["ownership_check_ref"],
                "authorization_ref": after["authorization"]["source_ref"], "scope_hash": receiver["scope_hash"],
                "candidate": after["scope"]["candidate"], "input_hash": current_hash}
    states = {"authorization_status", "workspace_status", "source_status", "attempt_status"}
    resume = request["mode"] == "resume"
    if (not isinstance(observed, dict) or set(observed) != set(bindings) | states | ({"resume_binding"} if resume else set())
            or any(observed[k] != v for k, v in bindings.items())):
        raise ValueError("handoff_readback_mismatch")
    if observed["source_status"] != "current" or observed["authorization_status"] != "active":
        raise ValueError("handoff_source_or_permission_unavailable")
    if observed["attempt_status"] != "settled":
        raise ValueError("handoff_attempt_not_reconciled")
    if (observed["workspace_status"] != "isolated_copy"
            and (observed["workspace_status"] != "clean" or observed["candidate"]["kind"] != "commit")):
        raise ValueError("handoff_workspace_not_safe")
    if resume and (agents[0] != agents[1] or not _resume_matches(observed["resume_binding"])):
        raise ValueError("handoff_native_binding_mismatch")
    review, review_hash = _review(root, request.get("review_snapshot"), task_ref, receiver["scope_hash"],
                                  {old["run_ref"], new["run_ref"]})
    hashes = [previous_hash, receiver_hash, review_hash]
    fingerprint = s.digest(json.dumps([request, hashes], sort_keys=True, ensure_ascii=False).encode())
    if expected is not None and fingerprint != expected:
        raise ValueError("handoff_preview_stale")
    return {"schema": "mawflow.standard_handoff_preview.v1",
            "status": "planned" if expected is None else "declaration_validated",
            "fingerprint": fingerprint, "agents": agents, "input_hash": current_hash,
            "scope_hash": receiver["scope_hash"], "producer_claim": before["states"]["verification"],
            "producer_verification": producer["formal_verification"]["status"],
            "independent_review": review, "human_acceptance": "unverified", "authorization_granted": False,
            "changed_paths": [], "next_action": "recheck_current_authority_and_ownership",
            "summary": "只读核对交接引用。接收端仍须核实权限、目录归属和复验人身份。未发送或恢复会话。"}

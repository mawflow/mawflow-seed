"""Preview an additive repair. Only the reviewed proposal can reach the writer."""
from __future__ import annotations

import json
from pathlib import Path
from secrets import token_hex

from ..agent_context import END, START, inspect_agent_readiness, portable_agent_files
from ..entry_audit import standard_entries
from ..file_transactions import apply_file_transaction, bounded_path, digest, read_text


def _plan(root):
    status = inspect_agent_readiness(root)
    if any(item["classification"] == "ambiguous_or_missing" and (root / item["source_ref"]).is_file()
           for item in status["entry_audit"]["differences"]):
        raise ValueError("seed_agent_markers_require_review")
    # Only fill missing fields or upgrade blocks whose original contents are
    # recognized. Never replace a team's changes inside a managed block.
    proposals = portable_agent_files(root)
    templates = standard_entries(root)
    writes = []
    for ref, proposed in proposals.items():
        current, mode, exists = read_text(bounded_path(root, ref))
        if ref in templates:
            if exists and START in current:
                old = current.split(START)[1].split(END)[0]
                new = proposed.split(START)[1].split(END)[0]
                if old != new:
                    raise ValueError("seed_agent_managed_text_requires_review")
            if not exists:
                proposed = templates[ref]
            elif ref == "AGENTS.md":
                navigation = templates[ref].partition(END)[2].strip()
                if navigation and "docs/standards/README.md" not in proposed:
                    proposed = proposed.rstrip("\n") + "\n\n" + navigation + "\n"
        if current != proposed:
            writes.append({"source_ref": ref, "mode": mode, "original_text": current, "existed": exists,
                           "expected_hash": digest(current), "proposed_text": proposed})
    changes = [{"source_ref": w["source_ref"], "before": w["expected_hash"],
                "after": digest(w["proposed_text"])} for w in writes]
    evidence = {}
    for ref in (".maw/seed.lock", ".maw/git-policy.yaml", ".maw/project-governance.yaml"):
        text, _, exists = read_text(bounded_path(root, ref))
        evidence[ref] = digest(text) if exists else None
    bound = [changes, status["sources"], status["entry_audit"], status["git_policy"], evidence]
    return {"status": "planned" if changes else "unchanged", "changes": changes,
            "fingerprint": digest(json.dumps(bound, sort_keys=True)),
            "git_policy": status["git_policy"], "policy_change": "none",
            "corrections": [i["message"] for i in status["issues"]
                            if i["code"] in {"seed_agent_rule_missing", "seed_agent_route_missing"}],
            "review": status["entry_audit"], "issues": [i["code"] for i in status["issues"]],
            "authorization_granted": False}, writes


def repair(root, *, execute=False, expected="", rollback=""):
    root = Path(root).resolve(strict=True)
    if not (root / ".maw/project.yaml").is_file():
        raise ValueError("seed_project_required")
    backup = bounded_path(root, ".local/.maw/agent-repairs")
    if rollback:
        import re
        if not re.fullmatch("agent-[a-f0-9]{32}", rollback):
            raise ValueError("seed_agent_receipt_invalid")
        journal = json.loads(read_text(bounded_path(backup, rollback + "/transaction.json"))[0])
        if journal["status"] != "applied":
            raise ValueError("seed_agent_receipt_invalid")
        allowed = set(standard_entries(root)) | {".maw/agent-entry.yaml", ".maw/agent-rules.yaml"}
        writes = []
        for item in journal["entries"]:
            ref = item["source_ref"]
            if ref not in allowed:
                raise ValueError("seed_agent_receipt_invalid")
            current, mode, exists = read_text(bounded_path(root, ref))
            if not exists or digest(current) != item["proposed_hash"]:
                raise ValueError("seed_agent_rollback_conflict")
            writes.append({"source_ref": ref, "mode": mode, "existed": True, "expected_hash": digest(current),
                           "remove_created_entry": not item["existed"],
                           "original_text": current, "proposed_text": item["actual_original_text"]})
        plan = {"status": "rollback_planned", "changes": [w["source_ref"] for w in writes],
                "fingerprint": digest(json.dumps([rollback, writes], sort_keys=True))}
    else:
        plan, writes = _plan(root)
    if not execute or not writes:
        return plan
    if not expected or expected != plan["fingerprint"]:
        raise ValueError("seed_agent_preview_changed")
    key = "agent-" + token_hex(16)

    def check():
        if not rollback and _plan(root)[0]["fingerprint"] != expected:
            raise ValueError("seed_agent_preview_changed")

    def validate():
        status = inspect_agent_readiness(root)
        if not rollback and (any(i["code"] != "seed_git_policy_invalid" for i in status["issues"])
                             or _plan(root)[1]):
            raise ValueError("seed_agent_repair_incomplete")
        return {"status": "rolled_back" if rollback else "applied", "receipt": key,
                "changed_paths": [w["source_ref"] for w in writes], "agent_status": status["status"]}

    return apply_file_transaction(root, plan_key=key, writes=writes, backup_root=backup,
                                  preflight=check, validate=validate)

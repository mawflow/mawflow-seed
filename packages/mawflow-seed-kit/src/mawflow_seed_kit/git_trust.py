"""Per-user Host receipts. No project file or Agent request is a trust store."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from time import time

from .file_transactions import _lock, atomic_write, bounded_path
from .git_policy import DIGEST, TASK, policy_summary


def _digest(value):
    return "sha256:" + hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _state_file(root):
    project = Path(root).resolve(strict=True)
    home = Path.home().resolve(strict=True)
    if home.is_relative_to(project):
        raise ValueError("git_trust_store_inside_project")
    key = _digest(os.path.normcase(str(project))).split(":")[1]
    return bounded_path(home, ".local/state/mawflow/git-trust/" + key + ".json")


def _read(path):
    if not path.exists():
        return {"schema": 1, "active": {}, "revoked": [], "closed": [], "validations": {}}
    info = path.stat()
    if (not path.is_file() or path.is_symlink() or info.st_size > 4_000_000
            or (hasattr(os, "getuid") and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise ValueError("git_trust_invalid_storage")
    state = json.loads(path.read_bytes())
    if not isinstance(state, dict) or state.get("schema") != 1 or not all(
        isinstance(state.get(key), shape) for key, shape in (
            ("active", dict), ("closed", list), ("revoked", list), ("validations", dict))
    ):
        raise ValueError("git_trust_invalid_storage")
    return state


def _update(root, change):
    path = _state_file(root)
    with _lock(path):
        state = _read(path)
        change(state)
        content = json.dumps(state, sort_keys=True)
        if len(content) > 4_000_000:
            raise ValueError("git_trust_capacity")
        atomic_write(path, content)
        if _read(path) != state:
            raise ValueError("git_trust_readback_failed")


def _confirm(root, grant_hash):
    def change(state):
        grant = next((g for g in policy_summary(root)["grants"] if g["grant_hash"] == grant_hash), None)
        if not grant or grant["status"] != "ready" or grant_hash in state["revoked"]:
            raise ValueError("git_grant_not_confirmable")
        task = grant.get("task_ref", "")
        if task and task in state["closed"]:
            raise ValueError("git_task_closed")
        # Confirmation of a revision permanently invalidates the previous
        # local approval of this grant, including after a project checkout.
        for old, approval in list(state["active"].items()):
            if approval["id"] == grant["id"] and old != grant_hash:
                state["revoked"].append(old)
                del state["active"][old]
        state["active"][grant_hash] = {"id": grant["id"], "task_ref": task, "at": int(time())}
    _update(root, change)


def revoke(root, grant_hash):
    if not re.fullmatch(DIGEST, grant_hash):
        raise ValueError("git_grant_invalid")
    def change(state):
        state["active"].pop(grant_hash, None)
        if grant_hash not in state["revoked"]:
            state["revoked"].append(grant_hash)
    _update(root, change)


def close_task(root, task_ref):
    if not re.fullmatch(TASK, task_ref):
        raise ValueError("git_task_required")
    def change(state):
        if task_ref not in state["closed"]:
            state["closed"].append(task_ref)
        for key, record in list(state["validations"].items()):
            if record["task_ref"] == task_ref:
                del state["validations"][key]
        for key, record in list(state["active"].items()):
            if record["task_ref"] == task_ref:
                del state["active"][key]
                state["revoked"].append(key)
    _update(root, change)


def trusted_grants(root, task_ref):
    try:
        state = _read(_state_file(root))
        if not re.fullmatch(TASK, task_ref) or task_ref in state["closed"]:
            return ()
        return tuple(key for key, record in state["active"].items()
                     if key not in state["revoked"] and record["task_ref"] in ("", task_ref))
    except (OSError, ValueError, TypeError, KeyError):
        return ()


def _scope(root, request, item):
    from .agent_context import execution_readiness
    context = execution_readiness(root)
    if context["status"] != "ready":
        raise ValueError("git_required_reads_incomplete")
    return _digest([request["project_key"], request["task_ref"], context["fingerprint"],
                    item["repository_ref"], item["remote"], item["target_ref"], item["baseline"],
                    sorted(item["paths"]), item["candidate_hash"]])


def _record_validation(root, request, repository, method_hash):
    scope = _scope(root, request, repository)
    task = request["task_ref"]
    if not method_hash or not re.fullmatch(TASK, task) or request.get("operation_mode") != "modify":
        raise ValueError("git_validation_invalid")
    now = int(time())
    key = _digest([scope, method_hash, now])
    def change(state):
        if task in state["closed"]:
            raise ValueError("git_task_closed")
        receipts = state["validations"]
        for name in list(receipts):
            if now - receipts[name]["at"] > 86400:
                del receipts[name]
        receipts[key] = {"scope": scope, "task_ref": task, "at": now}
    _update(root, change)
    return key


def validation_matches(root, request, repository):
    try:
        state = _read(_state_file(root))
        record = state["validations"][repository["validation_ref"]]
        return (request["task_ref"] not in state["closed"] and 0 <= time() - record["at"] <= 86400
                and record["scope"] == _scope(root, request, repository))
    except (OSError, ValueError, TypeError, KeyError):
        return False


def has_trust_record(root):
    try:
        return _state_file(root).exists()
    except (OSError, ValueError):
        return True

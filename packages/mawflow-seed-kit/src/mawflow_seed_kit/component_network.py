"""Explicit Git network plans; detail reads never contact a remote."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import signal
import time

from .repository_identity import shared_binding_key, checked_branch_ref
from .changes import _require_ignored
from .component_governance import _component_context, _revision, _git, governance_guard, verify_governance_guard
from .file_transactions import _lock, atomic_write, bounded_path


def plan_network(root, payload):
    context = _component_context(root, str(payload.get("key") or ""))
    if not context["projection"].get("editable"):
        raise ValueError("seed_change_project_not_editable")
    if payload.get("revision") != _revision(context):
        raise ValueError("seed_component_revision_conflict")
    if context["source"].get("mode") != "external_git":
        raise ValueError("seed_component_external_git_required")
    action = payload["action"]
    source = context["registered_source"] or context["source"]
    shared_key = shared_binding_key(context["source"])
    source_key = shared_key or context["component"]["key"]
    branch_ref = checked_branch_ref(context["source"].get("branch_ref", ""))
    if branch_ref and context["binding_status"] == "invalid":
        code = next((d["code"] for d in context["diagnostics"] if d["field"] == "source"), "seed_component_source_unbound")
        raise ValueError(code)
    if action == "source.clone":
        if context["binding_status"] == "bound":
            raise ValueError("seed_component_source_already_bound")
        relative = f".local/code-sources/.component-worktrees/{source_key}" if branch_ref else f".local/code-sources/{source_key}"
        _require_ignored(root, relative + "/")
        target = bounded_path(root, relative)
        if target.exists():
            raise ValueError("seed_component_clone_directory_conflict")
    else:
        target = context["roots"].get("worktree")
        if context["binding_status"] != "bound" or target is None:
            raise ValueError("seed_component_source_unbound")
    now = datetime.now(timezone.utc); key = "seednet-" + secrets.token_hex(12)
    public = {"schema": "mawflow.seed_change_plan.v2", "plan_key": key, "action": action,
        "component_key": context["component"]["key"], "status": "previewed", "risk": "high", "created_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=30)).isoformat(), "confirmation_required": "APPLY " + key[-8:].upper(),
        "changes": [{"operation": action, "component_key": context["component"]["key"]}],
        "writes": [{"root_ref": "project", "source_ref": relative, "existed": False}] if action == "source.clone" else [],
        "network_requested": True, "remote_verified": False, "source_files_deleted": False,
        "affected_components": [c["key"] for c in context["projection"]["configs"][".maw/components.yaml"]["components"]
            if c["key"] == context["component"]["key"] or shared_key and shared_binding_key(c.get("source") or {}) == shared_key]}
    private = {**public, "network_operation": {"action": action, "directory_path": str(target),
        "repository_url": _git(target, "remote", "get-url", "origin") if action == "source.refresh" else source.get("repository_url", ""),
        "branch_ref": branch_ref,
        "default_branch": branch_ref.removeprefix("refs/heads/") or source.get("default_branch", ""),
        "git_access_profile_ref": payload.get("git_access_profile_ref") or context["binding"].get("git_access_profile_ref", "")},
        "governance_guard": governance_guard(context)}
    return public, private


def _run_git(args, env, timeout, cancelled):
    # A private process group allows cancellation of Git and its transport child.
    process = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=os.name == "posix")
    deadline = time.monotonic() + timeout
    try:
        while True:
            if cancelled():
                raise ValueError("seed_component_network_cancelled")
            if time.monotonic() >= deadline:
                raise ValueError("seed_component_network_timeout")
            try:
                process.communicate(timeout=0.2)
                return process.returncode
            except subprocess.TimeoutExpired:
                continue
    finally:
        if process.poll() is None:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            else:
                process.terminate()
            try:
                process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    process.kill()
                process.communicate()


def cancel_network(service, key):
    record = service._read(key)
    if "network_operation" not in record["private"]:
        raise ValueError("seed_component_network_cancel_unsupported")
    if record.get("network_status") in {"applied", "failed", "failed_source_retained", "cancelled", "cancelled_source_retained"}:
        return service.operation(key)
    # Do not take the execution lock: cancellation must reach an active child.
    atomic_write(bounded_path(service.store, key + ".cancel"),
        json.dumps({"requested_at": datetime.now(timezone.utc).isoformat()}), 0o600)
    return service.operation(key)


def execute_git(operation, *, environment=None):
    """CLI uses its Git environment; Host supplies its scoped credential session."""
    if environment is None and operation.get("git_access_profile_ref"):
        raise ValueError("seed_component_network_profile_requires_host")
    env = {**(os.environ if environment is None else environment), "GIT_TERMINAL_PROMPT": "0"}
    target = Path(operation["directory_path"])
    cancelled = operation.get("_cancelled", lambda: False)
    if cancelled():
        raise ValueError("seed_component_network_cancelled")
    if operation["action"] == "source.clone":
        if target.exists() or target.is_symlink() or any(p.is_symlink() for p in target.parents):
            raise ValueError("seed_component_clone_directory_conflict")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.parent / (".clone-" + secrets.token_hex(12))
        args = ["git", "clone", "--no-recurse-submodules"]
        if operation.get("default_branch"):
            args += ["--single-branch", "--branch", operation["default_branch"]]
        args += ["--", operation["repository_url"], str(temporary)]
        try:
            returncode = _run_git(args, env, 600, cancelled)
            if returncode:
                raise ValueError("seed_component_clone_failed")
            if cancelled():
                raise ValueError("seed_component_network_cancelled")
            if target.exists():
                raise ValueError("seed_component_clone_directory_conflict")
            if operation.get("branch_ref") and _git(temporary, "symbolic-ref", "-q", "HEAD") != operation["branch_ref"]:
                raise ValueError("seed_component_source_branch_mismatch")
            temporary.rename(target)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
    else:
        if _git(target, "remote", "get-url", "origin") != operation["repository_url"]:
            raise ValueError("seed_component_worktree_conflict")
        branch_ref = checked_branch_ref(operation.get("branch_ref", ""))
        if branch_ref and _git(target, "symbolic-ref", "-q", "HEAD") != branch_ref:
            raise ValueError("seed_component_source_branch_mismatch")
        refspec = "+" + branch_ref + ":refs/remotes/origin/" + branch_ref.removeprefix("refs/heads/") if branch_ref else "+refs/heads/*:refs/remotes/origin/*"
        returncode = _run_git(["git", "-C", str(target), "fetch", "--no-tags", "--no-recurse-submodules", "--", operation["repository_url"], refspec], env, 120, cancelled)
        if returncode:
            raise ValueError("seed_component_remote_refresh_failed")


def confirm_network(service, key, confirmation, executor):
    path = service._plan_path(key)
    with _lock(path):
        record = service._read(key); plan = record["private"]
        if confirmation != plan["confirmation_required"]:
            raise ValueError("seed_component_confirmation_required")
        if record.get("network_result", {}).get("status") == "applied":
            return record["network_result"]
        if datetime.fromisoformat(plan["expires_at"]) <= datetime.now(timezone.utc):
            raise ValueError("seed_change_plan_expired")
        verify_governance_guard(service.root, plan["governance_guard"])
        operation = plan["network_operation"]
        cancelled = lambda: bounded_path(service.store, key + ".cancel").exists()
        if cancelled():
            raise ValueError("seed_component_network_cancelled")
        if record.get("network_status") == "running":
            raise ValueError("seed_component_network_interrupted")
        record["network_status"] = "running"
        atomic_write(path, json.dumps(record, ensure_ascii=False), 0o600)
        try:
            (executor or execute_git)({**operation, "_cancelled": cancelled})
            if cancelled():
                raise ValueError("seed_component_network_cancelled")
            service._verify_worktree_references(record)
            verify_governance_guard(service.root, plan["governance_guard"])
            result = {"status": "applied", "plan_key": key, "component_key": plan["component_key"],
                "effect_status": "not_verified", "remote_checked_at": datetime.now(timezone.utc).isoformat()}
            if operation["action"] == "source.clone":
                binding = service.preview({"action": "source.bind", "key": plan["component_key"],
                    "revision": plan["governance_guard"]["revision"],
                    "directory_path": operation["directory_path"], "git_access_profile_ref": operation["git_access_profile_ref"]})
                applied = service.confirm(binding["plan_key"], binding["confirmation_required"])
                result.update(record_ref=applied.get("record_ref"), binding_plan_key=binding["plan_key"])
            record.update(network_status="applied", network_result=result)
        except Exception as exc:
            status = "cancelled" if str(exc) == "seed_component_network_cancelled" else "failed"
            record["network_status"] = status + "_source_retained" if operation["action"] == "source.clone" and Path(operation["directory_path"]).is_dir() else status
            atomic_write(path, json.dumps(record, ensure_ascii=False), 0o600)
            if isinstance(exc, subprocess.TimeoutExpired):
                raise ValueError("seed_component_network_timeout") from exc
            if isinstance(exc, OSError):
                raise ValueError("seed_component_network_unavailable") from exc
            raise
        atomic_write(path, json.dumps(record, ensure_ascii=False), 0o600)
        return result

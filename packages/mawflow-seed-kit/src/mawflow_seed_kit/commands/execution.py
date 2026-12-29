"""Portable CLI for entry repair, policy inspection and explicit device trust."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys


def configure(sub):
    entry = sub.add_parser("repair-agents", help="预览入口补齐或回退，写入需绑定预览指纹")
    entry.add_argument("--root", default=".")
    entry.add_argument("--execute", action="store_true")
    entry.add_argument("--fingerprint", default="")
    entry.add_argument("--rollback", default="")
    policy = sub.add_parser("git-policy", help="核对逐仓交付策略及本机确认")
    policy.add_argument("--root", default=".")
    policy.add_argument("--task-ref", default="")
    action = policy.add_mutually_exclusive_group()
    action.add_argument("--confirm-grant")
    action.add_argument("--revoke-grant")
    action.add_argument("--close-task", action="store_true")
    action.add_argument("--scope", metavar="GRANT_JSON")
    action.add_argument("--destination", metavar="REMOTE")
    action.add_argument("--request", metavar="ACTION_JSON")


def read_json(name):
    if name == "-":
        data = sys.stdin.buffer.read(262145)
    else:
        with Path(name).open("rb") as stream:
            data = stream.read(262145)
    if len(data) > 262144:
        raise ValueError("git_request_too_large")
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("git_request_duplicate")
        return dict(pairs)
    value = json.loads(data, object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("git_request_invalid")
    return value


def _human(action, key, grant):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("git_interactive_confirmation_required")
    challenge = action + " " + key
    print(json.dumps(grant, ensure_ascii=False, indent=2), file=sys.stderr)
    print("仅由有权使用者核对以上范围，输入 " + challenge + " 确认。", file=sys.stderr)
    if sys.stdin.readline().strip() != challenge:
        raise ValueError("git_confirmation_cancelled")


def execute(args):
    from ..agent_context import _mapping
    from ..git_policy import confirmation_scope, decide_git_action, destination_hash, policy_summary
    from ..git_trust import _confirm, close_task, revoke, trusted_grants
    root = Path(args.root).expanduser().resolve(strict=True)
    if args.command == "repair-agents":
        from .entry_repair import repair
        return repair(root, execute=args.execute, expected=args.fingerprint, rollback=args.rollback)
    if args.destination:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args.destination):
            raise ValueError("git_remote_invalid")
        command = ["git", "-C", str(root), "remote", "get-url", "--push", "--all", args.destination]
        urls = subprocess.check_output(command, stderr=subprocess.DEVNULL, timeout=10, text=True).splitlines()
        if len(urls) != 1:
            raise ValueError("git_destination_ambiguous")
        return {"status": "inspected", "destination_hash": destination_hash(urls[0])}
    if args.scope:
        project = _mapping(root, ".maw/project.yaml")["project"]
        return {"status": "preview", "confirmation_scope": confirmation_scope(project["key"], read_json(args.scope))}
    if args.request:
        query = read_json(args.request)
        # A self-reported candidate is useful for planning only.
        decision = decide_git_action(root, query, trusted_grants=trusted_grants(root, query.get("task_ref")))
        return {**decision, "preview_only": True, "authorization_granted": False}
    summary = policy_summary(root)
    if args.confirm_grant:
        grant = next((g for g in summary["grants"] if g["grant_hash"] == args.confirm_grant), None)
        if not grant or grant["status"] != "ready":
            raise ValueError("git_grant_not_confirmable")
        _human("CONFIRM", args.confirm_grant, {"project_key": summary["project_key"], "scope": grant})
        _confirm(root, args.confirm_grant)
        return {"status": "confirmed", "grant_hash": args.confirm_grant}
    if args.revoke_grant:
        _human("REVOKE", args.revoke_grant, {"project_key": summary["project_key"]})
        revoke(root, args.revoke_grant)
        return {"status": "revoked", "grant_hash": args.revoke_grant}
    if args.close_task:
        if not args.task_ref:
            raise ValueError("git_task_required")
        close_task(root, args.task_ref)
        return {"status": "closed", "task_ref": args.task_ref}
    if args.task_ref:
        trusted = trusted_grants(root, args.task_ref)
        for grant in summary["grants"]:
            grant["device_confirmed"] = grant["grant_hash"] in trusted
    return summary


def dispatch(args, output):
    try:
        result = execute(args)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        reason = str(exc)
        output({"status": "blocked", "error": reason if re.fullmatch(r"(seed|git)_[a-z_]+", reason) else "seed_input_invalid"})
        return 1
    output(result)
    return int(result["status"] in ("blocked", "failed"))

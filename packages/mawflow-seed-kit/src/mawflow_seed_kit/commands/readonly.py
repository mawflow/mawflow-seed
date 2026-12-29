"""Project-only read policy; Host/account operations remain with their owner."""


def readonly_allowed(args):
    if getattr(args, "execute", False):
        return False
    if args.area in {"version", "profile"}:
        return True
    area, command = args.area, getattr(args, "command", "")
    if area == "project" and command == "git-policy":
        return not any(getattr(args, k, False) for k in ("confirm_grant", "revoke_grant", "close_task"))
    if area == "project" and command == "repair-agents":
        return True
    if area == "project" and command == "init":
        return bool(args.plan and args.source == "package" and not args.template_version and not args.plan_file
                    and args.template == "mawflow-seed-kit")
    if area == "capabilities":
        return True
    if area == "project":
        if command == "governance":
            return args.governance_action in {"read", "context", "recall", "learning-report", "preview"}
        return command in {"doctor", "agents", "context", "verify", "hydrate"} or (
            command == "sources" and args.source_command == "inspect")
    return (area == "component" and command in {"list", "show", "doctor"}) or (
        area in {"subproject", "code-source"} and command == "list")

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .catalog import public_catalog
from .compiler import compile_project_definition
from .credential_doctor import scan_credentials
from .project_topology import inspect_deployment_targets
from .template import materialize_project
from .agent_context import export_agent_context, inspect_agent_readiness, render_agent_context
from .governance_service import ComponentGovernanceService


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mawflow-seed-kit")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("catalog")
    subparsers.add_parser("project", help="管理项目来源、组件拓扑和按需克隆")
    subparsers.add_parser("capabilities", help="列出当前 Kit 可执行的能力")
    subparsers.add_parser("component", help="注册、绑定和检查项目组件")
    standards = subparsers.add_parser("standards", help="六阶段规范导航、索引和任务声明")
    standards.add_argument("args", nargs=argparse.REMAINDER)
    components = subparsers.add_parser("components", help="组件详情与配置治理；保存不执行应用命令")
    actions = components.add_subparsers(dest="component_action", required=True)
    for action in ("list", "show", "preview", "confirm", "status", "recover", "cancel", "observe"):
        command = actions.add_parser(action)
        command.add_argument("--root", default=".")
        if action == "show":
            command.add_argument("key")
        if action == "preview":
            command.add_argument("--payload-file", required=True, help="包含 action、key、revision 的 JSON 文件")
        if action in {"confirm", "status", "recover", "cancel", "observe"}:
            command.add_argument("plan_key")
        if action == "confirm":
            command.add_argument("--confirm", required=True)
    doctor = subparsers.add_parser("doctor")
    doctor.add_argument("target_or_root", nargs="?", default=".")
    doctor.add_argument("root", nargs="?", default=".")
    doctor.add_argument("--include-source", action="store_true")
    doctor.add_argument("--fail-on-plaintext", action="store_true")
    context = subparsers.add_parser("context", help="导出有界、可追溯的共享任务上下文")
    context.add_argument("root", nargs="?", default=".")
    context.add_argument("--module", default="")
    context.add_argument("--agent", default="", help="显式身份 workbuddy（桌面）、workbuddy_cli（codebuddy / cbc）等，未知身份使用通用入口")
    context.add_argument("--task-kind", choices=["development", "review", "delivery", "governance"], default="development")
    context.add_argument("--max-chars", type=int, default=12000)
    context.add_argument("--workbuddy-preview", action="store_true", help="只预览可选原生入口和四个命令，不写文件")
    context.add_argument("--format", choices=["json", "markdown"], default="json")
    build = subparsers.add_parser("build")
    build.add_argument("root")
    build.add_argument("--project-key", required=True)
    build.add_argument("--name", required=True)
    build.add_argument("--profile", choices=["blank", "minimal", "service", "web-api"], default="blank")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "standards":
        from .standards import main as standards_main
        return standards_main(argv[1:])
    if argv and argv[0] in {"project", "component", "capabilities", "--read-only"}:
        from .commands.cli import main as project_main
        return project_main(argv, prog="mawflow-seed-kit")
    args = _parser().parse_args(argv)
    if args.command == "catalog":
        payload = public_catalog()
    elif args.command == "components":
        try:
            service = ComponentGovernanceService(args.root)
            if args.component_action in {"list", "show"}:
                payload = service.inspect(args.key if args.component_action == "show" else None)
            elif args.component_action == "preview":
                body = json.loads(Path(args.payload_file).read_text(encoding="utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("seed_component_payload_invalid")
                payload = service.preview(body)
            elif args.component_action == "confirm":
                payload = service.confirm(args.plan_key, args.confirm)
            elif args.component_action == "observe":
                payload = service.observe(args.plan_key)
            elif args.component_action == "cancel":
                payload = service.cancel(args.plan_key)
            else:
                payload = service.operation(args.plan_key, recover=args.component_action == "recover")
        except (ValueError, OSError) as exc:
            code = str(exc) if str(exc).startswith("seed_") else "seed_component_operation_failed"
            print(json.dumps({"status": "error", "error": code}))
            return 1
    elif args.command == "doctor":
        if args.target_or_root == "credentials":
            payload = scan_credentials(Path(args.root), include_source=args.include_source)
        elif args.target_or_root == "deployments":
            payload = inspect_deployment_targets(Path(args.root))
        elif args.target_or_root == "agents":
            payload = inspect_agent_readiness(Path(args.root))
        else:
            payload = compile_project_definition(Path(args.target_or_root))
    elif args.command == "context":
        if args.workbuddy_preview:
            from .agent_context import workbuddy_preview
            print(json.dumps(workbuddy_preview(args.root, native=True, commands=True), ensure_ascii=False, indent=2))
            return 0
        payload = export_agent_context(args.root, module_key=args.module, task_kind=args.task_kind, max_chars=args.max_chars, agent_name=args.agent)
        if args.format == "markdown":
            print(render_agent_context(payload))
            return 0
    else:
        payload = materialize_project(Path(args.root), project_key=args.project_key, name=args.name, profile=args.profile)
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    allowed = {"ready", "applied", "previewed", "rolled_back", "cancel_requested", "cancelled", "cancelled_source_retained"}
    if args.command == "doctor" and args.target_or_root == "credentials" and not args.fail_on_plaintext:
        allowed.add("unsafe")
    if args.command == "doctor" and payload.get("agent_readiness", {}).get("status") == "needs_attention":
        return 1
    return 0 if payload.get("status", "ready") in allowed else 1


if __name__ == "__main__":
    raise SystemExit(main())

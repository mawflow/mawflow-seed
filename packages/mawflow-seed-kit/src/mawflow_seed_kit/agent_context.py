"""Portable project bootstrap, bounded context, and independent agent readiness.

This module reads shared declarations only. It neither executes project commands
nor reads local bindings, credentials, source trees, or session transcripts.
"""
from __future__ import annotations

import hashlib
import codecs
from importlib.resources import files
import json
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

START = "<!-- mawflow:bootstrap:start -->"
END = "<!-- mawflow:bootstrap:end -->"
MAX_BYTES = 256 * 1024
FORBIDDEN_PARTS = {".git", ".local", ".ssh", ".workbuddy", ".codebuddy", ".codex", ".aws", "notes",
                   "archive", "node_modules", "runtime", "workspaces", "artifacts", "prompts", "payload"}
BOUNDARY = ("默认只读。未读完必读来源、正文有冲突或授权不明时停止相关写入。"
            "先核对本次授权、owned_paths、blocked_paths 和验证命令。"
            "不自动读取 prompts、归档、本机私有目录或凭据。记忆、缓存、临时文件和来源记录同受写入限制。"
            "本上下文不授予修改、外发、部署或接续权限。")


def agent_contract() -> dict[str, Any]:
    return json.loads(files("mawflow_seed_kit").joinpath("resources/agent-contract.v1.json").read_text(encoding="utf-8"))


def resolve_agent_adapter(agent_name: str = "") -> dict[str, str]:
    """Use explicit host identity only; unknown tools take the generic entry."""
    normalized = agent_name.strip().lower().replace("_", "-")
    aliases = {"claude code": "claude", "claude-code": "claude", "gemini cli": "gemini", "gemini-cli": "gemini", "cursor agent": "cursor", "cursor-agent": "cursor", "generic": "generic_ai", "generic-ai": "generic_ai"}
    aliases.update({"chatgpt": "chatgpt_web", "chatgpt web": "chatgpt_web", "chatgpt-web": "chatgpt_web", "github-web": "chatgpt_web"})
    aliases.update({"work buddy": "workbuddy", "work-buddy": "workbuddy", "workbuddy desktop": "workbuddy"})
    aliases.update(dict.fromkeys(("workbuddy cli", "workbuddy-cli", "workbuddy code cli", "workbuddy-code-cli",
                                  "codebuddy code", "codebuddy-code", "codebuddy-cli", "codebuddy cli",
                                  "codebuddy", "cbc"), "workbuddy_cli"))
    key = aliases.get(normalized, normalized)
    if key not in agent_contract()["adapters"]:
        key = "generic_ai"
    return {"agent": key, "entry_file": agent_contract()["adapters"][key]["file"], "resolution": "generic_fallback" if key == "generic_ai" else "explicit_identity"}


def _hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def _safe_path(root: Path, ref: str) -> Path:
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("seed_agent_ref_forbidden")
    relative = PurePosixPath(ref)
    parts = [part.lower() for part in relative.parts]
    if (not parts or relative.is_absolute() or ".." in parts or "\\" in ref or ":" in ref
            or any(part in FORBIDDEN_PARTS or "secret" in part or ".local." in part
                   or part.startswith(".env") or part.endswith((".key", ".pem", ".p12", ".pfx"))
                   for part in parts)):
        raise ValueError("seed_agent_ref_forbidden")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("seed_agent_symlink_forbidden")
    path.resolve().relative_to(root)
    return path


def _text(root: Path, ref: str) -> str:
    path = _safe_path(root, ref)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("seed_agent_source_too_large")
    return path.read_text(encoding="utf-8")


def _mapping(root: Path, ref: str) -> dict[str, Any]:
    value = yaml.safe_load(_text(root, ref))
    if not isinstance(value, dict):
        raise ValueError("seed_agent_mapping_required")
    return value


def _merge_missing(existing: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    result = dict(existing)
    for key, value in defaults.items():
        if key not in result:
            result[key] = value
        elif isinstance(value, dict) and isinstance(result[key], dict):
            result[key] = _merge_missing(result[key], value)
    return result


def upgrade_agent_entry(existing: dict[str, Any]) -> dict[str, Any]:
    """Add portable fields while retaining project extensions and legacy aliases."""
    result = _merge_missing(existing, agent_contract()["entry_defaults"])
    routes = result.get("task_routes")
    if isinstance(routes, dict) and isinstance(routes.get("governance"), list):
        required = "docs/standards/README.md"
        if required not in routes["governance"]:
            routes["governance"] = [*routes["governance"], required]
    result["schema_version"] = max(3, int(existing.get("schema_version") or 0))
    result["agent_protocol_version"] = 1
    for key, definition in agent_contract()["adapters"].items():
        adapter = result["tool_adapters"].setdefault(key, {})
        if adapter.get("status") == "planned_generated_adapter":
            adapter["status"] = "supported"
        if key == "cursor" and adapter.get("file") == ".cursor/rules/mawflow.md":
            adapter["file"] = "AGENTS.md"
        if key in ("workbuddy", "workbuddy_cli") and adapter.get("file") == "AGENTS.md":
            adapter["file"] = definition["file"]
        for field, value in definition.items():
            adapter.setdefault(field, value)
    return result


def _rules_by_id(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    indexed = {}
    if not isinstance(doc.get("rules", []), list):
        raise ValueError("seed_agent_rules_invalid")
    for rule in doc.get("rules", []):
        key = rule.get("id") if isinstance(rule, dict) else None
        if not isinstance(key, str) or not key.strip() or key != key.strip():
            raise ValueError("seed_agent_rule_id_invalid")
        if key in indexed:
            raise ValueError("seed_agent_rule_duplicate:" + key)
        indexed[key] = rule
    return indexed


def _rule_hash(rule: dict[str, Any]) -> str:
    return _hash(json.dumps(rule, ensure_ascii=False, sort_keys=True))


def upgrade_agent_rules(existing: dict[str, Any]) -> dict[str, Any]:
    result = dict(existing)
    result["schema_version"] = max(1, int(existing.get("schema_version") or 0))
    indexed = _rules_by_id(existing)
    contract = agent_contract()
    for key, rule in _rules_by_id(contract).items():
        known = contract.get("legacy_rule_hashes", {}).get(key, [])
        if key not in indexed or _rule_hash(indexed[key]) in known:
            indexed[key] = rule
    result["rules"] = list(indexed.values())
    return result


def workbuddy_preview(root: Path | str, *, native: bool = False, commands: bool = False) -> dict[str, Any]:
    """Propose optional project files only. Do not open private files or follow links."""
    project = Path(root).resolve(strict=True)
    found, unsafe, proposals = [], [], {}
    def occupied(ref: str) -> bool:
        path = project
        for part in PurePosixPath(ref).parts:
            path = path / part
            if path.is_symlink() or (path.exists() and path != project / ref and not path.is_dir()):
                unsafe.append(ref)
                return True
        if path.exists():
            found.append(ref)
            return True
        return False
    for ref in ("CODEBUDDY.md", ".codebuddy/CODEBUDDY.md", ".codebuddy/rules"):
        occupied(ref)
    if native and not (found or unsafe):
        proposals["CODEBUDDY.md"] = "先读取 [WORKBUDDY.md](WORKBUDDY.md)，按项目授权和共享入口执行。\n"
    for name, action in {"start": "按项目入口核对范围与资源", "audit": "只读审计，不写入记忆或文件",
                         "review": "独立复核实际差异与验证证据", "handoff": "按 CHATGPT_TO_AI.md 输出脱敏交接摘要"}.items():
        ref = f".codebuddy/commands/maw-{name}.md"
        if not occupied(ref) and commands:
            proposals[ref] = f"读取 WORKBUDDY.md，{action}。不扩大授权，不自动安装、提交、部署或记录记忆。\n"
    return {"status": "review_required" if found or unsafe else "shared_entry",
            "existing": found, "unsafe": unsafe, "proposals": proposals,
            "auto_discovery": "unverified", "entry": "WORKBUDDY.md"}


def bootstrap_block(adapter: str) -> str:
    contract = agent_contract()
    definition = contract["adapters"][adapter]
    if adapter in ("workbuddy", "workbuddy_cli"):
        return "\n".join([
            START, "# WorkBuddy 项目入口", "",
            "先读取 [AI_START_HERE.md](AI_START_HERE.md)、[入口表](.maw/agent-entry.yaml) 和 [共享规则](.maw/agent-rules.yaml)。",
            "本文件仅补充客户端操作方式。按任务读取项目、组件、模块和阶段权威。入口冲突或必读未完时保持只读，报告来源和待补项。",
            "只读不创建文件、记忆或来源记录。修改前核对授权、允许和禁止路径、可用命令及数据外发范围。不自动读取私有目录、prompts 或归档。",
            "", "## 桌面端 workbuddy",
            "确认当前文件夹和任务。若未发现入口，显式要求读取项目根的 WORKBUDDY.md。区分文件对话与代码开发。"
            "不替用户更改权限、模型或记忆设置。无法核验的后台行为标为未知。",
            "", "## 命令行 workbuddy_cli",
            "codebuddy 和 cbc 共用本入口。子目录执行先确认项目根。一次性任务关闭会话持久化，单独限制自动记忆、MCP 和工具。"
            "只读禁用 Edit、Write 与 Bash。不得把 Seed 身份传给客户端的 --agent，不擅自切换模型或账号。",
            "", "## 验收和交接",
            "核对实际文件差异、退出状态和测试证据。按 [跨工具交接](CHATGPT_TO_AI.md) 交付公开摘要。"
            "换工具新建轮次，重新核对输入、权限和未提交改动。禁止复制私人对话和凭据。生产者声明、独立复验、发布和真人验收分开记录。",
            END, "",
        ])
    load = "@AI_START_HERE.md" if definition["loader"] == "import" else "Read [AI_START_HERE.md](AI_START_HERE.md) before working in this project."
    web = []
    if definition["loader"] == "repository_links":
        web = [
            "",
            "## 从 GitHub 读取源码的网页 Agent",
            "本文件是用户显式指定的网页入口，不假定 ChatGPT Web 或连接器自动加载 AGENTS.md、@ 导入或隐藏目录。",
            "先记录 owner/repository、目标 branch/ref 与实际 commit SHA；所有引用固定到同一提交。连接器不能选择 ref 时说明实际读取范围与版本不确定性。",
            "打开 [通用规则](.maw/agent-rules.yaml)、[读取路由](.maw/agent-entry.yaml)、[项目](.maw/project.yaml)、[组件](.maw/components.yaml) 与 [模块](.maw/modules.yaml)，然后只读取当前任务相关文件。",
            "搜索片段不是完整源码；先获取文件正文。仓库无权限、文件缺失或内容截断时明确说明缺口，不猜测未读代码。",
            "只有读取能力时交付带路径和提交依据的分析、建议补丁与待执行验证。测试、提交、推送、部署必须有当前会话可用工具和真实结果才能标为完成。",
            "需要执行环境时按 [交接协议](CHATGPT_TO_AI.md) 交接仓库/ref/commit、目标、已读文件、允许路径、修改建议、验证命令和未验证项；不要索取或导出私钥与生产凭据。",
            "可选：有 CLI 的协作者运行 `mawflow-seed-kit context . --agent chatgpt-web --format markdown`，提供带来源和哈希的有界上下文。网页端无需安装 CLI、MCP、RTK 或 Skill。",
        ]
    return "\n".join([
        START,
        "# MAWflow Agent 入口",
        *(["WorkBuddy 桌面端和 CLI 请先读取 [WORKBUDDY.md](WORKBUDDY.md)，再按下列共享入口执行。"] if definition["file"] == "AGENTS.md" else []),
        load,
        "共享规则与项目事实以 `.maw/agent-entry.yaml`、`.maw/agent-rules.yaml` 为准。",
        "只读取本任务所需的模块和文档；先确认允许路径、禁止路径及验证命令。",
        "不自动读取 prompts、归档、本机私有目录；不提交秘密或无关改动。",
        "工具、Skill、MCP、RTK 均非读取项目规则的前置条件；已有授权按任务范围延续。",
        "本地开发按 docs/ai-coding/development-resources.md 检查资源与工作台/CLI，按需复用服务，跨项目重任务串行。",
        "任务开工、恢复、等待与结束按 docs/ai-coding/task-lifecycle.md 执行，清点并回收本任务资源，借用浏览器页面交还控制，未验证不得称已释放。",
        "浏览器测试按 docs/ai-coding/browser-test-plan.md 先验证当前宿主和控制能力；用户指定优先，默认标签对象/ID级控制。统一入口异常先核对支持的官方SDK标签入口，原生整窗仅兜底；同配置账号串行，隔离实测后并行。恢复与验收按 docs/ai-coding/browser-connection.md。",
        "完成时区分已修改、已验证、已发布与真人验收，列出未验证项。",
        "长期结论与缺口按 docs/ai-coding/document-source-capture.md 收录最小来源及回执；只读任务不写入。",
        "实际用户可见变化按 docs/ai-coding/update-notes.md 追加权威动态；默认100条，--all 保留全部已记录历史。",
        *web,
        END,
    ]) + "\n"


def merge_bootstrap(text: str, adapter: str) -> str:
    block = bootstrap_block(adapter)
    if START in text or END in text:
        if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
            raise ValueError("seed_agent_managed_block_ambiguous")
        before, rest = text.split(START, 1)
        _, after = rest.split(END, 1)
        return before + block.rstrip("\n") + after
    return block + ("\n" + text if text else "")


def portable_agent_files(root: Path | str) -> dict[str, str]:
    """Return reviewable proposals; never write files or overwrite custom prose."""
    project_root = Path(root).expanduser().resolve()
    proposed: dict[str, str] = {}
    for ref, transform in [(".maw/agent-entry.yaml", upgrade_agent_entry), (".maw/agent-rules.yaml", upgrade_agent_rules)]:
        path = _safe_path(project_root, ref)
        current = _mapping(project_root, ref) if path.exists() else {}
        updated = transform(current)
        proposed[ref] = _text(project_root, ref) if updated == current else yaml.safe_dump(updated, allow_unicode=True, sort_keys=False)
    for key, adapter in agent_contract()["adapters"].items():
        ref = adapter["file"]
        if ref in proposed or key == "generic_ai":
            continue
        path = _safe_path(project_root, ref)
        current = _text(project_root, ref) if path.exists() else ""
        proposed[ref] = merge_bootstrap(current, key)
        if ref == "AGENTS.md" and "docs/standards/README.md" not in proposed[ref]:
            from .entry_audit import standard_entries
            navigation = standard_entries(project_root)[ref].partition(END)[2].strip()
            proposed[ref] = proposed[ref].rstrip("\n") + "\n\n" + navigation + "\n"
    return proposed


def inspect_agent_readiness(root: Path | str) -> dict[str, Any]:
    project_root = Path(root).expanduser().resolve(strict=True)
    findings: list[dict[str, str]] = []
    sources: list[dict[str, str]] = []

    def report(code: str, ref: str, message: str, severity: str = "error") -> None:
        findings.append({"code": code, "source_ref": ref, "message": message, "severity": severity})

    def read(ref: str) -> str:
        try:
            text = _text(project_root, ref)
            if not text.strip():
                raise ValueError("empty")
            sources.append({"source_ref": ref, "content_hash": _hash(text)})
            return text
        except (OSError, UnicodeError, ValueError):
            report("seed_agent_source_invalid", ref, "入口引用必须是项目内非空、非链接的共享文件")
            return ""

    try:
        entry = yaml.safe_load(read(".maw/agent-entry.yaml")) or {}
        if not isinstance(entry, dict):
            raise ValueError("mapping")
    except (ValueError, yaml.YAMLError):
        entry = {}
    if entry.get("agent_protocol_version") != 1:
        report("seed_agent_protocol_upgrade_required", ".maw/agent-entry.yaml", "请通过 Seed 迁移预览补齐通用 Agent 协议；项目结构状态独立保留")
    read("AI_START_HERE.md")
    startup = entry.get("startup") or {}
    order = startup.get("recommended_order") if isinstance(startup, dict) else None
    if not isinstance(order, list) or not order:
        report("seed_agent_startup_missing", ".maw/agent-entry.yaml", "缺少启动读取顺序")
    else:
        for ref in order:
            if not isinstance(ref, str) or not ref.strip():
                report("seed_agent_startup_invalid", ".maw/agent-entry.yaml", "启动引用必须是非空路径")
            elif ref not in {"AGENTS.md", "AI_START_HERE.md", ".maw/agent-entry.yaml"}:
                read(ref)
    for key in ("facts", "protected_paths", "execution_contract"):
        if not isinstance(entry.get(key), dict) or not entry[key]:
            report("seed_agent_contract_missing", ".maw/agent-entry.yaml", f"缺少 {key} 契约")
    from .entry_audit import audit_routes, compare_entries, inspect_policy
    audit_routes(project_root, entry, report)
    if not isinstance(entry.get("agent_entry"), dict) or not all(
        entry["agent_entry"].get(k) == v for k, v in agent_contract()["entry_defaults"]["agent_entry"].items()
    ):
        report("seed_agent_entry_missing", ".maw/agent-entry.yaml", "项目入口映射不完整或已改变")
    execution = entry.get("execution_contract")
    if isinstance(execution, dict):
        defaults = agent_contract()["entry_defaults"]["execution_contract"]
        for name in ("task_lifecycle", "standards"):
            if name not in execution:
                continue  # Old projects remain explicitly not adopted.
            value, expected = execution[name], defaults.get(name, {})
            expected = dict(expected)
            if isinstance(value, dict):
                if name == "standards" and "execution_protocol" not in value:
                    for field in ("execution_protocol", "execution_policy", "plan", "report"):
                        expected.pop(field, None)
                if name == "task_lifecycle" and "preferred_protocol_revision" not in value:
                    expected.pop("preferred_protocol_revision", None)
            def valid_shape(actual, reference):
                if isinstance(reference, dict):
                    return isinstance(actual, dict) and all(k in actual and valid_shape(actual[k], v) for k, v in reference.items())
                if isinstance(reference, list):
                    return isinstance(actual, list) and all(item in actual for item in reference)
                if isinstance(reference, bool):
                    return type(actual) is bool and actual == reference
                if isinstance(reference, int):
                    return type(actual) is int and actual == reference
                return type(actual) is type(reference) and (bool(actual.strip()) if isinstance(actual, str) else True)
            if not valid_shape(value, expected):
                report("seed_agent_nested_contract_invalid", ".maw/agent-entry.yaml", f"{name} 契约结构或必需字段无效")
            elif isinstance(value, dict):
                if value.get("schema") != expected.get("schema"):
                    report("seed_agent_nested_schema_invalid", ".maw/agent-entry.yaml", f"{name} schema 不匹配")
                if value.get("policy"):
                    read(value["policy"])
    drift = []
    try:
        rules_doc = yaml.safe_load(read(".maw/agent-rules.yaml")) or {}
        present = _rules_by_id(rules_doc)
        contract = agent_contract()
        for rule in contract["rules"]:
            found = present.get(rule["id"], {})
            if not str(found.get("summary") or "").strip():
                report("seed_agent_rule_missing", ".maw/agent-rules.yaml", f"缺少通用规则 {rule['id']}")
            elif found != rule:
                previous = contract.get("legacy_rule_hashes", {}).get(rule["id"], [])
                drift.append({"id": rule["id"], "current": _rule_hash(found), "expected": _rule_hash(rule),
                              "known_previous": previous, "protocol_version": contract["protocol_version"],
                              "resolution": "upgrade_available" if _rule_hash(found) in previous else "manual_review"})
                report("seed_agent_rule_drift", ".maw/agent-rules.yaml", f"请复核项目与受管规则差异 {rule['id']}")
    except ValueError as exc:
        report(str(exc).split(":")[0], ".maw/agent-rules.yaml", str(exc))
    except (AttributeError, TypeError, yaml.YAMLError):
        report("seed_agent_rules_invalid", ".maw/agent-rules.yaml", "通用规则格式无效")
    adapters: dict[str, Any] = {}
    for key, definition in agent_contract()["adapters"].items():
        ref = definition["file"]
        text = read(ref)
        valid = bool(text)
        declared = entry.get("tool_adapters")
        declared = declared.get(key) if isinstance(declared, dict) else None
        if not isinstance(declared, dict) or any(declared.get(field) != definition[field] for field in ("file", "loader")):
            valid = False
            report("seed_agent_adapter_declaration_invalid", ".maw/agent-entry.yaml", f"工具入口声明不匹配：{key}")
        if key != "generic_ai" and (
            text.count(START) != 1 or text.count(END) != 1 or bootstrap_block(key).strip() not in text
        ):
            valid = False
            report("seed_agent_adapter_drift", ref, "工具入口缺失或生成块漂移；通过受控迁移保留人工内容并更新入口")
        adapters[key] = {"file": ref, "static_status": "ready" if valid else "needs_attention", "runtime_status": "unverified"}
    differences = compare_entries(project_root)
    if any(d["classification"] == "missing_navigation" for d in differences["differences"]):
        report("seed_agent_navigation_missing", "AGENTS.md", "缺少六阶段规范导航")
    policy = inspect_policy(project_root)
    if policy["status"] == "blocked":
        report("seed_git_policy_invalid", ".maw/git-policy.yaml", "Git 授权依据缺失或冲突，暂停相关动作")
    return {
        "schema": "mawflow.agent_readiness.v1",
        "entry_audit": differences,
        "git_policy": policy,
        "status": "ready" if not findings else "needs_attention",
        "protocol_version": entry.get("agent_protocol_version"),
        "evidence_level": "static_contract",
        "runtime_verified": False,
        "rule_drift": drift,
        "workbuddy": workbuddy_preview(project_root),
        "adapters": adapters,
        "issues": findings,
        "sources": sources,
        "capability_tiers": agent_contract()["capability_tiers"],
    }


def execution_readiness(root: Path | str) -> dict[str, Any]:
    """Read the actual bounded authorities and bind their hashes, never infer a grant."""
    project = Path(root).resolve(strict=True)
    check = inspect_agent_readiness(project)
    issues = [issue["code"] for issue in check["issues"] if issue["code"] != "seed_git_policy_invalid"]
    issues.extend("entry_review:" + d["source_ref"] for d in check["entry_audit"]["differences"]
                  if d["requires_review"])
    sources = {s["source_ref"]: s["content_hash"] for s in check["sources"]}
    entry = _mapping(project, ".maw/agent-entry.yaml")
    routes = entry.get("task_routes")
    if isinstance(routes, dict):
        for key in ("development", "delivery", "standards"):
            for ref in routes[key] if isinstance(routes.get(key), list) else []:
                try:
                    sources[ref] = _hash(_text(project, ref))
                except (OSError, ValueError, TypeError):
                    issues.append("seed_agent_required_source_invalid")
    if check["git_policy"]["status"] != "not_adopted":
        for ref in ("docs/ai-coding/git-policy.md", ".maw/testing.yaml"):
            try:
                sources[ref] = _hash(_text(project, ref))
            except (OSError, ValueError):
                issues.append("seed_agent_required_source_invalid")
    return {"status": "blocked" if issues else "ready", "issues": issues,
            "fingerprint": _hash(json.dumps([sources, check["git_policy"].get("policy_hash")], sort_keys=True))}


def export_agent_context(root: Path | str, *, module_key: str = "", task_kind: str = "development", max_chars: int = 12000, agent_name: str = "") -> dict[str, Any]:
    """Export safe shared metadata and bounded task docs; local overlays stay private."""
    if not 1000 <= max_chars <= 50000:
        raise ValueError("seed_agent_context_budget_invalid")
    project_root = Path(root).expanduser().resolve(strict=True)
    contract = agent_contract()
    if task_kind not in contract["task_kinds"]:
        raise ValueError("seed_agent_task_kind_invalid")
    entry = _mapping(project_root, ".maw/agent-entry.yaml")
    project = _mapping(project_root, ".maw/project.yaml").get("project") or {}
    modules = _mapping(project_root, ".maw/modules.yaml").get("modules") or []
    selected = [item for item in modules if isinstance(item, dict) and item.get("key") == module_key] if module_key else []
    if module_key and not selected:
        raise ValueError("seed_agent_module_not_found")
    readiness = inspect_agent_readiness(project_root)
    audit = readiness["entry_audit"]
    adapter = resolve_agent_adapter(agent_name)
    refs = [".maw/agent-context.md", ".maw/agent-rules.yaml"]
    if adapter["agent"] in ("workbuddy", "workbuddy_cli"):
        refs.insert(0, adapter["entry_file"])
    routes = entry.get("task_routes") or {}
    route = routes.get(task_kind) if isinstance(routes, dict) else None
    if isinstance(route, list) and all(isinstance(ref, str) for ref in route):
        refs.extend(route)
    if readiness["git_policy"].get("grants") or (task_kind == "delivery" and readiness["git_policy"]["status"] != "not_adopted"):
        refs.append("docs/ai-coding/git-policy.md")
    # Export the same review references to every adapter. Never interpret free
    # prose as policy or echo arbitrary adapter contents into a remote session.
    review = [d for d in audit["differences"] if d["requires_review"]]
    # Reserve the first slices for entry and task authorities. A selected
    # module is still required, even when the budget runs out before it.
    authorities = set(refs)
    deferred_refs = []
    for module in selected:
        if module.get("doc"):
            _safe_path(project_root, module["doc"])
            summary_ref = module.get("ai_doc") or str(PurePosixPath(module["doc"]).with_name("ai-context.md"))
            if _safe_path(project_root, summary_ref).is_file():
                refs.append(summary_ref)
                deferred_refs.append({"source_ref": module["doc"], "reason": "history_on_demand"})
            else:
                refs.append(module["doc"])
    required_refs = list(dict.fromkeys(refs))
    documents: list[dict[str, Any]] = []
    omitted: list[dict[str, str]] = []
    remaining = max_chars - len(BOUNDARY)
    ordered_refs = required_refs
    pending_required_reads = [
        {"source_ref": d["source_ref"], "reason": "entry_review", "next_offset_chars": 0}
        for d in review
    ]
    for issue in readiness["issues"]:
        pending_required_reads.append({"source_ref": issue["source_ref"], "reason": issue["code"], "next_offset_chars": 0})
    for position, ref in enumerate(ordered_refs):
        path = _safe_path(project_root, ref)
        if remaining <= 0:
            omitted.append({"source_ref": ref, "reason": "budget"})
            if ref in required_refs:
                pending_required_reads.append({"source_ref": ref, "reason": "budget", "next_offset_chars": 0})
            continue
        try:
            if not path.is_file():
                raise FileNotFoundError(ref)
            source_bytes = path.stat().st_size
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES)
            source_truncated = source_bytes > len(raw)
            if any(d["source_ref"] == ref for d in review):
                omitted.append({"source_ref": ref, "reason": "entry_review"})
                continue
            text = codecs.getincrementaldecoder("utf-8")().decode(raw, final=not source_truncated)
            if not text.strip():
                omitted.append({"source_ref": ref, "reason": "empty"})
                pending_required_reads.append({"source_ref": ref, "reason": "empty", "next_offset_chars": 0})
                continue
        except FileNotFoundError:
            omitted.append({"source_ref": ref, "reason": "not_configured"})
            if ref in required_refs:
                pending_required_reads.append({"source_ref": ref, "reason": "not_configured", "next_offset_chars": 0})
            continue
        # Fairly reserve space for later mandatory authorities. A long module
        # history can no longer evict the actual task rules.
        later_required = sum(item in authorities for item in ordered_refs[position + 1:])
        allowance = remaining // (later_required + 1) if ref in authorities else remaining
        content = text[:allowance]
        documents.append({"source_ref": ref, "content_hash": _hash(text), "content": content,
                          "truncated": source_truncated or len(content) < len(text),
                          "hash_scope": "read_prefix" if source_truncated else "full_source",
                          "source_bytes": source_bytes, "read_bytes": len(raw)})
        remaining -= len(content)
        if ref in required_refs and (source_truncated or len(content) < len(text)):
            pending_required_reads.append({"source_ref": ref, "reason": "truncated", "next_offset_chars": len(content)})
    return {
        "schema": "mawflow.agent_context.v1",
        "entry_audit": audit,
        "git_policy": readiness["git_policy"],
        "agent_status": readiness["status"],
        "boundary": BOUNDARY,
        "authorization_granted": False,
        "write_ready": False,
        "required_reads_complete": not pending_required_reads,
        "adapter": adapter,
        "project": {key: project.get(key, "") for key in ("key", "name", "type")},
        "task_kind": task_kind,
        "module_key": module_key,
        "module": [{key: item[key] for key in ("key", "name", "doc", "owned_paths", "source_paths", "blocked_paths") if key in item} for item in selected],
        "documents": documents,
        "omitted": omitted,
        "required_refs": required_refs,
        "included_authorities": [d["source_ref"] for d in documents if d["source_ref"] in required_refs and not d["truncated"]],
        "pending_required_reads": pending_required_reads,
        "context_status": "needs_required_reads" if pending_required_reads else "complete",
        "deferred_refs": deferred_refs,
        "content_chars": max_chars - remaining,
        "max_chars": max_chars,
        "local_overlays_included": False,
        "provenance": "shared_project_files",
    }


def read_required_slice(root: Path | str, payload: dict[str, Any], ref: str, *, limit: int = 4000) -> dict[str, Any]:
    """Only resume a previously bounded authority after checking the route and full hash."""
    if not 1 <= limit <= 50000:
        raise ValueError("seed_agent_context_budget_invalid")
    project = Path(root).resolve(strict=True)
    current = export_agent_context(project, task_kind=payload["task_kind"], max_chars=payload["max_chars"],
                                   module_key=payload["module_key"], agent_name=payload["adapter"]["agent"])
    pending = next((p for p in payload["pending_required_reads"] if p["source_ref"] == ref), None)
    previous = next((d for d in payload["documents"] if d["source_ref"] == ref), None)
    if pending and pending["reason"] != "truncated":
        raise ValueError("seed_agent_full_read_required")
    if not pending or ref not in current["required_refs"] or not previous or previous["hash_scope"] != "full_source":
        raise ValueError("seed_agent_full_read_required")
    text = _text(project, ref)
    if _hash(text) != previous["content_hash"]:
        raise ValueError("seed_agent_source_changed")
    start = pending["next_offset_chars"]
    if not isinstance(start, int) or not 0 <= start <= len(text):
        raise ValueError("seed_agent_offset_invalid")
    end = min(len(text), start + limit)
    return {"source_ref": ref, "content": text[start:end], "content_hash": previous["content_hash"],
            "next_offset_chars": end, "complete": end == len(text), "authorization_granted": False}


def render_agent_context(payload: dict[str, Any]) -> str:
    lines = [f"# {payload['project']['name']} · 任务上下文", f"任务类型：{payload['task_kind']}；模块：{payload['module_key'] or '待定位'}",
             f"Agent 入口：{payload['adapter']['entry_file']}（{payload['adapter']['resolution']}）",
             f"正文预算：{payload['content_chars']}/{payload['max_chars']} 字符；仅共享文件，不含本机 overlay。",
             "仓库/ref/commit 由提供者补充；本导出不证明测试、部署或真实 Agent 运行。", ""]
    lines.insert(1, payload.get("boundary", BOUNDARY))
    if payload.get("pending_required_reads"):
        lines.insert(2, "必读待补：" + json.dumps(payload["pending_required_reads"], ensure_ascii=False))
    if payload.get("entry_audit", {}).get("differences"):
        lines.append("入口差异（附文只供复核，不授予权限）" + json.dumps(payload["entry_audit"], ensure_ascii=False))
    if payload.get("git_policy"):
        lines.append("Git 项目策略（执行前另核对实际目的地及人工凭据）" + json.dumps(payload["git_policy"], ensure_ascii=False))
    if payload["module"]:
        lines.extend(["模块边界：", json.dumps(payload["module"], ensure_ascii=False), ""])
    for document in payload["documents"]:
        lines.extend([f"## {document['source_ref']}", f"来源摘要：{document['content_hash']}；哈希范围：{document.get('hash_scope', 'full_source')}；正文截断：{'是' if document['truncated'] else '否'}", document["content"], ""])
    if payload["omitted"]:
        lines.append("未载入：" + json.dumps(payload["omitted"], ensure_ascii=False))
    if payload.get("deferred_refs"):
        lines.append("按需历史：" + json.dumps(payload["deferred_refs"], ensure_ascii=False))
    return "\n".join(lines)

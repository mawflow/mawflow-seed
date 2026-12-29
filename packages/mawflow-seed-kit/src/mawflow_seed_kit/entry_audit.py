"""Compare the installed entry contract without publishing local prose."""
from __future__ import annotations

from importlib.resources import files
from pathlib import Path
import re
import yaml

from .agent_context import START, END, _hash, _mapping, _safe_path, _text, agent_contract
from .catalog import SEED_VERSION


def inspect_policy(root):
    try:
        path = _safe_path(root, ".maw/git-policy.yaml")
        if not path.exists():
            return {"status": "not_adopted", "issues": [], "grants": []}
        from .git_policy import policy_summary
        return policy_summary(root)
    except (OSError, ValueError, TypeError, yaml.YAMLError):
        return {"status": "blocked", "issues": ["invalid_git_policy"], "grants": []}


def audit_routes(root, entry, report):
    contract = agent_contract()["entry_defaults"]
    policy = entry.get("git_policy")
    if not isinstance(policy, dict) or any(policy.get(k) != v for k, v in contract["git_policy"].items()):
        report("seed_git_policy_reference_invalid", ".maw/agent-entry.yaml", "缺少 Git 项目策略引用，不能推断交付权限")
    routes = entry.get("task_routes")
    for key in contract["task_routes"]:
        refs = routes.get(key) if isinstance(routes, dict) else None
        required = "docs/standards/README.md"
        if (not isinstance(refs, list) or not refs or len(refs) > 64
                or (key in ("governance", "standards") and required not in refs)):
            report("seed_agent_route_missing", ".maw/agent-entry.yaml", "请补齐任务读取路由 " + key)
            continue
        for ref in refs:
            try:
                path = _safe_path(root, ref)
                if not path.is_file() or not path.stat().st_size:
                    raise ValueError("missing")
            except (OSError, TypeError, ValueError):
                report("seed_agent_route_invalid", ".maw/agent-entry.yaml", "任务路由不可读 " + key)
                break


def _authority(root, path):
    try:
        return _mapping(root, path)
    except (OSError, ValueError, yaml.YAMLError):
        return {}


def standard_entries(root: Path) -> dict[str, str]:
    project = _authority(root, ".maw/project.yaml").get("project")
    project = project if isinstance(project, dict) else {}
    source = files("mawflow_seed_kit").joinpath("template")
    result = {}
    for ref in dict.fromkeys(d["file"] for d in agent_contract()["adapters"].values()):
        text = source.joinpath(ref).read_text(encoding="utf-8")
        for field in ("key", "name"):
            text = text.replace("__PROJECT_" + field.upper() + "__", str(project.get(field) or ""))
        result[ref] = text
    return result


def compare_entries(root: Path) -> dict:
    version = _authority(root, ".maw/seed.lock").get("seed_version")
    matched = version == SEED_VERSION
    items = []
    for ref, original in standard_entries(root).items():
        try:
            current = _text(root, ref)
        except (OSError, ValueError):
            current = ""
        if original == current:
            continue
        expected = original.partition(END)[2].strip()
        tail = current.partition(END)[2].strip()
        if START not in original:
            extra = current
            kind = "custom_entry"
        elif current and START not in current and END not in current:
            extra, kind = current, "unmanaged_entry"
        elif current.count(START) != 1 or current.count(END) != 1 or current.index(START) > current.index(END):
            extra, kind = "", "ambiguous_or_missing"
        else:
            extra = current.partition(START)[0].strip() + "\n" + tail.removeprefix(expected).strip()
            if expected and expected not in tail and "docs/standards/README.md" not in tail:
                kind = "missing_navigation"
            else:
                kind = "project_extension" if extra.strip() else "managed_drift"
        flags = []
        if re.search(r"(?i)\b(?:push|commit|force.push)\b|推送|强推|提交权限", extra):
            flags.append("delivery_instruction")
        if re.search(r"(?i)\b(?:master|main)\b", extra) and flags:
            flags.append("release_branch_reference")
        items.append({"source_ref": ref, "classification": kind, "signals": flags,
                      "requires_review": bool(flags) or kind in ("missing_navigation", "ambiguous_or_missing"),
                      "content_hash": _hash(current), "template_hash": _hash(original)})
    review = [item["source_ref"] for item in items if item["requires_review"]]
    instructions = [item["source_ref"] for item in items if "delivery_instruction" in item["signals"]]
    return {"review_status": "review_required" if review else "clear", "review_refs": review,
            "possible_conflicts": instructions if len(instructions) > 1 else [],
            "comparison": "locked_template" if matched else "installed_reference_only",
            "kit_version": SEED_VERSION, "locked_version": version if isinstance(version, str) else None,
            "differences": items, "authorization_granted": False}


def bounded_entry_issues(entry, rules, texts):
    """Check only the declarations already admitted by a Host file budget."""
    from .agent_context import _rules_by_id, bootstrap_block

    contract = agent_contract()
    defaults = contract["entry_defaults"]
    problems = set()
    for section in ("agent_entry", "git_policy"):
        value = entry.get(section)
        if not isinstance(value, dict) or any(value.get(k) != v for k, v in defaults[section].items()):
            problems.add(section)
    routes = entry.get("task_routes")
    for kind in defaults["task_routes"]:
        refs = routes.get(kind) if isinstance(routes, dict) else None
        if (not isinstance(refs, list) or not 1 <= len(refs) <= 64
                or not all(isinstance(r, str) and r.strip() for r in refs)
                or (kind in ("governance", "standards") and "docs/standards/README.md" not in refs)):
            problems.add("task_routes." + kind)
    try:
        indexed = _rules_by_id(rules)
        problems.update(rule["id"] for rule in contract["rules"] if indexed.get(rule["id"]) != rule)
    except (ValueError, TypeError, AttributeError):
        problems.add("agent_rules")
    for key, definition in contract["adapters"].items():
        name = definition["file"]
        text = texts.get(name, "")
        declared = entry.get("tool_adapters")
        value = declared.get(key) if isinstance(declared, dict) else None
        if not isinstance(value, dict) or any(value.get(k) != definition[k] for k in ("file", "loader")):
            problems.add("tool_adapters." + key)
        if not text or (key != "generic_ai" and (text.count(START) != 1 or text.count(END) != 1
                                                or bootstrap_block(key).strip() not in text)):
            problems.add(name)
    if "docs/standards/README.md" not in texts.get("AGENTS.md", ""):
        problems.add("standards_navigation")
    return sorted(problems)

from __future__ import annotations

from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/mawflow-seed-kit/src"))
from mawflow_seed_kit import (  # noqa: E402
    apply_migration_plan, compile_project_definition, export_agent_context,
    inspect_agent_readiness, materialize_project, plan_migration, rollback_migration,
)
from mawflow_seed_kit.agent_context import portable_agent_files, resolve_agent_adapter  # noqa: E402


@pytest.mark.parametrize("name,expected", [("codex", "AGENTS.md"), ("Claude Code", "CLAUDE.md"), ("gemini-cli", "GEMINI.md"), ("ChatGPT Web", "CHATGPT.md"), ("", "AI_START_HERE.md"), ("unrecognized-agent", "AI_START_HERE.md")])
def test_explicit_agent_entries_and_unknown_agent_fallback(name: str, expected: str) -> None:
    assert resolve_agent_adapter(name)["entry_file"] == expected


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    materialize_project(root, project_key="portable", name="可迁移项目")
    return root


def test_materialized_bootstrap_supports_all_adapters_without_plugins(project: Path) -> None:
    status = inspect_agent_readiness(project)
    assert status["status"] == "ready", status["issues"]
    assert set(status["adapters"]) == {"codex", "claude", "gemini", "cursor", "workbuddy", "workbuddy_cli", "generic_ai", "chatgpt_web"}
    assert status["runtime_verified"] is False
    assert all(item["static_status"] == "ready" for item in status["adapters"].values())
    assert "@AI_START_HERE.md" in (project / "CLAUDE.md").read_text()
    assert "@AI_START_HERE.md" in (project / "GEMINI.md").read_text()
    assert compile_project_definition(project)["agent_readiness"]["status"] == "ready"


@pytest.mark.parametrize("name", ["WorkBuddy", "WORKBUDDY", "work-buddy", "Work Buddy", "WorkBuddy Desktop"])
def test_workbuddy_uses_shared_entry_without_a_second_rules_file(project: Path, name: str) -> None:
    payload = export_agent_context(project, agent_name=name, max_chars=12000)
    assert payload["adapter"] == {"agent": "workbuddy", "entry_file": "WORKBUDDY.md", "resolution": "explicit_identity"}
    assert not (project / "CODEBUDDY.md").exists()
    assert inspect_agent_readiness(project)["runtime_verified"] is False
    entry = yaml.safe_load((project / ".maw/agent-entry.yaml").read_text())
    for key in ("seed_lock", "template_source"):
        assert (project / entry["facts"][key]).is_file()


def test_workbuddy_migration_preserves_shared_custom_instructions(project: Path) -> None:
    path = project / "WORKBUDDY.md"
    path.write_text(path.read_text() + "\n团队自定义规则必须保留。\n")
    first = portable_agent_files(project)
    for ref, text in first.items():
        (project / ref).write_text(text)
    assert "团队自定义规则必须保留。" in path.read_text()
    assert "WORKBUDDY.md" in (project / "AGENTS.md").read_text()
    assert portable_agent_files(project) == first


@pytest.mark.parametrize("ref", ["AGENTS.md", "WORKBUDDY.md", "CLAUDE.md", "GEMINI.md", "CHATGPT.md", "AI_START_HERE.md", ".maw/agent-entry.yaml", ".maw/agent-rules.yaml"])
def test_missing_or_empty_bootstrap_never_reports_agent_ready(project: Path, ref: str) -> None:
    (project / ref).write_text("")
    assert inspect_agent_readiness(project)["status"] == "needs_attention"


def test_empty_entry_is_detected_independently_of_project_structure(project: Path) -> None:
    (project / ".maw/agent-entry.yaml").write_text("schema_version: 2\nagent_entry: {}\n")
    projection = compile_project_definition(project)
    assert projection["status"] == "ready"
    assert projection["agent_readiness"]["status"] == "needs_attention"


def test_migration_preserves_custom_rules_and_adapter_text_and_rolls_back(project: Path, tmp_path: Path) -> None:
    (project / "CLAUDE.md").write_text("# 团队规则\n必须运行实际集成测试。\n")
    (project / ".maw/agent-entry.yaml").write_text("schema_version: 2\nagent_entry:\n  start_here: AI_START_HERE.md\ncustom_team: retained\n")
    original = {str(p.relative_to(project)): p.read_bytes() for p in project.rglob("*") if p.is_file()}
    public, private = plan_migration(project)
    result = apply_migration_plan(project, private, public["confirmation_required"], backup_root=tmp_path / "backups")
    assert "必须运行实际集成测试" in (project / "CLAUDE.md").read_text()
    assert yaml.safe_load((project / ".maw/agent-entry.yaml").read_text())["custom_team"] == "retained"
    assert inspect_agent_readiness(project)["status"] == "ready"
    assert all((project / ref).read_text() == text for ref, text in portable_agent_files(project).items())
    # The existing migration rollback verifies post-apply hashes before restoring.
    assert result["status"] == "applied"
    assert original["CLAUDE.md"] != (project / "CLAUDE.md").read_bytes()
    rollback = rollback_migration(project, plan_key=result["plan_key"], confirmation=result["rollback_confirmation"], backup_root=tmp_path / "backups")
    assert rollback["status"] == "rolled_back"
    assert {str(p.relative_to(project)): p.read_bytes() for p in project.rglob("*") if p.is_file()} == original


def test_context_is_bounded_and_only_loads_the_selected_module(project: Path) -> None:
    (project / "docs/selected.md").write_text("选中模块的真实说明" * 2000)
    (project / "docs/unselected.md").write_text("DO_NOT_LOAD")
    (project / ".maw/modules.yaml").write_text(yaml.safe_dump({"modules": [
        {"key": "selected", "doc": "docs/selected.md"},
        {"key": "unselected", "doc": "docs/unselected.md"},
    ]}))
    payload = export_agent_context(project, module_key="selected", max_chars=4000)
    assert payload["content_chars"] <= 4000
    assert all(item["source_ref"] != "docs/unselected.md" for item in payload["documents"])
    assert all(item["content_hash"].startswith("sha256:") for item in payload["documents"])
    assert payload["local_overlays_included"] is False


@pytest.mark.parametrize("ref", [".local/private.md", "../outside.md", ".ssh/key", "prompts/task.md", "docs/archive/task.md"])
def test_context_rejects_private_or_manual_only_references(project: Path, ref: str) -> None:
    (project / ".maw/modules.yaml").write_text(yaml.safe_dump({"modules": [{"key": "unsafe", "doc": ref}]}))
    with pytest.raises(ValueError, match="seed_agent_ref_forbidden"):
        export_agent_context(project, module_key="unsafe")


def test_context_rejects_symlinked_parent(project: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "context.md").write_text("private")
    (project / "linked").symlink_to(outside, target_is_directory=True)
    (project / ".maw/modules.yaml").write_text(yaml.safe_dump({"modules": [{"key": "unsafe", "doc": "linked/context.md"}]}))
    with pytest.raises(ValueError, match="seed_agent_symlink_forbidden"):
        export_agent_context(project, module_key="unsafe")


def test_damaged_managed_adapter_block_requires_review(project: Path) -> None:
    (project / "CLAUDE.md").write_text("<!-- mawflow:bootstrap:start -->\nmissing end")
    with pytest.raises(ValueError, match="seed_agent_managed_block_ambiguous"):
        portable_agent_files(project)


def test_web_adapter_links_resolve_in_materialized_project(project: Path) -> None:
    import re
    text = (project / "CHATGPT.md").read_text()
    for ref in re.findall(r"\]\(([^)]+)\)", text):
        assert (project / ref).is_file(), ref
    assert "commit SHA" in text
    assert "只读" in text or "只有读取能力" in text
    assert "不假定" in text
    assert "CHATGPT.md" in (project / "README.md").read_text()


def test_mismatched_declared_adapter_fails_readiness(project: Path) -> None:
    path = project / ".maw/agent-entry.yaml"
    entry = yaml.safe_load(path.read_text())
    entry["tool_adapters"]["claude"]["file"] = "WRONG.md"
    path.write_text(yaml.safe_dump(entry))
    assert inspect_agent_readiness(project)["status"] == "needs_attention"


def test_agent_upgrade_preserves_newer_project_schemas(project: Path) -> None:
    path = project / ".maw/modules.yaml"
    path.write_text(path.read_text().replace("schema_version: 2", "schema_version: 3"))
    public, _ = plan_migration(project)
    assert all(item["source_ref"] != ".maw/modules.yaml" for item in public["writes"])


@pytest.mark.parametrize("name", ["WorkBuddy CLI", "WorkBuddy Code CLI", "CodeBuddy Code", "codebuddy", "cbc", "codebuddy_cli", "codebuddy_code", "workbuddy_cli"])
def test_distinct_cli_adapter(name):
    assert resolve_agent_adapter(name) == {"agent": "workbuddy_cli", "entry_file": "WORKBUDDY.md", "resolution": "explicit_identity"}


def test_duplicate_or_changed_authority_requires_review(project):
    path = project / ".maw/agent-rules.yaml"
    rules = yaml.safe_load(path.read_text())
    rules["rules"][0]["summary"] = "Team policy"
    path.write_text(yaml.safe_dump(rules))
    assert "Team policy" in portable_agent_files(project)[".maw/agent-rules.yaml"]
    assert inspect_agent_readiness(project)["rule_drift"][0]["resolution"] == "manual_review"
    rules["rules"].append(rules["rules"][0])
    path.write_text(yaml.safe_dump(rules))
    assert inspect_agent_readiness(project)["status"] == "needs_attention"
    with pytest.raises(ValueError, match="duplicate"):
        portable_agent_files(project)


def test_pending_context_preserves_non_grant_and_rechecks_source(project):
    from mawflow_seed_kit.agent_context import render_agent_context, read_required_slice
    payload = export_agent_context(project, max_chars=1000, agent_name="cbc")
    assert not payload["write_ready"] and not payload["authorization_granted"]
    assert "只读" in render_agent_context(payload).split("## ")[0]
    assert "必读待补" in render_agent_context(payload).split("## ")[0]
    pending = payload["pending_required_reads"][0]
    ref = pending["source_ref"]
    expected = (project / ref).read_text()
    assert read_required_slice(project, payload, ref)["content"] == expected[pending["next_offset_chars"]:][:4000]
    (project / ref).write_text(expected + "changed")
    with pytest.raises(ValueError, match="changed"):
        read_required_slice(project, payload, ref)


def test_optional_native_preview_is_non_destructive(project):
    from mawflow_seed_kit.agent_context import workbuddy_preview
    assert not workbuddy_preview(project)["proposals"]
    assert len(workbuddy_preview(project, native=True, commands=True)["proposals"]) == 5
    (project / "CODEBUDDY.md").write_text("Team policy")
    assert "CODEBUDDY.md" not in workbuddy_preview(project, native=True)["proposals"]
    assert inspect_agent_readiness(project)["workbuddy"]["status"] == "review_required"
    assert (project / "CODEBUDDY.md").read_text() == "Team policy"
    assert not (project / ".codebuddy").exists()


def test_legacy_workbuddy_migration_and_personal_rules(project):
    entry_path = project / ".maw/agent-entry.yaml"
    entry = yaml.safe_load(entry_path.read_text())
    entry["tool_adapters"].pop("workbuddy_cli")
    entry["tool_adapters"]["workbuddy"]["file"] = "AGENTS.md"
    entry_path.write_text(yaml.safe_dump(entry))
    path = project / "WORKBUDDY.md"
    path.write_text("# Personal scope\n")
    proposed = portable_agent_files(project)
    for name, text in proposed.items():
        (project / name).write_text(text)
    assert inspect_agent_readiness(project)["status"] == "ready"
    assert portable_agent_files(project) == proposed
    assert "# Personal scope" in path.read_text()
    assert not (project / "CODEBUDDY.md").exists()


def test_preview_does_not_follow_parent_link(project, tmp_path):
    from mawflow_seed_kit.agent_context import workbuddy_preview
    (project / ".codebuddy").symlink_to(tmp_path, target_is_directory=True)
    preview = workbuddy_preview(project, native=True, commands=True)
    assert preview["status"] == "review_required" and preview["unsafe"]
    assert preview["proposals"] == {}


def test_known_legacy_browser_summary_versus_team_change(project):
    from mawflow_seed_kit.agent_context import upgrade_agent_rules
    old = {"id": "browser_connection_recovery", "severity": "required",
           "summary": "浏览器操作先按 docs/ai-coding/browser-connection.md 读取当前工具文档；用户指定优先，否则优先健康官方入口。按加载、发现、原生连接、网络与页面分层定位，JS重置不替代MCP重连；保留官方命令、权限、可信登记与连接上下文，真实开页/点击/刷新/截图后才称恢复，本机配置不传播。"}
    assert upgrade_agent_rules({"rules": [old]})["rules"][0] != old
    custom = dict(old, owner="team")
    assert upgrade_agent_rules({"rules": [custom]})["rules"][0] == custom


@pytest.mark.parametrize("ref", [".env", ".env.production", "docs/backup.key", "notes/private.txt",
                                 ".codex/state.json", ".codebuddy/commands/start.md", "secrets.pfx"])
def test_routes_cannot_export_local_data(project, ref):
    path = project / ".maw/agent-entry.yaml"
    entry = yaml.safe_load(path.read_text())
    entry["task_routes"]["development"] = [ref]
    path.write_text(yaml.safe_dump(entry))
    with pytest.raises(ValueError, match="seed_agent_ref_forbidden"):
        export_agent_context(project, agent_name="cbc")


@pytest.mark.parametrize("empty", [True, False])
def test_required_module_never_silently_disappears(project, empty):
    path = "docs/missing.md"
    if empty:
        (project / path).write_text("  \n")
    (project / ".maw/modules.yaml").write_text(yaml.safe_dump({"modules": [{"key": "m", "doc": path}]}))
    payload = export_agent_context(project, module_key="m", agent_name="cbc", max_chars=50000)
    assert payload["context_status"] == "needs_required_reads"
    assert not payload["required_reads_complete"]
    assert path in [i["source_ref"] for i in payload["pending_required_reads"]]

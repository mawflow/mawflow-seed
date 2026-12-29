"""Reproduce cross-entry drift and lossless repairs on private fixtures."""
import json
from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/mawflow-seed-kit/src"))
from mawflow_seed_kit import agent_context as agents, git_trust, materialize_project
from mawflow_seed_kit.commands.cli import main
from mawflow_seed_kit.commands.entry_repair import repair
from test_stage_standards import project, snapshot
from test_task_lifecycle import check
from test_seed_git_policy import approval, project as policy_project


@pytest.fixture
def root(tmp_path):
    result = tmp_path / "session"
    materialize_project(result, project_key="session", name="Session")
    return result


def test_all_adapters_see_same_review_without_exporting_prose(root):
    report = agents.inspect_agent_readiness(root)
    assert not report["entry_audit"]["differences"]
    assert report["git_policy"]["grants"] == []
    for name in ("AGENTS.md", "WORKBUDDY.md"):
        with (root / name).open("a") as stream:
            stream.write("独立仓推送单独授权 main PRIVATE-SENTENCE\n")
    for adapter in report["adapters"]:
        for size in (1000, 50000):
            context = agents.export_agent_context(root, agent_name=adapter, max_chars=size)
            assert "PRIVATE-SENTENCE" not in json.dumps(context)
            assert not context["required_reads_complete"] and not context["authorization_granted"]
            assert set(context["entry_audit"]["possible_conflicts"]) == {"AGENTS.md", "WORKBUDDY.md"}
            assert any(i["reason"] == "entry_review" for i in context["pending_required_reads"])
    assert agents.execution_readiness(root)["status"] == "blocked"


def test_repair_requires_current_preview_preserves_original_and_reverts_only_own_work(root):
    entry, rules = root / ".maw/agent-entry.yaml", root / ".maw/agent-rules.yaml"
    config = yaml.safe_load(entry.read_text())
    del config["agent_entry"], config["task_routes"]["delivery"]
    config["task_routes"]["governance"].remove("docs/standards/README.md")
    entry.write_text(yaml.safe_dump(config))
    data = yaml.safe_load(rules.read_text())
    data["rules"] = [r for r in data["rules"] if r["id"] != "consume_confirmed_project_answers"]
    rules.write_text(yaml.safe_dump(data))
    (root / "CLAUDE.md").unlink()
    text = "Local text with its own formatting.\n"
    (root / "AGENTS.md").write_text(text)
    original = {p: p.read_bytes() for p in (entry, rules, root / "AGENTS.md")}
    preview = repair(root)
    assert set(preview["issues"]) >= {"seed_agent_entry_missing", "seed_agent_route_missing", "seed_agent_rule_missing"}
    assert all(p.read_bytes() == raw for p, raw in original.items())
    assert not (root / ".local/.maw/agent-repairs").exists()
    with (root / ".maw/seed.lock").open("a") as stream:
        stream.write("# new evidence\n")
    with pytest.raises(ValueError, match="preview_changed"):
        repair(root, execute=True, expected=preview["fingerprint"])
    done = repair(root, execute=True, expected=repair(root)["fingerprint"])
    assert done["agent_status"] == "ready"
    assert text in (root / "AGENTS.md").read_text()
    assert repair(root)["changes"] == []
    receipt = done["receipt"]
    plan = repair(root, rollback=receipt)
    updated = entry.read_bytes()
    entry.write_bytes(updated + b"# manual\n")
    with pytest.raises(ValueError, match="rollback_conflict"):
        repair(root, rollback=receipt, execute=True, expected=plan["fingerprint"])
    entry.write_bytes(updated)
    repair(root, rollback=receipt, execute=True, expected=plan["fingerprint"])
    assert all(p.read_bytes() == raw for p, raw in original.items())
    assert not (root / "CLAUDE.md").exists()


def test_duplicate_blocks_and_wrong_policy_do_not_pass(root):
    with (root / "AGENTS.md").open("a") as stream:
        stream.write(agents.bootstrap_block("codex"))
    path = root / ".maw/agent-entry.yaml"
    path.write_text(path.read_text().replace("push: project_policy", "push: always"))
    assert {item["code"] for item in agents.inspect_agent_readiness(root)["issues"]} >= {
        "seed_agent_adapter_drift", "seed_git_policy_reference_invalid"}
    with pytest.raises(ValueError, match="markers_require_review"):
        repair(root)


@pytest.mark.parametrize("action", ["commit", "push", "modify", "deploy", "deliver"])
def test_read_only_cannot_be_widened(project, action):
    task = snapshot(project)
    task["authorization"]["allowed_actions"] = ["read_only", action]
    assert "read_only_actions_conflict" in check(project, task)["issues"]


def test_trust_is_local_and_revocation_survives_replay(policy_project, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    _, (grant,) = approval(policy_project)
    assert not git_trust.trusted_grants(policy_project, "now")
    git_trust._confirm(policy_project, grant)
    git_trust.close_task(policy_project, "now")
    assert not git_trust.trusted_grants(policy_project, "now")
    assert git_trust.trusted_grants(policy_project, "next") == (grant,)
    git_trust.revoke(policy_project, grant)
    with pytest.raises(ValueError, match="not_confirmable"):
        git_trust._confirm(policy_project, grant)
    assert not git_trust.trusted_grants(policy_project, "next")


def test_readonly_commands_refuse_mutation(root, capsys):
    for flags in (["git-policy", "--close-task", "--task-ref", "one"], ["repair-agents", "--execute"]):
        assert main(["--read-only", "project", *flags, "--root", str(root)]) != 0
        assert json.loads(capsys.readouterr().out)["error"] == "readonly_command_forbidden"


def test_standalone_readonly_inspection_and_package_license(root, capsys):
    from mawflow_seed_kit.cli import main as standalone
    assert standalone(["--read-only", "project", "git-policy", "--root", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["grants"] == []
    assert standalone(["--read-only", "project", "repair-agents", "--root", str(root), "--execute"]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "readonly_command_forbidden"
    source = Path(__file__).resolve().parents[1]
    assert (source / "packages/mawflow-seed-kit/LICENSE").read_bytes() == (source / "LICENSE").read_bytes()

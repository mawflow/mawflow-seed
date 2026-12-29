"""The same locked Seed must produce the same rules in all fresh worktrees."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/mawflow-seed-kit/src"))
import mawflow_seed_kit as kit
from mawflow_seed_kit.commands import project_seedization
from mawflow_seed_kit.commands.project_init import ProjectInitConfig, ProjectInitError
from mawflow_seed_kit.commands.project_seedization import init_or_seed_project


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def create_target(tmp_path, mode):
    root = tmp_path / mode / "example-project"
    if mode != "new_directory":
        root.mkdir(parents=True)
    if "git" in mode:
        git(root, "init", "-q", "--initial-branch=retained")
    return root


def shared(root):
    if not root.exists():
        return {}
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and p.relative_to(root).parts[0] not in {".git", ".local"}
    }


@pytest.fixture
def source(tmp_path):
    package = Path(kit.__file__).parent
    selected = tmp_path / "local-source"
    shutil.copytree(package / "template", selected / "template")
    manifest = json.loads((package / "manifest.json").read_text())
    manifest.pop("quick_check", None)
    (selected / "manifest.json").write_text(json.dumps(manifest))
    (selected / "template" / "README.md").write_text("Chosen source\n")
    (selected / "template" / "empty.txt").touch()
    lifecycle = selected / "template/.maw/project-lifecycle.yaml"
    lifecycle.write_text(lifecycle.read_text().replace("checkout_after_create: dev", "checkout_after_create: topic"))
    return selected


MODES = ("new_directory", "empty_directory", "empty_git_repository")


@pytest.mark.parametrize("custom", [False, True])
def test_same_source_same_project_everywhere(tmp_path, source, custom):
    expected = None
    for mode in MODES:
        target = create_target(tmp_path, mode)
        kwargs = {"source": "local", "path": str(source)} if custom else {}
        config = ProjectInitConfig(
            name="团队试验" if custom else "", template_version=kit.SEED_VERSION, **kwargs
        )
        result = init_or_seed_project(config, root=str(target))
        assert result["status"] == "initialized" and result["mode"] == mode
        assert result["agent_readiness"] == "ready"
        projection = kit.compile_project_definition(target)
        assert projection["status"] == projection["agent_readiness"]["status"] == "ready"
        assert projection["project"]["name"] == (config.name or target.name)
        assert kit.export_agent_context(target, task_kind="governance", max_chars=50000)["required_reads_complete"]
        current = shared(target)
        assert b"consume_confirmed_project_answers" in current[".maw/agent-rules.yaml"]
        assert b"docs/standards/README.md" in current["AGENTS.md"]
        assert result["source"]["template_tree_sha256"].encode() in current[".maw/seed.lock"]
        assert yaml.safe_load(current[".maw/git-policy.yaml"]) == {
            "schema_version": 1, "project_key": projection["project"]["key"], "grants": []
        }
        if custom:
            assert current["README.md"] == b"Chosen source\n"
            assert current["empty.txt"] == b""
            assert str(source).encode() not in current[".maw/seed.lock"]
        if expected is None:
            expected = current
        assert current == expected
        branch = "retained" if mode == "empty_git_repository" else "topic" if custom else "dev"
        assert git(target, "symbolic-ref", "--short", "HEAD") == branch
        assert not git(target, "remote")
        assert not git(target, "for-each-ref")
        assert init_or_seed_project(ProjectInitConfig(name=""), root=str(target))["changed"] is False


@pytest.mark.parametrize("mode", MODES)
def test_plan_does_not_run_quick_check_or_touch_target(tmp_path, source, mode):
    target = create_target(tmp_path, mode)
    manifest = json.loads((source / "manifest.json").read_text())
    manifest["quick_check"] = ["python3", "-c", "raise SystemExit(1)"]
    (source / "manifest.json").write_text(json.dumps(manifest))
    config = ProjectInitConfig(name="", source="local", path=str(source), plan_only=True)
    result = init_or_seed_project(config, root=str(target))
    assert result["status"] == "planned"
    assert result["source"]["version"] == kit.SEED_VERSION
    assert result["verification"]["status"] == "not_run"
    config.plan_only = False
    with pytest.raises(ProjectInitError, match="template_quick_check_failed"):
        init_or_seed_project(config, root=str(target))
    assert not shared(target)
    assert target.exists() == (mode != "new_directory")
    assert (target / ".git").exists() == (mode == "empty_git_repository")
    assert not (target / ".local").exists()


@pytest.mark.parametrize("mode", MODES)
def test_invalid_version_and_agent_readiness_fail_before_publication(tmp_path, source, mode):
    target = create_target(tmp_path, mode)
    config = ProjectInitConfig(name="", source="local", path=str(source), template_version="1.0.0")
    with pytest.raises(ProjectInitError, match="seed_template_version_mismatch"):
        init_or_seed_project(config, root=str(target))
    config.template_version = kit.SEED_VERSION
    (source / "template/.maw/agent-context.md").unlink()
    with pytest.raises(ProjectInitError, match="seed_agent_readiness_required"):
        init_or_seed_project(config, root=str(target))
    assert not shared(target)
    assert not (target / ".local").exists()


def test_adoption_read_only_plan_then_real_preview_retains_custom_rules(tmp_path):
    target = create_target(tmp_path, "existing_git_repository")
    (target / "AGENTS.md").write_text("Custom guidelines\n")
    (target / "README.md").write_text("Business project\n")
    git(target, "add", "AGENTS.md", "README.md")
    git(target, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    original = shared(target)
    config = ProjectInitConfig(name="", plan_only=True)
    external = tmp_path / "plan.json"
    external.write_text("unchanged")
    for plan_file in (None, external):
        before = (target / ".git/index").read_bytes()
        result = init_or_seed_project(config, root=str(target), plan_file=plan_file)
        assert result["status"] == "planned" and result["writes"]
        assert result["private_plan_persisted"] is False
        assert "next_command" not in result and "confirmation_required" not in result
        assert not result["validation"]["confirmation_allowed"]
        assert shared(target) == original and not (target / ".local").exists()
        assert (target / ".git/index").read_bytes() == before
        assert external.read_text() == "unchanged"
    with pytest.raises(ProjectInitError, match="project_plan_and_execute_conflict"):
        init_or_seed_project(config, root=str(target), execute=True)
    config.plan_only = False
    preview = init_or_seed_project(config, root=str(target))
    assert preview["status"] == "previewed" and preview["private_plan_persisted"]
    applied = init_or_seed_project(
        config, root=str(target), execute=True, confirmation=preview["confirmation_required"]
    )
    assert applied["status"] == "initialized"
    assert "Custom guidelines" in (target / "AGENTS.md").read_text()
    assert (target / "README.md").read_bytes() == original["README.md"]
    assert "consume_confirmed_project_answers" in (target / ".maw/agent-rules.yaml").read_text()
    assert "agent_entry" in yaml.safe_load((target / ".maw/agent-entry.yaml").read_text())
    assert not (target / ".maw/git-policy.yaml").exists()
    assert git(target, "symbolic-ref", "--short", "HEAD") == "retained"


def test_apply_failure_preserves_git_and_concurrent_content(tmp_path, monkeypatch):
    target = create_target(tmp_path, "empty_git_repository")
    def fail(transaction, *args, **kwargs):
        (transaction / "partial.txt").write_text("partial")
        (target / "parallel.txt").write_text("keep")
        raise ValueError("interrupted")
    monkeypatch.setattr(project_seedization, "apply_safe_seed_migration_plan", fail)
    with pytest.raises(ValueError, match="interrupted"):
        init_or_seed_project(ProjectInitConfig(name=""), root=str(target))
    assert git(target, "symbolic-ref", "--short", "HEAD") == "retained"
    assert {p.name for p in target.iterdir()} == {".git", "parallel.txt"}


def test_failed_preflight_must_not_revert_another_writer(tmp_path):
    target = create_target(tmp_path, "existing_git_repository")
    (target / "AGENTS.md").write_text("Custom\n")
    public, private = kit.plan_migration(target, profile="blank")
    (target / "AGENTS.md").write_text("Newer content\n")
    with pytest.raises(ValueError, match="seed_migration_config_conflict"):
        kit.apply_migration_plan(target, private, public["confirmation_required"], backup_root=tmp_path / "backups")
    assert shared(target) == {"AGENTS.md": b"Newer content\n"}


def test_empty_worktree_with_tracked_deletions_is_not_a_new_project(tmp_path):
    target = create_target(tmp_path, "empty_git_repository")
    file = target / "tracked.txt"
    file.write_text("existing")
    git(target, "add", "tracked.txt")
    git(target, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    file.unlink()
    with pytest.raises(ProjectInitError, match="git_worktree_not_clean"):
        init_or_seed_project(ProjectInitConfig(name=""), root=str(target))
    assert not shared(target) and not (target / ".local").exists()


def test_git_source_and_ref_are_not_dropped_in_an_empty_repository(tmp_path, source, monkeypatch):
    from mawflow_seed_kit.commands import project_init
    from mawflow_seed_kit.commands.template_sources import MaterializedTemplate

    def resolve(config):
        assert config.source == "github"
        assert config.repo == "org/custom" and config.ref == "v" + kit.SEED_VERSION
        return MaterializedTemplate(
            template_dir=source / "template", manifest_path=source / "manifest.json",
            metadata={"source_type": config.source, "repo": config.repo, "ref": config.ref},
        )

    monkeypatch.setattr(project_init, "materialize_template_source", resolve)
    target = create_target(tmp_path, "empty_git_repository")
    config = ProjectInitConfig(name="", source="github", template_version=kit.SEED_VERSION, repo="org/custom")
    init_or_seed_project(config, root=str(target))
    lock = yaml.safe_load((target / ".maw/seed.lock").read_text())
    assert lock["source"]["ref"] == "v" + kit.SEED_VERSION
    assert lock["source"]["repo"] == "org/custom"
    assert (target / "README.md").read_text() == "Chosen source\n"


def test_read_only_cli_does_not_save_existing_repository_preview(tmp_path, capsys):
    from mawflow_seed_kit.commands.cli import main

    root = create_target(tmp_path, "existing_git_repository")
    (root / "README.md").write_text("Business project")
    git(root, "add", "README.md")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    command = ["--read-only", "project", "init", "--root", str(root)]
    assert main([*command, "--plan"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "planned" and result["private_plan_persisted"] is False
    assert main(command) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "readonly_command_forbidden"
    assert shared(root) == {"README.md": b"Business project"}
    assert not (root / ".local").exists()


def test_public_git_distribution_uses_bundled_business_template(tmp_path, source):
    repo = tmp_path / "public-seed"
    kit_dir = repo / "packages/mawflow-seed-kit/src/mawflow_seed_kit"
    shutil.copytree(source, kit_dir)
    (repo / ".maw").mkdir()
    (repo / ".maw/project.yaml").write_text("project: {key: mawflow-seed, type: seed_repository}\n")
    (repo / "README.md").write_text("Seed authoring project\n")
    tag = "v" + kit.SEED_VERSION
    (repo / "TEMPLATE_VERSION").write_text(tag + "\n")
    (repo / "PUBLIC_PAYLOAD_MANIFEST.json").write_text(json.dumps({
        "schema": "mawflow.seed_public_payload.v2",
        "seed_version": kit.SEED_VERSION, "contract_version": 2,
        "contract_fingerprint": kit.contract_fingerprint(),
        "bom": {"kit": "mawflow-seed-kit==" + kit.SEED_VERSION, "contract": "seed-contract-v2"},
        "required_paths": ["TEMPLATE_VERSION", "README.md", str((kit_dir / "manifest.json").relative_to(repo))],
        "forbidden_paths": [".local"],
    }))
    git(repo, "init", "-q", "--initial-branch=main")
    git(repo, "add", "-f", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "public")
    git(repo, "tag", tag)
    config = ProjectInitConfig(name="Example", source="git", repo=repo.as_uri(), ref=tag)
    for mode in MODES:
        target = create_target(tmp_path, mode)
        result = init_or_seed_project(config, root=str(target))
        assert result["source"]["source_commit"] == git(repo, "rev-parse", "HEAD")
        assert result["source"]["public_payload_tree_sha256"] != result["source"]["template_tree_sha256"]
        assert str(repo) not in json.dumps(result)
        assert str(repo) not in (target / ".maw/seed.lock").read_text()
        assert (target / "README.md").read_text() == "Chosen source\n"
        assert yaml.safe_load((target / ".maw/project.yaml").read_text())["project"]["key"] == "example"
        assert not (target / "packages").exists()

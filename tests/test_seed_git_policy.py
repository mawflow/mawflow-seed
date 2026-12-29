"""Exercise the same scope digests, human decisions and revision chains used by the Host."""
from copy import deepcopy
import json
from pathlib import Path
import shutil

from jsonschema import Draft202012Validator
import pytest
import yaml

from mawflow_seed_kit import git_policy as policy
from mawflow_seed_kit.governance import project_governance

KIT = Path(policy.__file__).parent
MAIN = "https://git.example.invalid/team/project.git"
ADMIN = "ssh://git@git.example.invalid/team/admin.git"
ADMIN_REF = "mawsource://code-source/admin"
PROJECT = "example"


def target(url=MAIN, ref="project", branch="dev"):
    return {"repository_ref": ref, "remote": "origin", "target_ref": "refs/heads/" + branch,
            "destination_hash": policy.destination_hash(url)}


def draft(**changes):
    return {"id": "delivery", "duration": "until_revoked", "actions": ["commit", "integrate", "push_fast_forward"],
            "repositories": [target(), target(ADMIN, ADMIN_REF)], **changes}


def request(**changes):
    return {"project_key": PROJECT, "task_ref": "task-1", "operation_mode": "modify",
            "validation_passed": True, "task_changes_only": True, "action": "push_fast_forward", **target(), **changes}


def record(root, grant, identity="approval", **changes):
    service = project_governance(root, PROJECT)
    payload = {"operation": "confirm", "request_id": identity, "occurred_at": "2026-12-29T12:00:00+08:00",
               "expected_source_version": service.read()["source_version"],
               "question_key": "git." + grant["id"], "scope": "project", "question": "本轮批准哪些仓库？",
               "answer": "只交付已列明目标的当前任务变更。", "rationale": "按实际审批限定范围",
               "confirmation_scope": policy.confirmation_scope(PROJECT, grant), "source_ref": "approval-" + identity,
               **changes}
    preview = service.preview(payload, actor="owner")
    receipt = service.apply(payload, actor="owner", expected_fingerprint=preview["fingerprint"], work_intent="modify")
    return {**grant, "confirmation_ref": receipt["item_refs"][0], "source_hash": receipt["sha256"]}


def save(root, *grants):
    doc = {"schema_version": 1, "project_key": PROJECT, "grants": list(grants)}
    (root / policy.POLICY).write_text(yaml.safe_dump(doc))
    return doc


def registry(root, url):
    (root / ".maw/code-sources.yaml").write_text(yaml.safe_dump({"code_sources": {"admin": {"repository_url": url}}}))


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "sample"
    (root / ".maw").mkdir(parents=True)
    for name in ["project-lifecycle.yaml", "project-governance.yaml"]:
        shutil.copyfile(KIT / "template/.maw" / name, root / ".maw" / name)
    (root / ".maw/project.yaml").write_text("project: {key: example}\n")
    registry(root, ADMIN)
    return root


def approval(root, **kwargs):
    grant = record(root, draft(**kwargs))
    save(root, grant)
    summary = policy.policy_summary(root)
    assert summary["status"] == "ready", summary
    return grant, [summary["grants"][0]["grant_hash"]]


def test_missing_policy_empty_and_legacy_never_grant(project):
    assert policy.policy_summary(project)["status"] == "not_adopted"
    assert policy.decide_git_action(project, request())["status"] == "not_adopted"
    assert not (project / policy.POLICY).exists()
    save(project)
    assert policy.policy_summary(project)["status"] == "ready"
    assert policy.decide_git_action(project, request())["reason"] == "git_grant_missing"


def test_two_repositories_separate_input_trust_no_credentials_or_writes(project):
    grant, trusted = approval(project)
    before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
    summary = policy.policy_summary(project)
    assert not summary["authorization_granted"]
    assert "git.example.invalid" not in json.dumps(summary)
    for dest in grant["repositories"]:
        for action in grant["actions"]:
            req = request(action=action, **dest)
            assert policy.decide_git_action(project, req)["reason"] == "git_human_confirmation_required"
            assert not policy.decide_git_action(project, {**req, "trusted_grants": trusted})["allowed"]
            result = policy.decide_git_action(project, req, trusted_grants=trusted)
            assert result["allowed"] and result["source_hash"] == grant["source_hash"]
    assert before == {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}


@pytest.mark.parametrize("change", [
    {"operation_mode": "read_only"}, {"denied_actions": ["push"]}, {"denied_actions": ["push_fast_forward"]},
    {"allowed_actions": ["commit"]}, {"validation_passed": False}, {"task_changes_only": False},
    {"task_ref": ""}, {"project_key": "other"}, {"remote": "other"}, {"repository_ref": "mawsource://code-source/third"},
    {"destination_hash": policy.destination_hash(ADMIN)}, {"target_ref": "refs/heads/main"},
    {"target_ref": "refs/tags/v1"}, {"action": "push"}, {"action": "force_push"}, {"action": "mirror"},
    {"action": "deploy"}, {"expected_policy_hash": "stale"}, {"expected_grant_hash": "stale"},
])
def test_narrowing_scope_and_drift_do_not_persist(project, change):
    _, trusted = approval(project)
    assert not policy.decide_git_action(project, request(**change), trusted_grants=trusted)["allowed"]
    assert policy.decide_git_action(project, request(), trusted_grants=trusted)["allowed"]


def test_task_grant_never_becomes_long_term_and_exact_branch_only(project):
    branch = target(branch="task/task-1")
    _, trusted = approval(project, duration="task", task_ref="task-1", actions=["commit"], repositories=[branch])
    assert policy.decide_git_action(project, request(action="commit", **branch), trusted_grants=trusted)["allowed"]
    for req in (request(action="commit"), request(action="commit", task_ref="task-2", **branch), request(**branch)):
        assert not policy.decide_git_action(project, req, trusted_grants=trusted)["allowed"]


def test_registration_or_role_change_only_blocks_affected_delivery(project):
    _, trusted = approval(project)
    registry(project, MAIN)
    summary = policy.policy_summary(project)
    assert summary["issues"] == ["git_repository_changed"]
    assert policy.decide_git_action(project, request(), trusted_grants=trusted)["allowed"]
    admin = request(**target(ADMIN, ADMIN_REF))
    assert policy.decide_git_action(project, admin, trusted_grants=trusted)["reason"] == "git_repository_changed"
    roles = project / ".maw/project-lifecycle.yaml"
    roles.write_text(roles.read_text().replace("development_integration: dev", "development_integration: next"))
    assert policy.decide_git_action(project, request(), trusted_grants=trusted)["reason"] == "git_branch_role_mismatch"


def test_replacing_retiring_and_rolling_back_policy_cannot_revive_authority(project):
    grant, trusted = approval(project)
    revision = record(project, draft(actions=["commit"]), "change", base_refs=[grant["confirmation_ref"]])
    assert policy.decide_git_action(project, request(), trusted_grants=trusted)["reason"] == "git_source_history"
    save(project, revision)
    assert not policy.decide_git_action(project, request(action="commit"), trusted_grants=trusted)["allowed"]
    trusted.append(policy.policy_summary(project)["grants"][0]["grant_hash"])
    assert policy.decide_git_action(project, request(action="commit"), trusted_grants=trusted)["allowed"]
    record(project, revision, "retirement", operation="retire", base_refs=[revision["confirmation_ref"]])
    assert not policy.decide_git_action(project, request(action="commit"), trusted_grants=trusted)["allowed"]
    save(project, grant)
    assert not policy.decide_git_action(project, request(), trusted_grants=trusted)["allowed"]


def test_unrelated_handbook_changes_and_parallel_revisions(project, tmp_path):
    handbook = project / "manual.md"
    handbook.write_text("导航")
    other = tmp_path / "other"
    shutil.copytree(project, other)
    grant = record(project, draft(), evidence_paths=[{"path": "manual.md", "kind": "document"}])
    save(project, grant)
    summary = policy.policy_summary(project)
    trusted = [summary["grants"][0]["grant_hash"]]
    handbook.write_text("导航与链接")
    assert policy.policy_summary(project)["grants"][0]["evidence_freshness"] == "changed"
    req = request(expected_policy_hash=summary["policy_hash"])
    assert policy.decide_git_action(project, req, trusted_grants=trusted)["allowed"]
    record(other, draft(), "parallel")
    shutil.copytree(other / "docs/intake", project / "docs/intake", dirs_exist_ok=True)
    assert policy.decide_git_action(project, request(), trusted_grants=trusted)["reason"] == "git_source_conflict"


def test_ordinary_confirmation_modified_scope_or_missing_source_is_not_a_grant(project):
    grant = record(project, draft(), confirmation_scope="批准文档整理")
    save(project, grant)
    assert policy.policy_summary(project)["issues"] == ["git_confirmation_mismatch"]
    updated = record(project, draft(), "confirmed", base_refs=[grant["confirmation_ref"]])
    save(project, {**updated, "repositories": [target(branch="main")]})
    assert policy.policy_summary(project)["issues"] == ["git_confirmation_mismatch", "git_release_protected"]
    save(project, updated)
    source = project / "docs/intake" / (updated["confirmation_ref"].partition("#")[0] + ".md")
    source.write_text(source.read_text() + "\n")
    assert policy.policy_summary(project)["issues"] == ["git_source_changed"]
    source.unlink()
    assert policy.policy_summary(project)["issues"] == ["git_source_missing"]


def test_schema_and_malformed_inputs_fail_closed(project):
    schema = json.loads((KIT / "resources/git-policy.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    grant = record(project, draft())
    validator.validate(save(project, grant))
    for delta in ({"actions": ["force_push"]}, {"duration": "task"}, {"task_ref": "one"},
                  {"repositories": [target(branch="*")]}, {"actions": ["commit", "commit"]}, {"active": True}):
        assert not validator.is_valid(save(project, {**grant, **delta}))
        assert policy.policy_summary(project)["status"] == "blocked"
    path = project / policy.POLICY
    path.write_text("schema_version: 1\ngrants: []\ngrants: []\n")
    assert policy.policy_summary(project)["status"] == "blocked"
    path.unlink()
    path.symlink_to(project / "missing")
    assert policy.policy_summary(project)["status"] == "blocked"


def test_local_destinations_literal_refs_and_private_urls(tmp_path):
    assert policy.destination_hash(tmp_path.as_uri()) == policy.destination_hash(str(tmp_path))
    assert policy.destination_hash(ADMIN) == policy.destination_hash("git@git.example.invalid:team/admin.git")
    for url in ["../local", "https://user@git.example.invalid/r.git", "https://git.example.invalid/r.git?key=1"]:
        with pytest.raises(ValueError):
            policy.destination_hash(url)
    bad = deepcopy(draft())
    bad["repositories"][0]["target_ref"] = "refs/heads/../dev"
    with pytest.raises(ValueError):
        policy.confirmation_scope(PROJECT, bad)


def test_empty_policy_supports_full_project_key_length(project):
    key = "x" * 160
    (project / ".maw/project.yaml").write_text(yaml.safe_dump({"project": {"key": key}}))
    (project / policy.POLICY).write_text(yaml.safe_dump({"schema_version": 1, "project_key": key, "grants": []}))
    assert policy.policy_summary(project)["project_key"] == key
    assert policy.policy_summary(project)["status"] == "ready"

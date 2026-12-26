"""Scope and evidence contracts shared by the planner, CLI and derived projects."""
from itertools import product
import json

import pytest
import yaml

from test_stage_standards import ROOT, project, snapshot, save, passed_verification
from test_standards_execution import strict_evidence
from mawflow_seed_kit import standards as s
from mawflow_seed_kit.standard_binding import task_projection


def check(root, task):
    return s.validate_task(root, save(root, task))


def test_selection_matrix(project, monkeypatch):
    catalog = s.inspect_catalog(project)
    monkeypatch.setattr(s, "inspect_catalog", lambda root: catalog)
    facts = [{}, dict.fromkeys(s.FACTS, False), dict.fromkeys(s.FACTS, True),
             {"database": True, "source_change": True, "browser": False}]
    for phase, depth, kind, flags in product(s.PHASES, s.CLASSES, s.KINDS, facts):
        result = s.context(project, phase, depth, kind, flags)
        assert not result["authorization_granted"]
        if kind in ("deploy", "deliver") and phase != {"deploy": "deployment", "deliver": "delivery"}[kind]:
            assert result["status"] == "blocked" and "operation_phase_mismatch" in result["issues"]
            continue
        assert result["status"] == "ready"
        keys = {r["key"] for r in result["rules"]}
        excluded = {r["key"] for r in result["excluded_rules"]}
        assert not keys & excluded and len(keys | excluded) == len(catalog["rules"])
        if kind == "deploy":
            assert {"std.deployment", "std.configuration"} <= keys
        if kind == "deliver":
            assert "std.handoff" in keys
            if flags.get("customer_candidate") is False:
                assert "std.customer-candidate" not in keys
        if phase in {"design", "development", "deployment", "delivery"} and flags.get("database"):
            assert "std.database" in keys


@pytest.mark.parametrize("phase,kind,fact,rule", [
    ("development", "modify", "ownership_change", "std.module-map"),
    ("development", "modify", "collaboration", "std.collaboration"),
    ("testing", "test", "role_journey", "std.real-journeys"),
    ("development", "modify", "recovery", "std.recovery"),
    ("development", "modify", "user_visible_change", "std.update-notes"),
    ("delivery", "deliver", "customer_candidate", "std.customer-candidate"),
    ("development", "modify", "experience_created", "std.feedback"),
])
def test_context_explicit_false_unknown_true(project, phase, kind, fact, rule):
    facts = {"source_change": True, "browser": False, "public_contract": False, "knowledge_reuse": True}
    for state in (False, None, True):
        if state is not None:
            facts[fact] = state
        else:
            del facts[fact]
        selected = s.context(project, phase, "iteration", kind, facts)
        matches = {item["key"]: item["selection"]["status"] for item in selected["rules"]}
        assert matches.get(rule) == {False: None, None: "pending_applicability", True: "applicable"}[state]


@pytest.mark.parametrize("kind,mode,actions,writes,issue", [
    ("modify", "read_only", ["modify"], [], "modification_requires_modify_declaration"),
    ("modify", "modify", ["read_only"], ["docs/file"], "operation_outside_declared_authorization"),
    ("modify", "modify", ["modify"], [], "modify_write_paths_missing"),
    ("test", "read_only", ["read_only"], [], "operation_outside_declared_authorization"),
    ("deploy", "modify", ["deploy"], [], "operation_phase_mismatch"),
    ("deliver", "modify", ["deliver"], [], "operation_phase_mismatch"),
    ("read_only", "read_only", ["read_only"], ["docs/file"], "read_only_has_write_paths"),
])
def test_authorization_in_plan_and_validation(project, capsys, kind, mode, actions, writes, issue):
    task = snapshot(project)
    task["task_kind"] = kind
    task["authorization"].update(mode=mode, allowed_actions=actions)
    task["scope"]["write_paths"] = writes
    assert issue in check(project, task)["issues"]
    assert s.main(["plan-task", "--root", str(project), "--input", save(project, task)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert not result["authorization_granted"] and not result["changed_paths"] and issue in result["issues"]


def test_read_only_host_all_writes_blocked_and_release_review(project):
    task = snapshot(project)
    task["phase"] = "deployment"
    task["scope"]["blocked_paths"] = ["**"]
    assert check(project, task)["status"] == "declaration_validated"
    task["authorization"].update(mode="modify", allowed_actions=["modify"])
    task["task_kind"] = "modify"
    task["scope"]["write_paths"] = ["docs/file"]
    assert check(project, task)["status"] == "blocked"


def test_run_is_resolved_only_from_consistent_declarations(project):
    task = strict_evidence(project)
    task.pop("lifecycle")
    assert task_projection(task, check(project, task))["run_ref"] == "attempt.one"
    task = strict_evidence(project)
    task["lifecycle"]["run_ref"] = "changed"
    result = check(project, task)
    assert result["status"] == "blocked"
    assert task_projection(task, result)["run_ref"] is None
    old = snapshot(project)
    assert task_projection(old, check(project, old))["run_ref_status"] == "unknown"


def test_declared_pass_is_not_registered_execution(project):
    task = strict_evidence(project)
    assert check(project, task)["formal_verification"]["status"] == "unregistered"
    registration = {"schema": "maw.seed.testing.v1", "contract_version": "1.0.0",
                    "command_registry": {"run": {"resolver": "component_suite", "suite": "test"}},
                    "suites": [{"key": "focused", "type": "unit", "risk": "L0", "command_ref": "run"}]}
    (project/".maw/testing.yaml").write_text(yaml.safe_dump(registration))
    assert check(project, task)["formal_verification"]["status"] == "missing_receipt"
    receipt = dict(schema="maw.test_evidence.v1", task_key=task["task_ref"],
                   run_ref="attempt.one", environment="local", source_revision=task["scope"]["source_revision"],
                   candidate=task["scope"]["candidate"], attempt_id="f"*32,
                   overall={"automatic_status": "passed"},
                   suites=[dict(key="focused", command_ref="run", status="passed", exit_code=0,
                                counts={"passed": 1, "failed": 0, "skipped": 0})])
    def inspect(value):
        evidence = task["evidence"][0]
        path = project / evidence["path"]
        path.write_text(json.dumps(value))
        evidence["content_hash"] = s.digest(path.read_bytes())
        return check(project, task)["formal_verification"]["status"]
    assert inspect(receipt) == "passed"
    for key in ("run_ref", "task_key", "environment", "source_revision", "candidate", "attempt_id"):
        assert inspect({**receipt, key: ""}) != "passed"
    assert inspect({**receipt, "overall": {"automatic_status": "partial"}}) != "passed"
    for change in (dict(exit_code=5), dict(status="skipped"), dict(command_ref="wrong"),
                   dict(counts={"failed": 0, "skipped": 1, "passed": 0})):
        assert inspect({**receipt, "suites": [{**receipt["suites"][0], **change}]}) != "passed"
    assert inspect(receipt) == "passed"
    (project/task["evidence"][0]["path"]).write_text("changed")
    assert check(project, task)["formal_verification"]["status"] != "passed"


def test_adoption_gaps_report_without_rewriting_project(project):
    path = project/".maw/standards-adoption.yaml"
    assert s.inspect_catalog(project)["adoption"]["status"] == "not_adopted"
    matrix = s.read_mapping(project, "docs/standards/examples/adoption-matrix.yaml")
    rows = matrix["rules"]
    rows.pop()
    rows[0]["rule_version"] = "0.1.0"
    rows[1]["decision"] = "adopted"
    rows += [dict(rows[0]), {**rows[0], "rule_key": "custom.extra"}]
    path.write_text(yaml.safe_dump(matrix))
    data = path.read_bytes()
    result = s.inspect_catalog(project)
    gaps = result["adoption"]
    assert result["status"] == "ready"
    assert gaps["status"] == "needs_review"
    assert gaps["missing"] == ["std.task-lifecycle"] and gaps["extra"] == ["custom.extra"]
    assert gaps["duplicates"] == gaps["outdated"] == ["std.source-route"]
    assert gaps["not_connected"] == ["std.authorization"]
    assert path.read_bytes() == data


@pytest.mark.parametrize("op", ["modify", "deploy", "deliver", "test"])
def test_preview_examples_and_delivery_depth(project, op):
    ref = "docs/standards/examples/" + op + "-preview.yaml"
    task = s.read_mapping(project, ref)
    plan = s.plan_task(project, task, dict.fromkeys(s.FACTS, False))
    assert plan["status"] == "planned" and not plan["changed_paths"]
    assert not plan["authorization_granted"] and not plan["task"]["evidence"]
    report = check(project, plan["task"])
    assert report["status"] == "declaration_validated"
    assert report["delivery"]["missing"] == plan["delivery_depth"]
    assert report["delivery"]["status"] == "pending"
    plan["task"]["delivery_refs"] = {key: "existing:" + key for key in plan["delivery_depth"]}
    assert check(project, plan["task"])["delivery"]["status"] == "referenced"
    assert (ROOT/ref).read_bytes() == (ROOT/"packages/mawflow-seed-kit/src/mawflow_seed_kit/template"/ref).read_bytes()


def test_completed_claim_cannot_omit_adopted_depth_references(project):
    task = strict_evidence(project)
    task["delivery_refs"] = {}
    assert "delivery_refs_incomplete" in check(project, task)["issues"]
    rejected = s.validate_task(project, "docs/standards/examples/rejections/wrong-deploy-phase.yaml")
    assert "operation_phase_mismatch" in rejected["issues"]


def test_formal_verification_requires_actual_registration_and_receipt(project):
    task = strict_evidence(project)
    task["verification"]["require_formal"] = True
    assert "formal_verification_required" in check(project, task)["issues"]
    (project/".maw/testing.yaml").write_text("schema: not-a-contract")
    assert check(project, task)["formal_verification"]["status"] == "invalid_registry"
    task["states"]["verification"] = "pending"
    task["verification"]["suites"] = []
    assert check(project, task)["formal_verification"]["status"] == "not_run"


def test_legacy_declaration_readable_and_does_not_claim_execution(project):
    task = passed_verification(project)
    report = check(project, task)
    assert report["status"] == "declaration_validated"
    assert report["formal_verification"]["status"] == "unregistered"
    assert not report["authorization_granted"] and report["delivery"]["status"] == "not_adopted"


def test_material_sources_are_read_only_per_version_and_purpose(project, capsys):
    task = s.read_mapping(project, "docs/standards/examples/material-inventory.yaml")
    task["materials"].append({**task["materials"][0], "key": "other"})

    def inspect(compatible=True):
        path = save(project, task)
        args = ["inspect-materials", "--root", str(project), "--input", path]
        if compatible:
            args += ["--consumer-capability", "mawflow.material_inventory.v1"]
        assert s.main(args) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["read_only"] and not result["authorization_granted"] and result["changed_paths"] == []
        assert "source_revision" not in result and "authorization_ref" not in str(result)
        return result["materials"]

    assert inspect(False)[0]["status"] == "upgrade_required"
    rows = inspect()
    assert rows[0]["status"] == "unverified"
    task["evidence"] = [{k: row[k] for k in ("key", "binding_hash")} for row in rows]
    assert [r["status"] for r in inspect()] == ["current", "current"]
    task["materials"][0]["version"] = "2"
    assert [r["status"] for r in inspect()] == ["stale", "current"]
    task["materials"][0]["status"] = "revoked"
    assert [r["status"] for r in inspect()] == ["revoked", "current"]
    task["materials"][1]["purpose"] = "another-purpose"
    assert inspect()[1]["status"] == "outside_purpose"
    task["materials"].pop()
    assert inspect()[1]["status"] == "missing"
    with pytest.raises(ValueError, match="inventory_invalid"):
        s.inspect_materials({**task, "source_revision": "0"*40}, "", s.digest)


def test_delivery_directory_registration_is_explicit_and_scoped(project, capsys, monkeypatch):
    (project/".maw/components.yaml").write_text("components: [{key: docs, path: docs/standards}]")
    (project/".maw/modules.yaml").write_text("modules: [{key: docs, source_paths: ['docs/**']}]")
    record = {"path": "docs/standards", "owner": "maintainer", "validation_ref": "docs/standards/general.md"}
    def no_scan(*args):
        raise AssertionError("must not enumerate other directories")
    monkeypatch.setattr(type(project), "rglob", no_scan)
    def inspect(item, strict=False):
        path = save(project, {"schema": "mawflow.delivery_ownership.v1", "directories": [item]})
        args = ["inspect-ownership", "--root", str(project), "--input", path]
        if strict:
            args.append("--for-delivery")
        code = s.main(args)
        result = json.loads(capsys.readouterr().out)
        assert (code == 1) == (result["status"] == "blocked")
        assert not result["authorization_granted"] and result["changed_paths"] == []
        return result["status"]
    assert inspect(record) == "needs_review"
    assert inspect(record, True) == "blocked"
    for field in ("shared_ref", "exemption_ref"):
        assert inspect({**record, field: "docs/standards/general.md"}, True) == "declaration_validated"
        assert inspect({**record, field: "missing.md"}, True) == "blocked"
    for field in ("component_ref", "module_ref"):
        assert inspect({**record, field: "docs"}, True) == "declaration_validated"
        assert inspect({**record, field: "unknown"}, True) == "blocked"
    assert inspect({**record, "path": "../outside", "component_ref": "docs"}) == "blocked"

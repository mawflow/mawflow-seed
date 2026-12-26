"""Synthetic, file-backed cross-tool protocol tests. No clients or outbound calls."""
from copy import deepcopy
from itertools import permutations
import json

import pytest
import yaml

from test_stage_standards import project, s
from test_governance_source_v4 import capture, event
from mawflow_seed_kit.governance import project_governance
from mawflow_seed_kit.standard_handoff import inspect_handoff


def put(root, name, obj):
    path = root / name
    path.write_text(json.dumps(obj))
    return name


@pytest.fixture
def handoff(project):
    put(project, ".maw/project.yaml", {"project": {"key": "fixture"}})
    work = event()
    work["source"]["kind"] = "user_statement"
    receipt = capture.capture(project, work, action="record-event", work_intent="modify")
    bundle = project_governance(project, "fixture").review(task_ref="task:one", run_ref="run:one")["materials"]
    task = yaml.safe_load((project / "docs/standards/examples/execution-task.yaml").read_text())
    task["task_ref"] = "task:one"
    task = s.plan_task(project, task, {})["task"]
    task["lifecycle"]["run_ref"] = task["evidence_policy"]["run_ref"] = "run:one"
    previous = deepcopy(task)
    previous["lifecycle"].update(stage="ended", outcome="partial", outcome_reason_ref="fixture:reason")
    task["lifecycle"]["run_ref"] = task["evidence_policy"]["run_ref"] = "run:two"
    task["lifecycle"]["continuation"] = {"previous_run_ref": "run:one",
        "checkpoint_ref": bundle["original_goal"]["source_ref"], "ownership_check_ref": "fixture:ownership"}
    before = put(project, "previous.json", previous)
    after = put(project, "next.json", task)
    report = s.validate_task(project, after)
    assert report["issues"] == s.validate_task(project, before)["issues"] == []
    data = {"project_key": "fixture", "from_agent": "codex", "to_agent": "workbuddy", "mode": "handoff",
            "previous_snapshot": before, "receiver_snapshot": after,
            "readback": {"from_agent": "codex", "to_agent": "workbuddy",
                         "project_key": "fixture", "task_ref": "task:one", "run_ref": "run:two",
                         "previous_run_ref": "run:one", "ownership_check_ref": "fixture:ownership",
                         "authorization_ref": task["authorization"]["source_ref"], "scope_hash": report["scope_hash"],
                         "candidate": task["scope"]["candidate"], "input_hash": bundle["input_hash"],
                         "source_status": "current", "authorization_status": "active",
                         "workspace_status": "clean", "attempt_status": "settled"}}
    return data, project / receipt["path"]


@pytest.mark.parametrize("sender,receiver", permutations(("codex", "workbuddy", "workbuddy_cli"), 2))
def test_six_way_declaration_only(project, handoff, sender, receiver):
    req, _ = handoff
    req.update(from_agent=sender, to_agent=receiver)
    req["readback"].update(from_agent=sender, to_agent=receiver)
    ref = put(project, "request.json", req)
    def files():
        return {f: f.read_bytes() for f in project.rglob("*") if f.is_file()}
    original = files()
    report = inspect_handoff(project, ref)
    assert report["agents"] == [sender, receiver]
    for _ in range(2):
        checked = inspect_handoff(project, ref, expected=report["fingerprint"])
        assert checked["status"] == "declaration_validated" and not checked["authorization_granted"]
        assert checked["producer_verification"] == "not_run" and checked["independent_review"] == "pending"
        assert checked["human_acceptance"] == "unverified" and "审核入口" not in json.dumps(checked, ensure_ascii=False)
    assert files() == original and not (project / ".local").exists()


@pytest.mark.parametrize("key,value", [("source_status", "withdrawn"), ("authorization_status", "revoked"),
    ("attempt_status", "unknown"), ("attempt_status", "interrupted"), ("attempt_status", "running"),
    ("to_agent", "codex"), ("project_key", "other"), ("run_ref", "old"), ("task_ref", "other"), ("input_hash", "old"),
    ("ownership_check_ref", "wrong"), ("authorization_ref", "wrong"), ("workspace_status", "dirty"),
    ("workspace_status", "unknown"), ("candidate", {"kind": "commit", "value": "1"*40}),
    ("session_id", "private-fixture"), ("passed", True)])
def test_stale_or_overstated_readback_is_blocked(project, handoff, key, value):
    req, _ = handoff
    req["readback"][key] = value
    with pytest.raises(ValueError, match="handoff_"):
        inspect_handoff(project, put(project, "request.json", req))


def test_public_source_reread_and_revocation(project, handoff):
    req, source = handoff
    ref = put(project, "request.json", req)
    preview = inspect_handoff(project, ref)
    source.write_text(source.read_text() + "\n")
    with pytest.raises(ValueError, match="handoff_source_unavailable"):
        inspect_handoff(project, ref, expected=preview["fingerprint"])
    source.unlink()
    with pytest.raises(ValueError, match="handoff_source_unavailable"):
        inspect_handoff(project, ref)


@pytest.mark.parametrize("field", ["task_ref", "scope", "run", "active", "source", "working_tree"])
def test_compare_actual_task_files(project, handoff, field):
    req, _ = handoff
    task = json.loads((project / "previous.json").read_text())
    if field == "task_ref":
        task["task_ref"] = "task:other"
    elif field == "scope":
        task["scope"]["read_paths"].append("docs/ai-coding")
    elif field == "source":
        task["scope"]["source_revision"] = task["scope"]["candidate"]["value"] = "2"*40
    elif field == "run":
        task["evidence_policy"]["run_ref"] = task["lifecycle"]["run_ref"] = "run:two"
    elif field == "active":
        task["lifecycle"].update(stage="executing", outcome="pending")
    else:
        task["scope"]["candidate"] = {"kind": "working_tree", "value": s.digest(b"fixture")}
        receiver = json.loads((project / "next.json").read_text())
        req["readback"]["candidate"] = receiver["scope"]["candidate"] = task["scope"]["candidate"]
        req["readback"]["scope_hash"] = s.validate_task(project, put(project, "next.json", receiver))["scope_hash"]
    put(project, "previous.json", task)
    with pytest.raises(ValueError, match="handoff_"):
        inspect_handoff(project, put(project, "request.json", req))
    if field == "working_tree":
        req["readback"]["workspace_status"] = "isolated_copy"
        assert inspect_handoff(project, put(project, "request.json", req))["status"] == "planned"


@pytest.mark.parametrize("key", ["account_config", "session", "task_binding", "model"])
def test_native_resume_requires_same_tool_and_opaque_bindings(project, handoff, key):
    req, _ = handoff
    req["mode"] = "resume"
    bound = {k: s.digest(k.encode()) for k in ("account_config", "session", "task_binding", "model")}
    req["readback"]["resume_binding"] = {"previous": bound, "current": bound.copy()}
    with pytest.raises(ValueError, match="native_binding"):
        inspect_handoff(project, put(project, "request.json", req))
    req["from_agent"] = req["readback"]["from_agent"] = "workbuddy"
    preview = inspect_handoff(project, put(project, "request.json", req))
    assert "session" not in json.dumps(preview) and bound[key] not in json.dumps(preview)
    req["readback"]["resume_binding"]["current"][key] = s.digest(b"other")
    with pytest.raises(ValueError, match="native_binding"):
        inspect_handoff(project, put(project, "request.json", req))


def test_cli_requires_fresh_preview_without_writing_or_echoing_private_material(project, handoff, capsys):
    req, _ = handoff
    ref = put(project, "request.json", req)
    args = ["--input", ref, "--root", str(project)]
    assert s.main(["preview-handoff", *args]) == 0
    fingerprint = json.loads(capsys.readouterr().out)["fingerprint"]
    assert s.main(["inspect-handoff", *args, "--expected-fingerprint", fingerprint]) == 0
    assert not json.loads(capsys.readouterr().out)["authorization_granted"]
    (project / "next.json").write_text((project / "next.json").read_text() + "\n")
    assert s.main(["inspect-handoff", *args, "--expected-fingerprint", fingerprint]) == 1
    assert "handoff_preview_stale" in capsys.readouterr().out
    req["review_snapshot"] = "previous.json"
    put(project, ref, req)
    assert s.main(["preview-handoff", *args]) == 1
    assert "handoff_review_not_independent" in capsys.readouterr().out
    req["review_snapshot"] = ".workbuddy/private-session.json"
    put(project, ref, req)
    assert s.main(["preview-handoff", *args]) == 1
    assert "private-session" not in capsys.readouterr().out


def test_stdin_projection_only(project, handoff, capsys, monkeypatch):
    from io import StringIO

    req, _ = handoff
    monkeypatch.setattr("sys.stdin", StringIO(json.dumps(req)))
    assert s.main(["preview-handoff", "--input", "-", "--root", str(project)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["producer_claim"] == "pending" and report["changed_paths"] == []
    assert not (project / "request.json").exists()


def test_separate_receipt_is_not_identity_or_human_acceptance(project, handoff):
    req, _ = handoff
    review = json.loads((project / "previous.json").read_text())
    review["lifecycle"]["run_ref"] = review["evidence_policy"]["run_ref"] = "run:review"
    review["states"]["verification"] = "passed"
    review["verification"]["suites"] = [{"key": "fixture", "status": "passed", "evidence_refs": ["fixture-check"]}]
    put(project, ".maw/testing.yaml", {"schema": "maw.seed.testing.v1", "contract_version": "1.0.0",
        "command_registry": {"check": {"resolver": "component_suite", "suite": "test"}},
        "suites": [{"key": "fixture", "type": "unit", "risk": "L0", "command_ref": "check"}]})
    receipt = {"schema": "maw.test_evidence.v1", "task_key": "task:one", "run_ref": "run:review",
               "environment": "local", "source_revision": review["scope"]["source_revision"],
               "attempt_id": "0"*32, "overall": {"automatic_status": "passed"},
               "suites": [{"key": "fixture", "status": "passed", "command_ref": "check", "exit_code": 0}]}
    path = put(project, "fixture.json", receipt)
    review["evidence"] = [{"key": "fixture-check", "axis": "verification", "status": "passed",
        "path": path, "content_hash": s.digest((project / path).read_bytes()),
        "environment": "local", "scope_hash": req["readback"]["scope_hash"],
        "source_revision": receipt["source_revision"], "candidate": review["scope"]["candidate"],
        "task_ref": "task:one", "run_ref": "run:review", "scope_revision": 1,
        "method": "fixture", "observed_at": "2026-11-01T00:00:00+00:00", "record_ref": "fixture:review"}]
    req["review_snapshot"] = put(project, "review.json", review)
    result = inspect_handoff(project, put(project, "request.json", req))
    assert result["independent_review"] == "separate_test_receipt_identity_unverified"
    assert result["human_acceptance"] == "unverified"
    (project / path).unlink()
    with pytest.raises(ValueError, match="handoff_snapshot_invalid_or_unbound"):
        inspect_handoff(project, "request.json")

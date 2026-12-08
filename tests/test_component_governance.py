from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/mawflow-seed-kit/src"))
from mawflow_seed_kit import apply_change_plan, apply_component_plan, materialize_project, plan_component_init
from mawflow_seed_kit.component_configuration import plan_component_governance
from mawflow_seed_kit.component_governance import inspect_component_governance, resolve_component_uri
from mawflow_seed_kit.config_adapters import fields, replace_field
from mawflow_seed_kit import file_transactions as tx


@pytest.mark.parametrize("fmt,text,path,value,expected", [
    ("yaml", "# keep\nserver:\n  port: 80 # hello\n  name: ok\n", ("server", "port"), 81, "# keep\nserver:\n  port: 81 # hello\n  name: ok\n"),
    ("jsonc", '{\n // keep\n "name": "old", /* same */ "port": 80,\n}', ("name",), "new", '{\n // keep\n "name": "new", /* same */ "port": 80,\n}'),
    ("php", "<?php\n// keep\nreturn ['name' => 'old', 'dynamic' => env('APP')];\n", ("name",), "new", "<?php\n// keep\nreturn ['name' => 'new', 'dynamic' => env('APP')];\n"),
    ("javascript", "// keep\nexport default { name: 'old', value: process.env.PORT };\n", ("name",), "new", "// keep\nexport default { name: 'new', value: process.env.PORT };\n"),
    ("conf", "# keep\n[device]\nmode = old\n[cloud]\nmode = untouched\n", ("device", "mode"), "new", "# keep\n[device]\nmode = new\n[cloud]\nmode = untouched\n"),
    ("env", "NAME=old # keep\nPORT=80\n", ("NAME",), "new", "NAME=new # keep\nPORT=80\n"),
    ("properties", "# keep\nport:80\n", ("port",), 81, "# keep\nport:81\n"),
])
def test_scalar_edits_preserve_other_content(fmt, text, path, value, expected):
    assert replace_field(text, fmt, path, value) == expected


@pytest.mark.parametrize("quote", ["'", '"'])
@pytest.mark.parametrize("value", ["Seed组件浏览器验收", "both '\" quotes", "\\path\\file", "line\nnext\ttab"])
def test_javascript_literal_roundtrip_preserves_quote_style(quote, value):
    original = f"export default {{ locale:{quote}zh-Hans{quote}, /* keep */ dynamic: process.env.MODE }};\r\n"
    changed = replace_field(original, "javascript", ("locale",), value)
    assert fields(changed, "javascript")[("locale",)].value == value
    assert changed.startswith(f"export default {{ locale:{quote}")
    assert replace_field(changed, "javascript", ("locale",), "zh-Hans") == original


@pytest.mark.parametrize("fmt,text,path", [
    ("php", "<?php return ['name' => getenv('NAME')];", ("name",)),
    ("javascript", "export default { name: process.env.NAME };", ("name",)),
    ("env", "NAME=${OTHER}\n", ("NAME",)),
    ("conf", "[a]\nname=%(other)s\n", ("a", "name")),
])
def test_expressions_are_never_evaluated_or_overwritten(fmt, text, path):
    assert fields(text, fmt)[path].editable is False
    with pytest.raises(ValueError, match="readonly"):
        replace_field(text, fmt, path, "new")


@pytest.mark.parametrize("fmt,text", [
    ("javascript", 'const fake = "export default {name: 1}";'),
    ("javascript", 'const fake = `export default {name: 1}`;'),
    ("javascript", 'function nested() { return {name: 1}; } export default nested();'),
    ("php", "<?php function nested() { return ['name' => 1]; }"),
    ("php", "<?php $s = \"return ['name' => 1];\";"),
    ("yaml", "a: 1\na: 2\n"),
    ("yaml", "a: &same {port: 80}\nb: *same\n"),
    ("jsonc", '{"name": 1, "name": 2}'),
    ("conf", "[a]\nx=1\nx=2\n"),
])
def test_ambiguous_sources_are_rejected(fmt, text):
    with pytest.raises(ValueError):
        fields(text, fmt)


@pytest.mark.parametrize("text", ['{"a": 1, "b": 2}', '{"b": 2, "a": 1}', '{"a": 1,}', '{"a": 1}'])
def test_jsonc_reset_preserves_valid_punctuation(text):
    proposed = replace_field(text, "jsonc", ("a",), None, remove=True)
    assert ("a",) not in fields(proposed, "jsonc")


def write_plan(root, relative, proposed):
    path = root / relative
    original, mode, exists = tx.read_text(path)
    return {"source_ref": relative, "root_path": str(root), "original_text": original,
            "expected_hash": tx.digest(original), "proposed_text": proposed, "mode": mode, "existed": exists}


def apply(root, backup, writes, *, validate=lambda: {"status": "applied"}, key="test-plan"):
    return tx.apply_file_transaction(root, plan_key=key, writes=writes, backup_root=backup,
                                     preflight=lambda: None, validate=validate)


def test_preflight_conflict_writes_nothing(tmp_path):
    (tmp_path / "a").write_text("original")
    (tmp_path / "b").write_text("original")
    writes = [write_plan(tmp_path, name, "ours") for name in ("a", "b")]
    (tmp_path / "b").write_text("other task")
    with pytest.raises(ValueError, match="config_conflict"):
        apply(tmp_path, tmp_path / "backups", writes)
    assert (tmp_path / "a").read_text() == "original"
    assert (tmp_path / "b").read_text() == "other task"


def test_cross_root_failure_retains_external_edits_and_recovers(tmp_path):
    project, source = tmp_path / "project", tmp_path / "source"
    project.mkdir(); source.mkdir()
    (project / "a").write_text("original")
    (source / "b").write_text("original")
    writes = [write_plan(project, "a", "ours"), write_plan(source, "b", "ours")]

    def validation():
        (source / "b").write_text("other task")
        raise ValueError("test_failure")

    with pytest.raises(ValueError, match="recovery_required"):
        apply(project, tmp_path / "backups", writes, validate=validation)
    assert (project / "a").read_text() == "original"
    assert (source / "b").read_text() == "other task"
    journal = tmp_path / "backups/test-plan/transaction.json"
    recovered = tx.recover_file_transaction(project, journal)
    assert recovered["status"] == "recovery_required"
    assert recovered["files"] == [
        {"source_ref": "a", "state": "restored", "root_ref": "project"},
        {"source_ref": "b", "state": "conflict", "root_ref": "worktree"},
    ]
    assert str(tmp_path) not in json.dumps(recovered)
    (source / "b").write_text("ours")
    assert tx.recover_file_transaction(project, journal)["status"] == "rolled_back"
    assert (source / "b").read_text() == "original"


def test_completed_plan_retry_never_rewrites_new_work(tmp_path):
    (tmp_path / "a").write_text("original")
    writes = [write_plan(tmp_path, "a", "ours")]
    expected = apply(tmp_path, tmp_path / "backup", writes)
    (tmp_path / "a").write_text("next edit")
    assert apply(tmp_path, tmp_path / "backup", writes) == expected
    assert (tmp_path / "a").read_text() == "next edit"


def test_process_crash_recovers_only_confirmed_writes(tmp_path, monkeypatch):
    (tmp_path / "a").write_text("original")
    writes = [write_plan(tmp_path, "a", "ours")]
    def crash():
        raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        apply(tmp_path, tmp_path / "backup", writes, validate=crash)
    assert (tmp_path / "a").read_text() == "ours"
    journal = tmp_path / "backup/test-plan/transaction.json"
    assert tx.recover_file_transaction(tmp_path, journal)["status"] == "rolled_back"
    assert (tmp_path / "a").read_text() == "original"
    from mawflow_seed_kit.catalog import component_governance_contract
    with pytest.raises(ValueError) as rejected:
        apply(tmp_path, tmp_path / "backup", writes)
    assert str(rejected.value) == "seed_change_rolled_back"
    assert str(rejected.value) in component_governance_contract()["error_codes"]
    assert (tmp_path / "a").read_text() == "original"


def test_parent_symlink_and_git_targets_are_rejected(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "alias").symlink_to(tmp_path / "real")
    for relative in ("alias/config.json", "../outside", ".git/config", "/tmp/outside"):
        with pytest.raises(ValueError):
            tx.bounded_path(tmp_path, relative)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    materialize_project(root, project_key="governance-test", name="治理测试", profile="blank")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    public, private = plan_component_init(root, key="device", name="设备", component_type="custom")
    apply_component_plan(root, private, public["confirmation_required"], backup_root=tmp_path / "backup")
    return root


def declare(root, configuration):
    public, private = plan_component_governance(root, "device", {
        "revision": inspect_component_governance(root, "device")["revision"],
        "action": "configuration.declare", "configuration": configuration})
    return apply_change_plan(root, private, public["confirmation_required"], backup_root=root.parent / "backup")


def test_config_declaration_edit_layers_and_reset(project):
    (project / "code/device/override.conf").write_text("[device]\nmode=override\n")
    (project / "code/device/default.conf").write_text("[device]\nmode=default\n")
    declaration = {"items": [{"id": "device-mode", "format": "conf", "selector": ["device", "mode"],
        "sources": [{"root_ref": "engineering", "relative_path": p} for p in ("override.conf", "default.conf")],
        "write_source": 1, "merge_strategy": "first_match", "value_schema": {"type": "string"}}]}
    declare(project, declaration)
    detail = inspect_component_governance(project, "device")
    assert detail["configuration"][0]["value"] == "override"
    assert detail["configuration"][0]["editable"] is True
    public, private = plan_component_governance(project, "device", {
        "revision": detail["revision"], "action": "configuration.patch", "values": {"device-mode": "changed"}})
    result = apply_change_plan(project, private, public["confirmation_required"], backup_root=project.parent / "backup")
    assert result["status"] == "applied" and result["audit_status"] == "recorded"
    assert inspect_component_governance(project, "device")["configuration"][0]["value"] == "override"
    declaration["items"][0]["write_source"] = 0
    declare(project, declaration)
    detail = inspect_component_governance(project, "device")
    public, private = plan_component_governance(project, "device", {
        "revision": detail["revision"], "action": "configuration.patch", "values": {}, "reset": ["device-mode"]})
    apply_change_plan(project, private, public["confirmation_required"], backup_root=project.parent / "backup")
    assert inspect_component_governance(project, "device")["configuration"][0]["value"] == "changed"
    assert resolve_component_uri(project, "mawsource://component/device/default.conf") == project / "code/device/default.conf"


def test_optional_is_not_enabled_and_secret_values_are_absent(project):
    path = project / ".maw/components.yaml"
    config = yaml.safe_load(path.read_text())
    config["components"][0]["enabled"] = "optional"
    path.write_text(yaml.safe_dump(config))
    (project / "code/device/config.json").write_text('{"token":"do-not-return-this"}')
    declare(project, {"items": [{"id": "token", "format": "json", "selector": "token",
        "target": {"root_ref": "engineering", "relative_path": "config.json"}}]})
    detail = inspect_component_governance(project, "device")
    assert detail["declared_state"] == "optional"
    assert detail["configuration"][0]["editable"] is False
    assert "do-not-return-this" not in json.dumps(detail)


def test_descriptor_change_between_preview_and_apply_blocks(project):
    (project / "code/device/config.json").write_text('{"name":"old"}')
    declare(project, {"items": [{"id": "name", "format": "json", "selector": "name",
        "target": {"root_ref": "engineering", "relative_path": "config.json"}}]})
    detail = inspect_component_governance(project, "device")
    public, private = plan_component_governance(project, "device", {
        "revision": detail["revision"], "action": "configuration.patch", "values": {"name": "new"}})
    with (project / "code/device/.maw.component.yaml").open("a") as handle:
        handle.write("\n# changed by other task\n")
    with pytest.raises(ValueError, match="revision_conflict"):
        apply_change_plan(project, private, public["confirmation_required"], backup_root=project.parent / "backup")
    assert (project / "code/device/config.json").read_text() == '{"name":"old"}'


def test_javascript_imports_and_php_mixed_array_literals():
    source = "import helper from './helper.js'\nexport default { locale: 'zh-Hans', debug: process.env.DEBUG, message: `${helper()}` };"
    assert fields(source, "javascript")[("message",)].editable is False
    changed = replace_field(source, "javascript", ("locale",), "en")
    assert "import helper from './helper.js'" in changed
    assert "`${helper()}`" in changed
    php = "<?php return ['name' => 'old', 'mixed' => ['1' => 'a', 'b', 'special' => env('X')]];"
    assert fields(php, "php")[("mixed", 2)].value == "b"
    assert replace_field(php, "php", ("name",), "new").endswith("env('X')]];")


def test_business_root_is_used_and_conflicting_source_root_rejected(project):
    (project / "code/device/src").mkdir()
    path = project / ".maw/components.yaml"
    data = yaml.safe_load(path.read_text())
    data["components"][0]["business_config_root"] = "code/device/src"
    path.write_text(yaml.safe_dump(data))
    detail = inspect_component_governance(project, "device")
    assert detail["paths"]["engineering"]["relative_path"] == "code/device/src"
    data["components"][0]["source_root"] = "elsewhere"
    path.write_text(yaml.safe_dump(data))
    detail = inspect_component_governance(project, "device")
    assert detail["binding_status"] == "invalid"
    assert detail["diagnostics"][0]["code"] == "seed_component_path_ambiguous"


def test_write_permission_revoked_after_preview(project):
    path = project / "code/device/config.json"
    path.write_text('{"name":"old"}')
    declare(project, {"items": [{"id": "name", "format": "json", "selector": "name",
        "target": {"root_ref": "engineering", "relative_path": "config.json"}}]})
    detail = inspect_component_governance(project, "device")
    public, private = plan_component_governance(project, "device", {
        "revision": detail["revision"], "action": "configuration.patch", "values": {"name": "new"}})
    path.chmod(0o444)
    try:
        with pytest.raises(ValueError, match="file_readonly"):
            apply_change_plan(project, private, public["confirmation_required"], backup_root=project.parent / "backup")
        assert path.read_text() == '{"name":"old"}'
    finally:
        path.chmod(0o644)


def test_shared_source_linked_worktree_write_and_unbind(project, tmp_path):
    from mawflow_seed_kit import ComponentGovernanceService, plan_code_source_upsert
    from test_seed_kit_v2 import _external_git_repo
    remote = "https://git.example.invalid/team/complex.git"
    original = _external_git_repo(tmp_path / "source", remote)
    (original / "server").mkdir(); (original / "client").mkdir()
    (original / "server/config.json").write_text('{"name":"server"}')
    (original / "client/config.json").write_text('{"name":"client"}')
    subprocess.run(["git", "-C", str(original), "add", "."], check=True)
    subprocess.run(["git", "-C", str(original), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "config"], check=True)
    worktree = tmp_path / "source-linked"
    subprocess.run(["git", "-C", str(original), "worktree", "add", "-qb", "acceptance", str(worktree)], check=True)
    public, private = plan_code_source_upsert(project, key="shared", repository_url=remote)
    apply_change_plan(project, private, public["confirmation_required"], backup_root=tmp_path / "backup")
    service = ComponentGovernanceService(project)
    for key in ("server", "client"):
        public = service.preview({"action": "component.create", "key": key, "type": "custom", "source_mode": "external_git", "repository_ref": "shared", "repository_subpath": key})
        service.confirm(public["plan_key"], public["confirmation_required"])
    detail = service.inspect("server")
    public = service.preview({"action": "source.bind", "key": "server", "revision": detail["revision"], "directory_path": str(worktree)})
    assert public["affected_components"] == ["server", "client"]
    assert str(worktree) not in json.dumps(public)
    service.confirm(public["plan_key"], public["confirmation_required"])
    assert service.inspect("client")["binding_status"] == "bound"
    assert service.inspect("server")["git"]["worktree_kind"] == "linked"
    config = {"items": [{"id": "name", "format": "json", "selector": ["name"], "target": {"root_ref": "engineering", "relative_path": "config.json"}}]}
    def operation(action, **extra):
        detail = service.inspect("server")
        plan = service.preview({"action": action, "key": "server", "revision": detail["revision"], **extra})
        return service.confirm(plan["plan_key"], plan["confirmation_required"])
    operation("configuration.declare", configuration=config)
    with pytest.raises(ValueError, match="source_write_scope_required"):
        operation("configuration.patch", values={"name": "changed"})
    config["source_write_paths"] = ["config.json"]
    operation("configuration.declare", configuration=config)
    operation("configuration.patch", values={"name": "changed"})
    assert (worktree / "server/config.json").read_text() == '{"name":"changed"}'
    assert (original / "server/config.json").read_text() == '{"name":"server"}'
    assert (worktree / "client/config.json").read_text() == '{"name":"client"}'
    assert resolve_component_uri(project, "mawsource://component/server/config.json") == worktree / "server/config.json"
    operation("source.unbind")
    assert service.inspect("client")["binding_status"] == "unbound"
    assert (worktree / "server/config.json").read_text() == '{"name":"changed"}'


def test_non_serializable_validation_receipt_restores_every_file(tmp_path):
    (tmp_path / "old").write_bytes(b"original\r\n")
    writes = [write_plan(tmp_path, "old", "proposed"), write_plan(tmp_path, "new", "created")]
    backup = tmp_path / "backup"
    with pytest.raises(TypeError, match="not JSON serializable"):
        apply(tmp_path, backup, writes, validate=lambda: {"invalid_result": object()})
    journal_path = backup / "test-plan/transaction.json"
    journal = json.loads(journal_path.read_text())
    assert journal["status"] == "rolled_back" and "result" not in journal
    assert [entry["state"] for entry in journal["entries"]] == ["restored", "restored"]
    assert (tmp_path / "old").read_bytes() == b"original\r\n"
    assert not (tmp_path / "new").exists()
    assert tx.recover_file_transaction(tmp_path, journal_path)["status"] == "rolled_back"

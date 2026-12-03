"""Contract and regression cases supplementing the transaction fault tests."""
import json
from pathlib import Path
import time

import pytest
import yaml

from test_component_governance import project, declare
from mawflow_seed_kit import apply_change_plan
from mawflow_seed_kit.config_adapters import fields, replace_field
from mawflow_seed_kit.governance_service import ComponentGovernanceService
from mawflow_seed_kit.component_governance import inspect_component_governance
from mawflow_seed_kit.project_topology import plan_code_source_upsert


def operation(service, key, action, **payload):
    plan = service.preview({"key": key, "action": action, "revision": service.inspect(key)["revision"], **payload})
    return service.confirm(plan["plan_key"], plan["confirmation_required"])


@pytest.mark.parametrize("fmt,text", [
    ("yaml", '# keep\nitems: [old, second]\nother: untouched\n'),
    ("yaml", '# keep\nitems:\n  - old\n  - second\nother: untouched\n'),
    ("json", '{"items": ["old", "second"], "other": "untouched"}'),
    ("jsonc", '{/* keep */"items": ["old", "second"], "other": "untouched"}'),
    ("javascript", 'export default {items: ["old", "second"], other: process.env.UNTOUCHED};'),
    ("php", "<?php return ['items' => array('old', 'second'), 'other' => env('UNTOUCHED')];"),
])
def test_whole_list_edits_empty_and_reset(fmt, text):
    path = ("items",)
    before = fields(text, fmt)[path]
    value = ["quoted '\"", "\\path", "$literal", "中文"]
    changed = replace_field(text, fmt, path, value)
    after = fields(changed, fmt)[path]
    assert after.value == value
    assert changed[:after.start] == text[:before.start]
    assert changed[after.end:] == text[before.end:]
    empty = replace_field(changed, fmt, path, [])
    assert fields(empty, fmt)[path].value == []
    reset = replace_field(empty, fmt, path, None, remove=True)
    assert path not in fields(reset, fmt)
    restored = replace_field(reset, fmt, path, ["again"])
    assert fields(restored, fmt)[path].value == ["again"]


@pytest.mark.parametrize("fmt,text", [
    ("javascript", 'export default {items: [process.env.NAME]};'),
    ("javascript", 'export default {items: ["one", /* keep */ "two"]};'),
    ("php", "<?php return ['items' => [getenv('NAME')]];"),
    ("yaml", 'items:\n  - one # retain\n  - two\n'),
    ("json", '{"items": [{"nested": 1}]}'),
])
def test_ambiguous_or_comment_bearing_lists_stay_readonly(fmt, text):
    assert not fields(text, fmt)[("items",)].editable
    with pytest.raises(ValueError, match="expression_readonly"):
        replace_field(text, fmt, ("items",), ["new"])


def test_list_inheritance_empty_is_distinct_from_reset(project):
    base = project / "code/device"
    (base / "upper.json").write_text('{"items":["local"],"keep":1}')
    (base / "lower.json").write_text('{"items":["shared"]}')
    item = {"id": "items", "format": "json", "selector": ["items"],
            "value_schema": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
            "sources": [{"root_ref": "engineering", "relative_path": name} for name in ("upper.json", "lower.json")]}
    declare(project, {"items": [item]})
    service = ComponentGovernanceService(project)
    assert service.inspect("device")["configuration"][0]["value"] == ["local"]
    operation(service, "device", "configuration.patch", values={"items": []})
    assert service.inspect("device")["configuration"][0]["value"] == []
    operation(service, "device", "configuration.patch", values={}, reset=["items"])
    assert service.inspect("device")["configuration"][0]["value"] == ["shared"]
    operation(service, "device", "configuration.patch", values={"items": ["again", ""]})
    assert service.inspect("device")["configuration"][0]["value"] == ["again", ""]
    before = (base / "upper.json").read_bytes()
    for invalid in ([True], [["nested"]], ["a"] * 4):
        with pytest.raises(ValueError, match="value_type_invalid"):
            operation(service, "device", "configuration.patch", values={"items": invalid})
        assert (base / "upper.json").read_bytes() == before


@pytest.mark.parametrize("kind,shared,profile,local", [
    ("string", "shared", "profile", ""),
    ("array", ["shared"], ["profile"], []),
    ("null", None, None, None),
])
def test_three_declared_layers_preserve_empty_null_and_reset(project, kind, shared, profile, local):
    root = project / "code/device"
    for name, value in (("shared", shared), ("profile", profile), ("local", local)):
        (root / f"{name}.json").write_text(json.dumps({"value": value, "keep": name}))
    item = {"id": "layered", "format": "json", "selector": ["value"], "write_source": 0,
            "value_schema": {"type": kind}, "sources": [
                {"root_ref": "engineering", "relative_path": f"{name}.json"}
                for name in ("local", "profile", "shared")]}
    if kind == "array": item["value_schema"]["items"] = {"type": "string"}
    declare(project, {"items": [item]})
    service = ComponentGovernanceService(project)
    saved = {name: (root / f"{name}.json").read_bytes() for name in ("profile", "shared")}
    detail = service.inspect("device")["configuration"][0]
    assert detail["effective_source"] == 0 and detail["value"] == local
    operation(service, "device", "configuration.patch", values={}, reset=["layered"])
    detail = service.inspect("device")["configuration"][0]
    assert detail["effective_source"] == 1 and detail["value"] == profile
    assert json.loads((root / "local.json").read_text()) == {"keep": "local"}
    operation(service, "device", "configuration.patch", values={"layered": local})
    detail = service.inspect("device")["configuration"][0]
    assert detail["effective_source"] == 0 and detail["value"] == local
    assert {name: (root / f"{name}.json").read_bytes() for name in saved} == saved


def test_runtime_scopes_preserve_identity_and_foreign_extensions(project):
    service = ComponentGovernanceService(project)
    operation(service, "device", "runtime.update", runtime_app_key="device", values={"local_url": "http://localhost:9910"})
    path = project / ".maw/app-runtime.yaml"
    data = yaml.safe_load(path.read_text())
    data["app_runtime"]["apps"]["device"]["vendor_extension"] = {"preserve": True}
    path.write_text(yaml.safe_dump(data))
    before = path.read_bytes()
    result = operation(service, "device", "runtime.update", runtime_app_key="device", scope="local", values={"local_url": "http://localhost:9920"})
    assert path.read_bytes() == before
    assert service.inspect("device")["runtime_apps"][0]["values"]["local_url"] == "http://localhost:9920"
    assert result["effect_status"] == "not_verified"
    with pytest.raises(ValueError, match="metadata_fields_invalid"):
        operation(service, "device", "runtime.update", values={"component_ref": "another"})
    assert service.operation(result["plan_key"])["status"] == "applied"
    assert any(o["plan_key"] == result["plan_key"] for o in service.inspect("device")["operations"])


def test_equal_remote_sources_keep_distinct_source_identity(project, tmp_path):
    from test_seed_kit_v2 import _external_git_repo
    from mawflow_seed_kit.component_governance import resolve_component_uri
    service = ComponentGovernanceService(project)
    roots = {}
    for key in ("first", "second"):
        public, private = plan_code_source_upsert(project, key=key, repository_url="https://example.invalid/team/suite.git")
        apply_change_plan(project, private, public["confirmation_required"], backup_root=project.parent / "backups")
        roots[key] = _external_git_repo(tmp_path / key, "https://example.invalid/team/suite.git")
        plan = service.preview({"action": "component.create", "key": key, "type": "custom",
                                "source_mode": "external_git", "repository_ref": key})
        service.confirm(plan["plan_key"], plan["confirmation_required"])
        operation(service, key, "source.bind", directory_path=str(roots[key]))
        assert resolve_component_uri(project, f"mawsource://component/{key}") == roots[key]
    assert set(yaml.safe_load((project / ".maw/code-sources.yaml").read_text())["code_sources"]) == {"first", "second"}
    operation(service, "first", "source.unbind")
    assert service.inspect("first")["binding_status"] == "unbound"
    assert service.inspect("second")["binding_status"] == "bound"
    assert resolve_component_uri(project, "mawsource://component/second") == roots["second"]
    assert all((root / ".git").is_dir() for root in roots.values())


def test_command_mask_is_never_written_back_and_plaintext_is_rejected(project):
    descriptor = project / "code/device/.maw.component.yaml"
    data = yaml.safe_load(descriptor.read_text())
    data["commands"] = {"legacy": "tool --password fixture-secret", "editable": {"command": "echo before", "mode": "shell", "cwd": {"root_ref": "engineering", "relative_path": "."}, "extension": True}}
    descriptor.write_text(yaml.safe_dump(data, sort_keys=False) + "# outside commands\n")
    service = ComponentGovernanceService(project)
    detail = service.inspect("device")
    assert "fixture-secret" not in json.dumps(detail)
    commands = {item["key"]: {k: item[k] for k in ("command", "mode", "cwd")} for item in detail["commands"]}
    commands["editable"]["command"] = "echo after"
    plan = service.preview({"key": "device", "revision": detail["revision"], "action": "commands.update", "commands": commands})
    assert "fixture-secret" not in json.dumps(plan)
    assert plan["risk"] == "high"
    assert plan["changes"][0]["commands"]["editable"] == commands["editable"]
    assert plan["changes"][0]["executes_commands"] is False
    service.confirm(plan["plan_key"], plan["confirmation_required"])
    saved = yaml.safe_load(descriptor.read_text())
    assert saved["commands"]["legacy"] == data["commands"]["legacy"]
    assert saved["commands"]["editable"]["extension"] is True
    assert "# outside commands" in descriptor.read_text()
    before = descriptor.read_bytes()
    commands["legacy"]["command"] = "echo mask"
    with pytest.raises(ValueError, match="credential_forbidden"):
        operation(service, "device", "commands.update", commands=commands)
    commands.pop("legacy")
    with pytest.raises(ValueError, match="credential_forbidden"):
        operation(service, "device", "commands.update", commands=commands)
    commands = {item["key"]: {k: item[k] for k in ("command", "mode", "cwd")} for item in service.inspect("device")["commands"]}
    commands["editable"]["command"] = "tool --token fixture-token"
    with pytest.raises(ValueError, match="credential_forbidden"):
        operation(service, "device", "commands.update", commands=commands)
    assert descriptor.read_bytes() == before


def test_remove_command_keeps_following_descriptor_mapping(project):
    descriptor = project / "code/device/.maw.component.yaml"
    data = yaml.safe_load(descriptor.read_text())
    data["commands"] = {"one": "echo one", "two": {"command": "echo two", "mode": "shell", "cwd": {"root_ref": "engineering", "relative_path": "."}}}
    data["retained_extension"] = {"nested": "unchanged"}
    descriptor.write_text(yaml.safe_dump(data, sort_keys=False))
    service = ComponentGovernanceService(project)
    one = next(item for item in service.inspect("device")["commands"] if item["key"] == "one")
    operation(service, "device", "commands.update", commands={"one": {k: one[k] for k in ("command", "mode", "cwd")}})
    assert yaml.safe_load(descriptor.read_text())["retained_extension"] == data["retained_extension"]
    operation(service, "device", "commands.update", commands={})
    assert yaml.safe_load(descriptor.read_text())["retained_extension"] == data["retained_extension"]


def test_dynamic_high_priority_layer_is_unknown_not_lower_value(project):
    for name, content in (("upper.js", "export default { mode: process.env.MODE };"), ("lower.js", "export default { mode: 'lower' };")):
        (project / "code/device" / name).write_text(content)
    declare(project, {"items": [{"id": "mode", "format": "javascript", "selector": ["mode"], "write_source": 1,
        "sources": [{"root_ref": "engineering", "relative_path": p} for p in ("upper.js", "lower.js")]}]})
    item = inspect_component_governance(project, "device")["configuration"][0]
    assert item["effective_source"] == 0 and item["value"] is None
    assert item["layers"][0]["reason"] == "seed_configuration_expression_readonly"
    assert item["editable"] is True


@pytest.mark.parametrize("strategy,broken_index,expected_status,expected_value", [
    ("first_match", 0, "unknown", None),
    ("first_match", 1, "resolved", "high"),
    ("last_wins", 0, "resolved", "low"),
    ("last_wins", 1, "unknown", None),
])
def test_unreadable_layers_do_not_claim_known_effective_values(project, strategy, broken_index, expected_status, expected_value):
    service = ComponentGovernanceService(project)
    sources = []
    for index, value in enumerate(("high", "low")):
        name = f"layer-{index}.json"
        (project / "code/device" / name).write_text('{"name":' if index == broken_index else json.dumps({"name": value}))
        sources.append({"root_ref": "engineering", "relative_path": name})
    operation(service, "device", "configuration.declare", configuration={"items": [{
        "id": "name", "format": "json", "selector": ["name"], "sources": sources,
        "write_source": 1 - broken_index, "merge_strategy": strategy,
    }]})
    item = service.inspect("device")["configuration"][0]
    assert item["effective_value_status"] == expected_status
    assert item["value"] == expected_value
    assert item["layers"][broken_index]["reason"] == "seed_configuration_parse_failed"


def test_known_readonly_literal_is_resolved_not_dynamic(project):
    service = ComponentGovernanceService(project)
    path = project / "code/device/config.json"
    path.write_text('{"name":"known"}')
    operation(service, "device", "configuration.declare", configuration={"items": [{
        "id": "name", "format": "json", "selector": ["name"],
        "target": {"root_ref": "engineering", "relative_path": "config.json"},
    }]})
    path.chmod(0o444)
    try:
        item = service.inspect("device")["configuration"][0]
        assert item["value"] == "known" and item["effective_value_status"] == "resolved"
        assert item["editable"] is False and item["reason"] == "seed_configuration_file_readonly"
    finally:
        path.chmod(0o644)


def test_unknown_extensions_preserved_and_execution_hooks_rejected(project):
    descriptor = project / "code/device/.maw.component.yaml"
    data = yaml.safe_load(descriptor.read_text())
    data["configuration"] = {"vendor_extension": {"retained": True}, "items": []}
    descriptor.write_text(yaml.safe_dump(data))
    item = {"id": "name", "format": "json", "selector": ["name"], "target": {"root_ref": "engineering", "relative_path": "config.json"}}
    declare(project, {"items": [item]})
    assert yaml.safe_load(descriptor.read_text())["configuration"]["vendor_extension"] == {"retained": True}
    before = descriptor.read_bytes()
    for patch in ({"post_save": "touch /tmp/unsafe"}, {"value_schema": {"exec": "unsafe"}}, {"target": {**item["target"], "exec": "unsafe"}}):
        with pytest.raises(ValueError):
            declare(project, {"items": [{**item, **patch}]})
        assert descriptor.read_bytes() == before


def test_declaration_preview_exposes_targets_without_private_extensions(project):
    descriptor = project / "code/device/.maw.component.yaml"
    data = yaml.safe_load(descriptor.read_text())
    item = {"id": "name", "format": "json", "selector": ["name"],
            "target": {"root_ref": "engineering", "relative_path": "config.json"},
            "vendor_extension": "private-extension"}
    data["configuration"] = {"items": [item]}
    descriptor.write_text(yaml.safe_dump(data))
    before = descriptor.read_bytes()
    service = ComponentGovernanceService(project)
    public_item = {k: v for k, v in item.items() if k != "vendor_extension"}
    public_item["target"] = {"root_ref": "engineering", "relative_path": "other.json"}
    plan = service.preview({"key": "device", "revision": service.inspect("device")["revision"],
        "action": "configuration.declare", "configuration": {"items": [public_item], "source_write_paths": ["other.json"]}})
    assert plan["risk"] == "high"
    assert plan["changes"][0]["declarations"] == [public_item]
    assert plan["changes"][0]["source_write_paths"] == ["other.json"]
    assert "private-extension" not in json.dumps(plan)
    assert descriptor.read_bytes() == before
    service.confirm(plan["plan_key"], plan["confirmation_required"])
    assert yaml.safe_load(descriptor.read_text())["configuration"]["items"][0]["vendor_extension"] == "private-extension"


def test_module_scope_intersects_component_boundary(project):
    config = project / "code/device/config.json"
    config.write_text('{"name":"before"}')
    declare(project, {"items": [{"id": "name", "format": "json", "selector": ["name"], "target": {"root_ref": "engineering", "relative_path": "config.json"}}]})
    path = project / ".maw/modules.yaml"
    data = yaml.safe_load(path.read_text())
    data["modules"] = [{"key": "limited", "name": "limited", "type": "domain", "status": "active", "doc_status": "confirmed", "confidence": "high", "component_refs": ["device"], "config_paths": ["code/device/another.json"]}]
    path.write_text(yaml.safe_dump(data))
    service = ComponentGovernanceService(project)
    with pytest.raises(ValueError, match="module_scope_forbidden"):
        operation(service, "device", "configuration.patch", module_key="limited", values={"name": "after"})
    assert config.read_text() == '{"name":"before"}'
    data["modules"][0]["config_paths"] = ["code/device/config.json"]
    path.write_text(yaml.safe_dump(data))
    operation(service, "device", "configuration.patch", module_key="limited", values={"name": "after"})
    assert json.loads(config.read_text())["name"] == "after"


def test_profile_references_block_removal_but_release_app_key_does_not(project):
    path = project / ".maw/releases.customer.yaml"
    path.write_text("releases:\n  target:\n    app_key: device\n")
    assert not any(r["source_ref"] == ".maw/releases.customer.yaml" for r in inspect_component_governance(project, "device")["references"])
    path.write_text("releases:\n  target:\n    component_ref: device\n")
    detail = inspect_component_governance(project, "device")
    assert any(r["source_ref"] == ".maw/releases.customer.yaml" and r["blocking"] for r in detail["references"])
    assert detail["capabilities"]["component.remove"]["allowed"] is False


def test_invalid_descriptor_remains_visible_and_readonly(project):
    (project / "code/device/.maw.component.yaml").write_text("component: [invalid yaml\n")
    detail = inspect_component_governance(project, "device")
    assert detail["key"] == "device"
    assert detail["capabilities"]["metadata.edit"]["allowed"] is False
    assert any(d["code"] == "seed_component_descriptor_invalid" for d in detail["diagnostics"])
    assert not any(d["code"] == "seed_component_descriptor_missing" for d in detail["diagnostics"])
    assert detail["capabilities"]["metadata.edit"]["reason"] == "seed_component_descriptor_invalid"


def test_yaml_block_scalar_keeps_adjacent_mapping_on_edit_and_reset():
    original = "name: |\n  old name\nnext: unchanged # comment\n"
    edited = replace_field(original, "yaml", ("name",), "new name")
    assert 'next: unchanged # comment\n' in edited
    assert fields(edited, "yaml")[("name",)].value == "new name"
    reset = replace_field(original, "yaml", ("name",), None, remove=True)
    assert reset == "next: unchanged # comment\n"


def test_properties_escapes_are_readonly():
    assert not fields("name=hello\\nworld\n", "properties")[("name",)].editable


@pytest.mark.parametrize("fmt,text,path", [
    ("json", '{"other":1}', ("name",)), ("jsonc", '{"other":1, // keep\n}', ("name",)),
    ("yaml", "other: yes\n", ("name",)), ("yaml", "nested: {other: 1}\n", ("nested", "name")),
    ("conf", "[device]\nother=yes\n[next]\nkey=yes\n", ("device", "name")),
    ("env", "OTHER=yes\n", ("NAME",)), ("php", "<?php return ['other' => 1];", ("name",)),
    ("javascript", "export default { other: 1 };", ("name",)),
])
def test_reset_override_can_be_reestablished(fmt, text, path):
    before = fields(text, fmt)
    result = replace_field(text, fmt, path, "new value")
    after = fields(result, fmt)
    assert after[path].value == "new value"
    assert {k: v.value for k, v in before.items()} == {k: v.value for k, v in after.items() if k != path}


def test_configuration_preserves_crlf_and_file_mode(project):
    path = project / "code/device/config.env"
    original = b'NAME=before\r\nOTHER=unchanged # comment\r\n'; path.write_bytes(original); path.chmod(0o640)
    declare(project, {"items": [{"id": "name", "format": "env", "selector": ["NAME"], "target": {"root_ref": "engineering", "relative_path": "config.env"}}]})
    operation(ComponentGovernanceService(project), "device", "configuration.patch", values={"name": "after"})
    assert path.read_bytes() == original.replace(b"before", b"after")
    assert path.stat().st_mode & 0o777 == 0o640


def test_recovery_after_real_process_exit_preserves_external_edit(tmp_path):
    import os
    import subprocess
    import sys
    from mawflow_seed_kit.file_transactions import recover_file_transaction
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("original-a"); b.write_text("original-b")
    script = '''import os,sys
from pathlib import Path
from mawflow_seed_kit import file_transactions as tx
root=Path(sys.argv[1]); original=tx.atomic_write
def crash(path,text,mode=0o600):
    original(path,text,mode)
    if path == root/'a': os._exit(17)
tx.atomic_write=crash
writes=[{'source_ref':name,'root_path':str(root),'expected_hash':tx.digest('original-'+name),'original_text':'original-'+name,'proposed_hash':tx.digest('new-'+name),'proposed_text':'new-'+name,'mode':0o600,'existed':True} for name in ['a','b']]
tx.apply_file_transaction(root,plan_key='crash-process',writes=writes,backup_root=root/'backups',preflight=lambda:None,validate=lambda:{'status':'applied'})
'''
    environment = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "packages/mawflow-seed-kit/src")}
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=environment, capture_output=True)
    assert result.returncode == 17, result.stderr.decode()
    assert a.read_text() == "new-a" and b.read_text() == "original-b"
    a.write_text("external-edit-after-crash")
    recovery = recover_file_transaction(tmp_path, tmp_path / "backups/crash-process/transaction.json")
    assert recovery["status"] == "recovery_required"
    assert a.read_text() == "external-edit-after-crash" and b.read_text() == "original-b"


def test_plan_expiry_head_change_and_private_file_boundary(project):
    import subprocess
    service = ComponentGovernanceService(project)
    plan = service.preview({"action": "metadata.update", "key": "device", "revision": service.inspect("device")["revision"], "values": {"name": "new"}})
    # Persisting a preview has not changed the shared source.
    assert service.inspect("device")["name"] == "设备"
    record = service._read(plan["plan_key"])
    record["private"]["expires_at"] = "2000-01-01T00:00:00+00:00"
    service._plan_path(plan["plan_key"]).write_text(json.dumps(record))
    with pytest.raises(ValueError, match="plan_expired"):
        service.confirm(plan["plan_key"], plan["confirmation_required"])
    plan = service.preview({"action": "metadata.update", "key": "device", "revision": service.inspect("device")["revision"], "values": {"name": "new"}})
    subprocess.run(["git", "-C", str(project), "add", "."], check=True)
    subprocess.run(["git", "-C", str(project), "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "new HEAD"], check=True)
    with pytest.raises(ValueError, match="worktree_conflict"):
        service.confirm(plan["plan_key"], plan["confirmation_required"])
    assert service.inspect("device")["name"] == "设备"
    assert not subprocess.check_output(["git", "-C", str(project), "ls-files", ".local/component-governance"], text=True).strip()


def test_repository_identity_preserves_nonstandard_port():
    from mawflow_seed_kit.components import _repository_identity
    assert _repository_identity("git@example.invalid:team/repo.git") == _repository_identity("https://example.invalid:443/team/repo")
    assert _repository_identity("ssh://git@example.invalid:2222/team/repo.git") != _repository_identity("ssh://git@example.invalid:2223/team/repo.git")


def test_business_config_base_does_not_hide_legacy_src_engineering(project):
    path = project / ".maw/components.yaml"; data = yaml.safe_load(path.read_text())
    data["components"][0]["business_config_root"] = "code/device"; path.write_text(yaml.safe_dump(data))
    (project / "code/device/src").mkdir()
    descriptor = project / "code/device/.maw.component.yaml"; d = yaml.safe_load(descriptor.read_text())
    d["commands"] = {"build": "cd src && harmless-build"}; descriptor.write_text(yaml.safe_dump(d))
    detail = inspect_component_governance(project, "device")
    assert detail["paths"]["engineering"]["relative_path"] == "code/device/src"
    assert detail["commands"][0]["cwd"]["root_ref"] == "governance"


def test_clone_is_explicit_idempotent_and_binding_failure_preserves_source(project, tmp_path):
    import subprocess
    from mawflow_seed_kit.component_network import execute_git
    service = ComponentGovernanceService(project)
    plan = service.preview({"action": "component.create", "key": "external", "type": "backend",
        "source_mode": "external_git", "repository_url": "https://example.invalid/team/external.git"})
    service.confirm(plan["plan_key"], plan["confirmation_required"])
    remote = tmp_path / "remote"; remote.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "dev", str(remote)], check=True)
    (remote / "source.txt").write_text("real Git fixture")
    subprocess.run(["git", "-C", str(remote), "add", "."], check=True)
    subprocess.run(["git", "-C", str(remote), "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture"], check=True)
    calls = []
    def runner(op):
        calls.append(op["action"])
        execute_git({**op, "repository_url": str(remote)})
        subprocess.run(["git", "-C", op["directory_path"], "remote", "set-url", "origin", op["repository_url"]], check=True)
    clone = service.preview({"action": "source.clone", "key": "external", "revision": service.inspect("external")["revision"]})
    assert calls == [] and not (project / ".local/code-sources/external").exists()
    service.confirm(clone["plan_key"], clone["confirmation_required"], network_executor=runner)
    service.confirm(clone["plan_key"], clone["confirmation_required"], network_executor=runner)
    assert calls == ["source.clone"]
    assert service.inspect("external")["binding_status"] == "bound"
    assert service.operation(clone["plan_key"])["status"] == "applied"
    operation(service, "external", "source.unbind")
    assert (project / ".local/code-sources/external/source.txt").read_text() == "real Git fixture"
    with pytest.raises(ValueError, match="clone_directory_conflict"):
        service.preview({"action": "source.clone", "key": "external", "revision": service.inspect("external")["revision"]})


def test_100_components_20_fields_warm_read_budget(project, tmp_path):
    original = yaml.safe_load((project / "code/device/.maw.component.yaml").read_text())
    components = []
    for index in range(100):
        key = f"c{index:03}"
        component_path = project / "code" / key
        component_path.mkdir()
        descriptor = {**original, "component": {"key": key, "app_key": key, "type": "custom"},
            "configuration": {"items": [{"id": f"field-{field}", "format": "json", "selector": [f"field{field}"],
                "target": {"root_ref": "engineering", "relative_path": "config.json"}} for field in range(20)]}}
        (component_path / ".maw.component.yaml").write_text(yaml.safe_dump(descriptor))
        (component_path / "config.json").write_text(json.dumps({f"field{i}": "value" for i in range(20)}))
        components.append({"key": key, "app_key": key, "name": key, "type": "custom", "path": "code/" + key, "enabled": False, "subproject_ref": "default"})
    (project / ".maw/components.yaml").write_text(yaml.safe_dump({"components": components}))
    inspect_component_governance(project)
    durations, details = [], []
    for _ in range(30):
        started = time.perf_counter(); result = inspect_component_governance(project); durations.append(time.perf_counter() - started)
        assert result["count"] == 100
        started = time.perf_counter(); detail = inspect_component_governance(project, "c050"); details.append(time.perf_counter() - started)
        assert len(detail["configuration"]) == 20
    p95 = sorted(durations)[28]; detail_p95 = sorted(details)[28]
    print(json.dumps({"components": 100, "fields_each": 20, "samples": 30, "list_p95_seconds": p95, "detail_api_p95_seconds": detail_p95}))
    assert p95 <= 1.0 and detail_p95 <= 2.0

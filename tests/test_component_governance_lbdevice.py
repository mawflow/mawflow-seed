"""F8: synthetic six-component topology; never substitutes for F9 acceptance."""
import json
import subprocess

import yaml

from test_component_governance import project
from test_component_governance_matrix import operation
from mawflow_seed_kit.governance_service import ComponentGovernanceService
import pytest


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_six_component_mixed_sources_real_files_and_typed_references(project, tmp_path):
    service = ComponentGovernanceService(project)
    remotes = {"lc637": "https://example.invalid/team/lc637.git", "tomato": "https://example.invalid/team/tomato.git"}
    roots = {}
    for source, remote in remotes.items():
        root = tmp_path / source; root.mkdir(); roots[source] = root
        (root / "keep.txt").write_text("source retained")
        git(root, "init", "-qb", "dev"); git(root, "add", ".")
        git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        git(root, "remote", "add", "origin", remote)
    for key, kind, source, subpath in [
        ("server", "backend", "", ""), ("client", "frontend", "", ""),
        ("lc637-server", "backend", "lc637", "server"), ("lc637-client", "frontend", "lc637", "client"),
        ("tomato-legacy", "backend", "tomato", ""),
    ]:
        if source and subpath: (roots[source] / subpath).mkdir()
        plan = service.preview({"action": "component.create", "key": key, "type": kind,
            "source_mode": "external_git" if source else "embedded", "repository_url": remotes.get(source, ""),
            "repository_subpath": subpath})
        service.confirm(plan["plan_key"], plan["confirmation_required"])
        if source: operation(service, key, "source.bind", directory_path=str(roots[source]))
    assert service.inspect()["count"] == 6
    # Explicit consolidation groups legacy inline declarations by source; read
    # alone above did not populate code_sources.
    assert not yaml.safe_load((project / ".maw/code-sources.yaml").read_text())["code_sources"]
    operation(service, "lc637-server", "source.consolidate")
    assert len(yaml.safe_load((project / ".maw/code-sources.yaml").read_text())["code_sources"]) == 2
    assert service.inspect("lc637-server")["source"]["repository_ref"] == service.inspect("lc637-client")["source"]["repository_ref"]

    cases = [
        ("server", project / "code/server", "php", "site.php", "<?php return ['name'=>'before', 'keep'=>17];", ["name"]),
        ("device", project / "code/device", "conf", "dev.conf", "[lbSys]\nname=before\n[cloud]\nname=keep\n", ["lbSys", "name"]),
        ("client", project / "code/client", "jsonc", "manifest.json", '{/* keep */ "name":"before", "keep":17,}', ["name"]),
        ("client", project / "code/client", "javascript", "app.config.js", "export default {name:'before', keep: process.env.KEEP};", ["name"]),
        ("lc637-server", roots["lc637"] / "server", "php", "site.php", "<?php return ['name'=>'before', 'keep'=>17];", ["name"]),
        ("lc637-client", roots["lc637"] / "client", "jsonc", "manifest.json", '{/* keep */ "name":"before", "keep":17,}', ["name"]),
        ("tomato-legacy", roots["tomato"], "php", "config.php", "<?php return ['name'=>'before', 'keep'=>17];", ["name"]),
    ]
    for key, root, fmt, filename, original, selector in cases:
        config = root / filename; config.write_text(original)
        declaration = {"items": [{"id": "name", "format": fmt, "selector": selector,
            "target": {"root_ref": "engineering", "relative_path": filename}}], "source_write_paths": [filename]}
        operation(service, key, "configuration.declare", configuration=declaration)
        operation(service, key, "configuration.patch", values={"name": "after"})
        assert service.inspect(key)["configuration"][0]["value"] == "after"
        assert "keep" in config.read_text() or "KEEP" in config.read_text()
        operation(service, key, "configuration.patch", values={"name": "before"})
    descriptor = project / "code/client/.maw.component.yaml"
    data = yaml.safe_load(descriptor.read_text()); data["commands"] = {"build": "HBuilderX 人工打包"}
    descriptor.write_text(yaml.safe_dump(data, allow_unicode=True))
    assert service.inspect("client")["commands"][0]["mode"] == "manual"
    # A release application's app_key is not a component_ref.
    release = project / ".maw/releases.acceptance.yaml"
    release.write_text("releases:\n  device_application:\n    app_key: device\n")
    assert not any(r["source_ref"].endswith("releases.acceptance.yaml") for r in service.inspect("device")["references"])
    assert "example.invalid" not in json.dumps(service.inspect())


def test_repository_url_secret_and_legacy_identity_compatibility():
    from mawflow_seed_kit.repository_identity import repository_url_valid, legacy_repository_identity, repository_identity
    from mawflow_seed_kit.compiler import _binding_identity_valid
    remote = "https://example.invalid/team/repository.git"
    assert legacy_repository_identity(remote) != repository_identity(remote)
    assert _binding_identity_valid(legacy_repository_identity(remote), remote)
    assert _binding_identity_valid(repository_identity(remote), remote)
    assert not _binding_identity_valid("unrelated/repository", remote)
    for invalid in ("https://user:secret@example.invalid/team/repository.git", "https://user@example.invalid/team/repository.git", "ssh://git:secret@example.invalid/repo", "https://example.invalid:99999/repo"):
        assert not repository_url_valid(invalid)


def test_bare_nested_and_symlink_binding_fail_without_writes(project, tmp_path):
    service = ComponentGovernanceService(project)
    plan = service.preview({"action": "component.create", "key": "external", "type": "custom", "source_mode": "external_git", "repository_url": "https://example.invalid/team/external.git"})
    service.confirm(plan["plan_key"], plan["confirmation_required"])
    bare = tmp_path / "bare.git"; bare.mkdir(); git(bare, "init", "--bare", "-q")
    alias = tmp_path / "alias"; alias.symlink_to(bare, target_is_directory=True)
    for target in (bare, alias, project / "code/device"):
        with pytest.raises(ValueError):
            operation(service, "external", "source.bind", directory_path=str(target))
        assert service.inspect("external")["binding_status"] == "unbound"


def test_actual_submodule_cannot_be_adopted_as_independent_source(project, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-qb", "dev")
    (source / "config.json").write_text('{"keep":true}')
    git(source, "add", ".")
    git(source, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
    owner = tmp_path / "owner"
    owner.mkdir()
    git(owner, "init", "-q")
    git(owner, "-c", "protocol.file.allow=always", "submodule", "add", str(source), "nested")
    nested = owner / "nested"
    pointer = (nested / ".git").read_bytes()
    modules = (owner / ".gitmodules").read_bytes()
    service = ComponentGovernanceService(project)
    plan = service.preview({"action": "component.create", "key": "submodule", "type": "custom",
        "source_mode": "external_git", "repository_url": "https://example.invalid/team/source.git"})
    service.confirm(plan["plan_key"], plan["confirmation_required"])
    with pytest.raises(ValueError, match="submodule_unsupported"):
        operation(service, "submodule", "source.bind", directory_path=str(nested))
    assert service.inspect("submodule")["binding_status"] == "unbound"
    assert (nested / ".git").read_bytes() == pointer
    assert (owner / ".gitmodules").read_bytes() == modules
    assert (nested / "config.json").read_text() == '{"keep":true}'

"""Run with an installed wheel (python -I) or a materialized public payload.

No checkout import fallback, account, network or globally installed test tools.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from mawflow_seed_kit import ComponentGovernanceService, materialize_project
from mawflow_seed_kit.catalog import component_governance_contract


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def run(root):
    project = root / "project"
    materialize_project(project, project_key="distribution", name="Package smoke", profile="blank")
    git(project, "init", "-q")
    service = ComponentGovernanceService(project)
    assert service.inspect()["count"] == 0

    def cli(action, *args):
        isolated = ["-I"] if sys.flags.isolated else []
        result = subprocess.run([sys.executable, *isolated, "-m", "mawflow_seed_kit.cli", "components", action,
            "--root", str(project), *args], text=True, capture_output=True, check=True)
        return json.loads(result.stdout)

    assert cli("list")["count"] == 0

    def apply(key, action, **payload):
        if action != "component.create":
            payload["revision"] = service.inspect(key)["revision"]
        payload_file = root / "operation.json"
        payload_file.write_text(json.dumps({"key": key, "action": action, **payload}))
        plan = cli("preview", "--payload-file", str(payload_file))
        result = cli("confirm", plan["plan_key"], "--confirm", plan["confirmation_required"])
        assert service.confirm(plan["plan_key"], plan["confirmation_required"]) == result
        assert cli("status", plan["plan_key"])["status"] == "applied"
        assert cli("recover", plan["plan_key"])["status"] == "applied"
        if action == "configuration.patch":
            isolated = ["-I"] if sys.flags.isolated else []
            observation = subprocess.run([sys.executable, *isolated, "-m", "mawflow_seed_kit.cli", "components", "observe", "--root", str(project), plan["plan_key"]], text=True, capture_output=True)
            assert observation.returncode == 1
            assert json.loads(observation.stdout)["error"] == "seed_configuration_observer_not_declared"
        return result

    apply("embedded", "component.create", type="custom", name="Embedded")
    assert service.inspect("embedded")["declared_state"] == "disabled"
    apply("embedded", "metadata.update", values={"name": "Renamed"})
    apply("embedded", "component.enable")
    apply("embedded", "component.disable")
    descriptor = project / "code/embedded/.maw.component.yaml"
    descriptor_hash = hashlib.sha256(descriptor.read_bytes()).hexdigest()
    apply("embedded", "component.remove")
    assert service.inspect()["count"] == 0
    assert hashlib.sha256(descriptor.read_bytes()).hexdigest() == descriptor_hash

    source = root / "source"; source.mkdir()
    config = source / "config.json"; config.write_text('{"name":"before","items":["old"],"unrelated":17}\n')
    git(source, "init", "-qb", "dev")
    git(source, "add", ".")
    git(source, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
    git(source, "remote", "add", "origin", "https://example.invalid/team/package.git")
    apply("external", "component.create", type="custom", source_mode="external_git", repository_url="https://example.invalid/team/package.git")
    request_file = root / "cancel-request.json"
    request_file.write_text(json.dumps({"action":"source.clone", "key":"external", "revision":service.inspect("external")["revision"]}))
    network_plan = cli("preview", "--payload-file", str(request_file))
    assert cli("cancel", network_plan["plan_key"])["status"] == "cancelled"
    assert cli("status", network_plan["plan_key"])["status"] == "cancelled"
    assert service.inspect("external")["binding_status"] == "unbound"
    apply("external", "source.bind", directory_path=str(source))
    apply("external", "configuration.declare", configuration={"source_write_paths": ["config.json"], "items": [
        {"id": "name", "format": "json", "selector": ["name"], "target": {"root_ref": "engineering", "relative_path": "config.json"}},
        {"id": "items", "format": "json", "selector": ["items"], "value_schema": {"type": "array", "items": {"type": "string"}}, "target": {"root_ref": "engineering", "relative_path": "config.json"}}]})
    apply("external", "configuration.patch", values={"name": "after", "items": ["new", ""]})
    assert json.loads(config.read_text()) == {"name": "after", "items": ["new", ""], "unrelated": 17}
    detail = service.inspect("external")
    assert detail["configuration"][0]["value"] == "after"
    assert cli("show", "external")["configuration"][0]["value"] == "after"
    assert str(source) not in json.dumps(detail)
    apply("external", "source.unbind")
    apply("external", "component.remove")
    assert config.exists() and service.inspect()["count"] == 0
    return {"status": "passed", "fixtures": ["F0", "F2"], "capability_fingerprint": component_governance_contract()["fingerprint"],
            "lifecycle": True, "external_write_readback": True, "source_retained": True, "idempotent": True}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="seed-governance-package-") as directory:
        print(json.dumps(run(Path(directory))))

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ops/scripts/check-public-seed-workdir.py"
SPEC = importlib.util.spec_from_file_location("check_public_seed_workdir", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def materialize_minimal_payload(tmp_path: Path) -> Path:
    source_manifest = json.loads((ROOT / "PUBLIC_PAYLOAD_MANIFEST.json").read_text(encoding="utf-8"))
    manifest = {
        "schema": source_manifest["schema"],
        "required_paths": source_manifest["required_paths"],
        "forbidden_paths": source_manifest["forbidden_paths"],
        "smoke_commands": source_manifest["smoke_commands"],
    }
    (tmp_path / "PUBLIC_PAYLOAD_MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel_path in manifest["required_paths"]:
        path = tmp_path / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.name == "PUBLIC_PAYLOAD_MANIFEST.json":
            continue
        if path.name == "README.md" and path.parent == tmp_path:
            content = "# MAWflow Seed\n"
        elif path.suffix == ".json":
            content = "{}\n"
        else:
            content = "fixture\n"
        path.write_text(content, encoding="utf-8")
    return tmp_path / "PUBLIC_PAYLOAD_MANIFEST.json"


MAP_ASSET_PATHS = {
    ".maw/module-candidates.yaml",
    ".maw/capabilities.yaml",
    ".maw/project-signals.yaml",
    "docs/changelogs/README.md",
    "docs/technical-map/README.md",
    "docs/capabilities/_template/capability.md",
    "docs/project-signals/_template.md",
    "ops/scripts/migrate-module-changelogs.py",
    "ops/scripts/check-template-module-docs.sh",
    "ops/scripts/check-module-candidates.sh",
    "ops/scripts/check-technical-map.sh",
    "ops/scripts/extract-project-metadata.py",
}

MAP_SMOKE_COMMANDS = {
    ("python3", "ops/scripts/migrate-module-changelogs.py", "check", "--format", "json"),
    ("sh", "ops/scripts/check-template-module-docs.sh"),
    ("sh", "ops/scripts/check-module-candidates.sh"),
    ("sh", "ops/scripts/check-technical-map.sh"),
    ("python3", "ops/scripts/extract-project-metadata.py", "--format", "json"),
}


def materialize_source_payload(tmp_path: Path) -> dict[str, object]:
    manifest = json.loads((ROOT / "PUBLIC_PAYLOAD_MANIFEST.json").read_text(encoding="utf-8"))
    for rel_path in manifest["required_paths"]:
        source = ROOT / rel_path
        target = tmp_path / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return manifest


class PublicSeedWorkdirTest(unittest.TestCase):
    def test_component_governance_runs_from_materialized_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            materialize_source_payload(root)
            env = dict(os.environ, PYTHONPATH=str(root / "packages/mawflow-seed-kit/src"))
            commands = [
                [sys.executable, str(ROOT / "tests/component_governance_distribution_smoke.py")],
                [sys.executable, "-m", "mawflow_seed_kit.commands.cli", "--help"],
            ]
            for command in commands:
                result = subprocess.run(command, cwd=root, env=env, text=True,
                                        capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_real_git_checkout_metadata_is_not_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            manifest = materialize_minimal_payload(root)
            subprocess.run(["git", "init", "--quiet", str(root)], check=True)
            (root / ".git/metadata.json").write_text("not a payload JSON file")
            (root / ".git/history.md").write_text("[old](../../outside.md)")
            self.assertEqual(MODULE.check_public_workdir(root, manifest, True)["status"], "ready")

    def test_root_worktree_pointer_is_allowed_but_nested_metadata_is_blocked(self) -> None:
        for nested_directory in (False, True):
            with self.subTest(nested_directory=nested_directory), tempfile.TemporaryDirectory() as temp_name:
                root = Path(temp_name)
                manifest = materialize_minimal_payload(root)
                (root / ".git").write_text("gitdir: ../checkout/.git/worktrees/feature\n")
                self.assertEqual(MODULE.check_public_workdir(root, manifest, True)["status"], "ready")
                nested = root / "code/component/.git"
                nested.parent.mkdir(parents=True, exist_ok=True)
                if nested_directory:
                    nested.mkdir()
                else:
                    nested.write_text("gitdir: ../../somewhere\n")
                findings = MODULE.check_public_workdir(root, manifest, True)["blockers"]
                self.assertIn({"kind": "nested_git_metadata", "path": "code/component/.git"}, findings)

    def test_map_assets_are_required_and_runnable_in_materialized_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            manifest = materialize_source_payload(root)

            self.assertTrue(MAP_ASSET_PATHS.issubset(set(manifest["required_paths"])))
            self.assertTrue(MAP_SMOKE_COMMANDS.issubset({tuple(command) for command in manifest["smoke_commands"]}))

            for command in sorted(MAP_SMOKE_COMMANDS):
                completed = subprocess.run(
                    command,
                    cwd=root,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                )
                self.assertEqual(
                    completed.returncode,
                    0,
                    msg=f"command failed: {' '.join(command)}\n{completed.stdout}\n{completed.stderr}",
                )

    def test_accepts_complete_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            manifest_path = materialize_minimal_payload(root)
            summary = MODULE.check_public_workdir(root, manifest_path, strict=True)
            self.assertEqual(summary["status"], "ready")

    def test_blocks_missing_and_forbidden_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            manifest_path = materialize_minimal_payload(root)
            (root / "AGENTS.md").unlink()
            forbidden = root / ".maw/secrets.yaml"
            forbidden.parent.mkdir(parents=True, exist_ok=True)
            forbidden.write_text("source_channel: internal\n", encoding="utf-8")
            summary = MODULE.check_public_workdir(root, manifest_path, strict=True)
            self.assertEqual(summary["status"], "blocked")
            kinds = {item["kind"] for item in summary["blockers"]}
            self.assertIn("missing_required_path", kinds)
            self.assertIn("forbidden_path_present", kinds)

    def test_blocks_relative_link_escape(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            manifest_path = materialize_minimal_payload(root)
            (root / "README.md").write_text(
                "# MAWflow Seed\n\n[private](../private.md)\n",
                encoding="utf-8",
            )
            summary = MODULE.check_public_workdir(root, manifest_path, strict=True)
            self.assertEqual(summary["status"], "blocked")
            self.assertIn("relative_link_escapes_payload", {item["kind"] for item in summary["blockers"]})

    def test_allows_local_examples_but_blocks_local_runtime_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            manifest_path = materialize_minimal_payload(root)
            runtime_file = root / ".local/.maw/project.yaml"
            runtime_file.parent.mkdir(parents=True, exist_ok=True)
            runtime_file.write_text("credentials: {}\n", encoding="utf-8")

            summary = MODULE.check_public_workdir(root, manifest_path, strict=True)

            self.assertEqual(summary["status"], "blocked")
            self.assertIn("forbidden_local_runtime_file", {item["kind"] for item in summary["blockers"]})


if __name__ == "__main__":
    unittest.main()

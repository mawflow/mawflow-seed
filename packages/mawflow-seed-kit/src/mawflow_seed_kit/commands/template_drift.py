#!/usr/bin/env python3
"""Plan MAW template drift upgrades for derived projects."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import re
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import yaml


from ..catalog import SEED_VERSION
from .template_policy import load_domain, resolve_source, PolicyBlocked


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Resolve source-template drift from template_source.applied_version to target version.",
    )
    parser.add_argument(
        "--root", default=".", help="Project root. Default: current directory."
    )
    parser.add_argument(
        "--profile", default=None, help="Config profile. Default: project default."
    )
    parser.add_argument(
        "--applied-version", help="Override template_source.applied_version."
    )
    parser.add_argument("--target-version", help="Override template_source.version.")
    parser.add_argument("--source-path", help="Override template_source.local_path.")
    parser.add_argument("--git-url", help="Override template_source.git_url.")
    parser.add_argument(
        "--max-commits", type=int, default=20, help="Max commits to print. Default: 20."
    )
    parser.add_argument("--format", choices=["text", "json"], default="text")
    return parser


def run_git(args: List[str], cwd: Optional[Path] = None, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            proc.stderr.strip() or proc.stdout.strip() or f"git {' '.join(args)} failed"
        )
    return proc.stdout.strip()


def resolve_commit(repo: Path, ref: str) -> str:
    candidates = [
        ref,
        f"refs/heads/{ref}",
        f"refs/remotes/origin/{ref}",
        f"refs/tags/{ref}",
    ]
    for candidate in candidates:
        proc = subprocess.run(
            ["git", "rev-parse", "--verify", "--end-of-options", f"{candidate}^{{commit}}"],
            cwd=str(repo),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    raise RuntimeError(f"Cannot resolve template ref: {ref}")


def is_probably_commit(value: str) -> bool:
    return len(value) >= 7 and all(ch in "0123456789abcdefABCDEF" for ch in value)


def _seed_version_tuple(value: Any) -> Optional[tuple[int, int, int]]:
    parts = str(value or "").strip().split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def _seed_lock_summary(
    payload: Any, *, require_contract_fields: bool = False
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "available": False,
            "seed_version": "",
            "contract_version": None,
            "contract_fingerprint": "",
        }
    return {
        "available": not require_contract_fields or bool(
            _seed_version_tuple(payload.get("seed_version")) is not None
            and type(payload.get("contract_version")) is int
            and payload["contract_version"] > 0
            and str(payload.get("contract_fingerprint") or "").strip()
        ),
        "seed_version": str(payload.get("seed_version") or ""),
        "contract_version": payload.get("contract_version"),
        "contract_fingerprint": str(payload.get("contract_fingerprint") or ""),
    }


def inspect_seed_contract(root: Path, repo: Path, target_commit: str) -> Dict[str, Any]:
    project_path = root / ".maw" / "seed.lock"
    project_payload: Any = None
    project_error = ""
    if project_path.is_file() and not project_path.is_symlink():
        try:
            project_payload = yaml.safe_load(project_path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            project_error = str(exc)

    proc = subprocess.run(
        ["git", "show", f"{target_commit}:.maw/seed.lock"],
        cwd=str(repo),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    source_payload: Any = None
    source_error = ""
    if proc.returncode == 0:
        try:
            source_payload = yaml.safe_load(proc.stdout)
        except yaml.YAMLError as exc:
            source_error = str(exc)
    else:
        source_error = proc.stderr.strip() or "source_seed_lock_missing"

    project = _seed_lock_summary(project_payload)
    source = _seed_lock_summary(source_payload, require_contract_fields=True)
    status = "unavailable"
    message = "Seed Contract comparison is unavailable."
    if source["available"] and not project["available"]:
        status = "missing"
        message = "Project .maw/seed.lock is missing or invalid."
    elif source["available"] and project["available"]:
        project_version = _seed_version_tuple(project["seed_version"])
        source_version = _seed_version_tuple(source["seed_version"])
        if project_version is not None and source_version is not None:
            if project_version < source_version:
                status = "behind"
                message = "Project Seed Contract version is behind the source template."
            elif project_version > source_version:
                status = "ahead"
                message = (
                    "Project Seed Contract version is ahead of the source template."
                )
            elif project["contract_version"] != source["contract_version"]:
                status = "contract_drift"
                message = "Seed versions match but contract versions differ."
            elif project["contract_fingerprint"] != source["contract_fingerprint"]:
                status = "contract_drift"
                message = "Seed versions match but contract fingerprints differ."
            else:
                status = "current"
                message = "Project Seed Contract matches the source template."
        else:
            status = "contract_drift"
            message = "Seed Contract version cannot be compared as semantic x.y.z."

    return {
        "status": status,
        "message": message,
        "project": {
            **project,
            "source_ref": ".maw/seed.lock",
            "error": project_error,
        },
        "source": {
            **source,
            "source_ref": f"{target_commit}:.maw/seed.lock",
            "error": source_error,
        },
    }


def _version_context(root: Path, source: dict, profile: str | None) -> dict:
    # Only shared, non-secret identifiers belong in a portable report.
    distribution = load_domain(root, "seed-distribution", profile=profile, local=False)
    candidate = distribution.get("candidate") or {}
    candidate = candidate if isinstance(candidate, dict) else {}
    adoptions = []
    for key, record in source.items():
        if key.endswith("_adoption") and isinstance(record, dict) and record.get("capability"):
            adoptions.append({k: record[k] for k in ("capability", "source_commit", "kit_version", "scope")
                              if isinstance(record.get(k), str)})
    return {
        "operation_mode": "read_only",
        "authorization_granted": False,
        "current_session_prompt": "",  # Legacy clients must never get an executable instruction.
        "review_steps": [],
        "runtime_kit_version": SEED_VERSION,
        "recorded_applied_version": str(source.get("applied_version") or ""),
        "registered_candidate": {key: candidate[key] for key in ("source_commit", "seed_version")
                                 if isinstance(candidate.get(key), str)},
        "capability_adoptions": adoptions,
    }


def _target_conflicts(repo: Path, plan: dict) -> list[str]:
    binding = plan.get("source_binding")
    if not binding:
        return []
    target = plan["target_commit"]
    binding["matches_target"] = binding["head"] == target
    # An explicit immutable candidate can be inspected without checking it out.
    if re.fullmatch(r"[0-9a-fA-F]{40}", plan["target_version"]):
        return []
    issues = []
    if not binding["matches_target"]:
        issues.append("checkout_differs_from_target")
    if plan["target_version"] == "HEAD":
        if binding["registered_branch"] and binding["branch"] != binding["registered_branch"]:
            issues.append("checkout_off_registered_branch")
        if plan["seed_contract"]["status"] == "ahead":
            issues.append("checkout_older_than_project")
        # A development HEAD may contain newer changes. A missing, unrelated
        # or newer recorded candidate cannot certify a default HEAD as current.
        candidate = plan["registered_candidate"].get("source_commit")
        if candidate and (not re.fullmatch(r"[0-9a-fA-F]{40}", candidate) or subprocess.run(
            ["git", "merge-base", "--is-ancestor", candidate, target], cwd=repo,
            capture_output=True, timeout=30, check=False,
        ).returncode != 0):
            issues.append("registered_candidate_not_in_history")
    return issues


def compute_plan(args: argparse.Namespace) -> Dict[str, Any]:
    root = Path(args.root).expanduser().resolve()
    source = load_domain(root, "template-source", profile=args.profile).get("template_source", {})
    shared_source = load_domain(root, "template-source", profile=args.profile, local=False).get("template_source", {})
    context = _version_context(root, shared_source, args.profile)
    try:
        resolved = resolve_source(root, source, target_version=args.target_version or "",
                                  source_path=args.source_path, git_url=args.git_url or "", profile=args.profile)
    except PolicyBlocked as exc:
        return {**context, "schema": "mawflow.template_drift.plan.v2", "status": exc.status,
                "source_binding": exc.evidence.get("source_binding"),
                "source_channel": exc.channel, "source_kind": "blocked", "git_url": "",
                "target_version": args.target_version or str(source.get("version") or ""),
                "target_commit": "", "applied_version": str(source.get("applied_version") or ""),
                "behind_count": None, "ahead_count": None, "commit_range": None,
                "commits": [], "current_session_prompt": "", "message": str(exc), "evidence": exc.evidence}
    repo, tmp = resolved["repo"], resolved.get("temporary_directory")
    source_channel, source_kind = resolved["source_channel"], resolved["source_kind"]
    git_url, public_git_url = resolved["git_url"], resolved.get("public_git_url", "")
    target_version = resolved["target_version"]
    applied_version = args.applied_version or str(source.get("applied_version") or "")
    try:
        # Resolve the exact object that the source policy verified.
        binding = resolved.get("source_binding")
        if source_channel == "public_seed":
            target_commit = resolved["release"]["commit"]
        elif target_version == "HEAD":
            target_commit = binding["head"]
        else:
            target_commit = resolve_commit(repo, target_version)
        plan: Dict[str, Any] = {
            **context,
            "source_binding": binding,
            "schema": "mawflow.template_drift.plan.v2",
            "source_channel": source_channel,
            "source_kind": source_kind,
            "git_url": git_url,
            "public_git_url": public_git_url,
            "target_version": target_version,
            "target_commit": target_commit,
            "applied_version": applied_version,
            "status": "unknown",
            "behind_count": None,
            "ahead_count": None,
            "commit_range": None,
            "commits": [],
            "seed_contract": inspect_seed_contract(root, repo, target_commit),
        }

        plan["release"] = resolved.get("release", {})
        plan["target_conflicts"] = _target_conflicts(repo, plan)
        if source_channel == "public_seed" and plan["seed_contract"].get("status") == "ahead":
            plan.update(status="public_release_behind_project", message="项目 Seed 高于公共稳定版；保留现有版本，等待公共发布，不回退项目或转用内部源。", current_session_prompt="")
            return plan

        if source.get("kind") == "package" and _seed_version_tuple(applied_version):
            applied_version = "v" + applied_version
            plan["applied_version"] = applied_version
        if not applied_version:
            plan["status"] = "baseline_missing"
            plan["message"] = (
                "template_source.applied_version is empty; initialize it after this template version is adopted."
            )
            return _finish_review(plan)

        if not is_probably_commit(applied_version) and not (source_channel == "public_seed" and applied_version.startswith("v")):
            plan["status"] = "baseline_invalid"
            plan["message"] = (
                "template_source.applied_version must be a commit SHA from this version onward."
            )
            return _finish_review(plan)

        try:
            applied_commit = resolve_commit(repo, applied_version)
        except RuntimeError:
            plan.update(status="source_baseline_migration_required", current_session_prompt="",
                        message="当前基线不属于目标公开历史；先按版本、契约及发布载荷证据预览迁移，验证后再记录公开 commit，不猜测或清空旧基线。")
            return _finish_review(plan)
        plan["applied_commit"] = applied_commit

        if applied_commit == target_commit:
            seed_status = str(plan["seed_contract"].get("status") or "")
            plan["status"] = (
                "seed_contract_behind"
                if seed_status in {"behind", "missing", "contract_drift"}
                else "up_to_date"
            )
            plan["behind_count"] = 0
            plan["ahead_count"] = 0
            plan["commit_range"] = f"{applied_commit}..{target_commit}"
            if plan["status"] == "seed_contract_behind":
                plan["message"] = (
                    "Template commit baseline is current, but the project Seed "
                    "Contract requires a controlled migration."
                )
            return _finish_review(plan)

        applied_is_ancestor = (
            subprocess.run(
                ["git", "merge-base", "--is-ancestor", applied_commit, target_commit],
                cwd=str(repo),
                check=False,
            ).returncode
            == 0
        )
        target_is_ancestor = (
            subprocess.run(
                ["git", "merge-base", "--is-ancestor", target_commit, applied_commit],
                cwd=str(repo),
                check=False,
            ).returncode
            == 0
        )

        if applied_is_ancestor:
            plan["status"] = "behind"
            plan["behind_count"] = int(
                run_git(
                    ["rev-list", "--count", f"{applied_commit}..{target_commit}"],
                    cwd=repo,
                )
            )
            plan["ahead_count"] = 0
            plan["commit_range"] = f"{applied_commit}..{target_commit}"
            log = run_git(
                [
                    "log",
                    "--oneline",
                    "--decorate",
                    f"--max-count={args.max_commits}",
                    f"{applied_commit}..{target_commit}",
                ],
                cwd=repo,
            )
            plan["commits"] = [line for line in log.splitlines() if line]
        elif target_is_ancestor:
            plan["status"] = "ahead"
            plan["behind_count"] = 0
            plan["ahead_count"] = int(
                run_git(
                    ["rev-list", "--count", f"{target_commit}..{applied_commit}"],
                    cwd=repo,
                )
            )
            plan["commit_range"] = f"{applied_commit}..{target_commit}"
        else:
            left_right = run_git(
                [
                    "rev-list",
                    "--left-right",
                    "--count",
                    f"{applied_commit}...{target_commit}",
                ],
                cwd=repo,
            )
            left, right = [int(part) for part in left_right.split()]
            plan["status"] = "diverged"
            plan["ahead_count"] = left
            plan["behind_count"] = right
            plan["commit_range"] = f"{applied_commit}...{target_commit}"
        return _finish_review(plan)
    finally:
        if tmp is not None:
            tmp.cleanup()


def _finish_review(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Describe differences only. Applying a change requires a separate authorized workflow."""
    status = plan["status"]
    plan["template_status"] = "up_to_date" if status == "seed_contract_behind" else status
    contract = plan["seed_contract"]["status"]
    if plan["target_conflicts"]:
        plan.update(status="seed_target_mismatch",
                    message="绑定工作副本与预期来源不一致。保留原分支和基线，核对登记来源后按完整提交号复查。")
    elif status in {"up_to_date", "behind", "seed_contract_behind", "baseline_missing"}:
        if contract == "unavailable":
            plan.update(status="seed_contract_unavailable", message="源契约不可验证，保留现有基线。")
            return plan
        if status == "behind":
            plan["review_steps"].append("review_template_delta")
        elif status == "baseline_missing":
            plan["review_steps"].append("review_missing_baseline")
        if contract in {"behind", "missing", "contract_drift"}:
            plan["review_steps"].append("preview_contract_migration")
        if plan["review_steps"]:
            plan["review_steps"].append("recheck_baselines")
    return plan


def print_text(plan: Dict[str, Any]) -> None:
    print("Template drift plan")
    print(f"  status: {plan['status']}")
    print("  operation_mode: read_only (no execution authorization)")
    for key in ("runtime_kit_version", "recorded_applied_version", "source_binding", "registered_candidate",
                "capability_adoptions", "target_conflicts", "review_steps"):
        if key in plan:
            print(f"  {key}: {json.dumps(plan[key], ensure_ascii=False)}")
    if plan.get("template_status"):
        print(f"  template_status: {plan['template_status']}")
    print(f"  source_channel: {plan.get('source_channel') or '(missing)'}")
    print(f"  source_kind: {plan['source_kind']}")
    print(f"  git_url: {plan['git_url']}")
    if plan.get("public_git_url"):
        print(f"  public_git_url: {plan['public_git_url']}")
    print(f"  target_version: {plan['target_version']}")
    print(f"  target_commit: {plan['target_commit']}")
    print(f"  applied_version: {plan['applied_version'] or '(empty)'}")
    if plan.get("applied_commit"):
        print(f"  applied_commit: {plan['applied_commit']}")
    print(f"  behind_count: {plan['behind_count']}")
    print(f"  ahead_count: {plan['ahead_count']}")
    if plan.get("commit_range"):
        print(f"  commit_range: {plan['commit_range']}")
    if plan.get("message"):
        print(f"  message: {plan['message']}")
    if plan.get("seed_contract"):
        seed = plan["seed_contract"]
        print(f"  seed_contract_status: {seed.get('status')}")
        print(
            "  project_seed_version: "
            f"{(seed.get('project') or {}).get('seed_version') or '(missing)'}"
        )
        print(
            "  source_seed_version: "
            f"{(seed.get('source') or {}).get('seed_version') or '(unavailable)'}"
        )
    if plan.get("commits"):
        print()
        print("Commits to review:")
        for line in plan["commits"]:
            print(f"  {line}")


class TemplateDriftError(RuntimeError):
    pass


@dataclass(frozen=True)
class TemplateDriftConfig:
    root: Path
    applied_version: str = ""
    target_version: str = ""
    git_url: str = ""
    max_commits: int = 20
    source_path: str | None = None
    profile: str | None = None


def plan_template_drift(config: TemplateDriftConfig) -> dict[str, Any]:
    try:
        return compute_plan(argparse.Namespace(**config.__dict__))
    except (RuntimeError, ValueError, OSError) as exc:
        raise TemplateDriftError(str(exc)) from exc


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if not shutil.which("git"):
        raise RuntimeError("git is required")
    plan = compute_plan(args)
    if args.format == "json":
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print_text(plan)
    return 0 if plan["status"] in {"up_to_date", "behind", "ahead", "baseline_missing", "seed_contract_behind"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

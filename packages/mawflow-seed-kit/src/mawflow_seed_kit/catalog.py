from __future__ import annotations

from functools import lru_cache
import hashlib
from importlib.resources import files
import json
from typing import Any


SEED_VERSION = "2.19.1"
CONTRACT_VERSION = 2


@lru_cache(maxsize=1)
def catalog() -> dict[str, Any]:
    path = files("mawflow_seed_kit").joinpath("resources/contracts/v2/catalog.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema") != "mawflow.seed_contract_catalog.v2":
        raise RuntimeError("seed_contract_catalog_invalid")
    return payload


def contract_fingerprint() -> str:
    encoded = json.dumps(catalog(), sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


@lru_cache(maxsize=1)
def component_governance_contract() -> dict[str, Any]:
    raw = files("mawflow_seed_kit").joinpath("resources/contracts/v2/component-governance.json").read_bytes()
    return {**json.loads(raw), "fingerprint": "sha256:" + hashlib.sha256(raw).hexdigest()}


def public_catalog() -> dict[str, Any]:
    payload = catalog()
    return {
        "schema": payload["schema"],
        "contract_version": payload["contract_version"],
        "seed_version": payload["seed_version"],
        "contract_fingerprint": contract_fingerprint(),
        "required_files": list(payload["required_files"]),
        "targets": payload["targets"],
        "operations": payload["operations"],
        "profiles": payload["profiles"],
        "agent_bootstrap": payload.get("agent_bootstrap", {}),
        "governance": payload.get("governance", {}),
        "component_sources": payload["component_sources"],
        "component_governance": component_governance_contract(),
        "trust_boundary": {
            "arbitrary_paths_writable": False,
            "project_schema_can_expand_host_permissions": False,
            "credential_values_accepted": False,
        },
    }

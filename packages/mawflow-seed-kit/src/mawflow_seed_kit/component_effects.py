"""Explicit consumer observations, separate from configuration persistence.

An application opts into a bounded observation protocol on its registered local
health endpoint. A UI request cannot supply evidence, values, URLs or commands.
"""
from datetime import datetime, timezone, timedelta
import http.client
import json
from pathlib import Path
from urllib.parse import urlsplit

from .component_governance import KEY, _component_context, _revision
from .component_configuration import configuration_items
from .file_transactions import _lock, atomic_write, bounded_path, digest, read_text


def _receipt_path(service, key):
    return bounded_path(service.store, "effects/" + key + ".json")


def persisted_effect(service, record, journal_path):
    key = record["public"]["plan_key"]
    effect = {"status": "persisted", "operation_id": key,
        "persisted_at": datetime.fromtimestamp(journal_path.stat().st_mtime, timezone.utc).isoformat()}
    path = _receipt_path(service, key)
    if path.exists():
        effect.update(json.loads(read_text(path)[0]))
    return effect


def _observe_local_app(app):
    url = urlsplit(str(app.get("local_url") or ""))
    path = str(app.get("healthcheck_path") or "")
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or url.username or url.password or url.query or url.fragment
            or not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path
            or any(ord(char) < 32 for char in path)):
        raise ValueError("seed_configuration_observer_local_endpoint_required")
    connection = http.client.HTTPConnection("::1" if url.hostname == "::1" else "127.0.0.1", url.port or 80, timeout=3)
    try:
        connection.request("GET", path, headers={"Accept": "application/json"})
        response = connection.getresponse()
        body = response.read(65537)
        if response.status != 200 or len(body) > 65536:
            raise ValueError("seed_configuration_observer_response_invalid")
        result = json.loads(body)
        if not isinstance(result, dict):
            raise ValueError("seed_configuration_observer_response_invalid")
        return result
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("seed_configuration_observer_unavailable") from exc
    finally:
        connection.close()


def observe_effect(service, key):
    record = service._read(key)
    if record["public"].get("action") != "configuration.patch":
        raise ValueError("seed_configuration_effect_operation_required")
    operation = service.operation(key)
    if operation["status"] != "applied":
        raise ValueError("seed_configuration_effect_not_persisted")
    private = record["private"]
    context = _component_context(service.root, record["public"]["component_key"])
    if _revision(context) != private["governance_guard"]["revision"]:
        raise ValueError("seed_configuration_effect_stale")
    config = context["descriptor"].get("configuration", {})
    app_key = config.get("observer_app_key")
    app = context["projection"]["configs"].get(".maw/app-runtime.yaml", {}).get("app_runtime", {}).get("apps", {}).get(app_key)
    if not app or app.get("component_ref") != context["component"]["key"]:
        raise ValueError("seed_configuration_observer_not_declared")
    def verify_files():
        for write in private["private_writes"]:
            path = bounded_path(Path(write["root_path"]), write["source_ref"])
            if digest(read_text(path)[0]) != write["proposed_hash"]:
                raise ValueError("seed_configuration_effect_stale")
    path = _receipt_path(service, key)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _lock(path):
        verify_files()
        items = {item["id"]: item for item in configuration_items(context)}
        field_ids = private["governance_guard"]["configuration_field_ids"]
        if any(items.get(field, {}).get("effective_value_status") != "resolved" for field in field_ids):
            raise ValueError("seed_configuration_effect_value_unavailable")
        expected = {field: items[field]["value"] for field in field_ids}
        observed = _observe_local_app(app)
        verify_files()
        now = datetime.now(timezone.utc)
        try:
            loaded = datetime.fromisoformat(observed["loaded_at"])
            instance = observed["instance_id"]
            values = observed["configuration"]
            checks = observed.get("checks", [])
            if (observed.get("schema") != "mawflow.component_configuration.observation.v1"
                    or not isinstance(instance, str) or not KEY.fullmatch(instance)
                    or loaded.tzinfo is None or loaded > now + timedelta(seconds=2)
                    or not isinstance(values, dict) or not isinstance(checks, list) or len(checks) > 100
                    or any(not isinstance(c, dict) or not KEY.fullmatch(str(c.get("key") or "")) or type(c.get("passed")) is not bool for c in checks)):
                raise ValueError()
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("seed_configuration_observer_response_invalid") from exc
        # Compare typed values, so false cannot impersonate numeric zero.
        same = all(field in values and json.dumps(values[field], sort_keys=True) == json.dumps(value, sort_keys=True)
                   for field, value in expected.items())
        effect = {"status": "persisted", "operation_id": key, "persisted_at": operation["effect"]["persisted_at"],
            "observed_at": now.isoformat(), "runtime_app_key": app_key,
            "instance_id": instance, "configuration_ids": field_ids,
            "reason": "seed_configuration_effect_not_loaded"}
        if loaded >= datetime.fromisoformat(effect["persisted_at"]) and same:
            effect.update(status="applied", applied_at=loaded.isoformat(), reason="")
            if checks:
                effect.update(status="verified" if all(c["passed"] for c in checks) else "failed",
                    checked_at=now.isoformat(), checks=[{"key": c["key"], "passed": c["passed"]} for c in checks])
                if effect["status"] == "verified":
                    effect["verified_at"] = now.isoformat()
        atomic_write(path, json.dumps(effect, ensure_ascii=False), 0o600)
        return {**operation, "effect": effect}

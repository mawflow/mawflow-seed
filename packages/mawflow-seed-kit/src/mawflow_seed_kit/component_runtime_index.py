"""Explicit relationships between business configuration and debug indexes."""
from .catalog import catalog
from .component_governance import KEY, command_has_secret

INDEX_FIELDS = {"local_url", "local_test_entry", "api_base_path", "healthcheck_path", "test_url"}


def validate_index(context, index):
    if not index:
        return
    if (not isinstance(index, dict) or set(index) - {"app_key", "field", "scope"}
            or not KEY.fullmatch(str(index.get("app_key") or "")) or index.get("field") not in INDEX_FIELDS
            or index.get("scope", "local") not in catalog()["targets"]["runtime_app"]["fields"][index["field"]]["scope"]):
        raise ValueError("seed_configuration_runtime_index_invalid")
    app = context["projection"]["configs"].get(".maw/app-runtime.yaml", {}).get("app_runtime", {}).get("apps", {}).get(index["app_key"])
    if not app or app.get("component_ref") != context["component"]["key"]:
        raise ValueError("seed_component_runtime_identity_conflict")


def index_view(context, item, business_value, resolved):
    index = item.get("runtime_index")
    if not index:
        return None
    validate_index(context, index)
    app = context["projection"]["configs"][".maw/app-runtime.yaml"]["app_runtime"]["apps"][index["app_key"]]
    value = app.get(index["field"], "")
    hidden = bool(item.get("sensitive")) or command_has_secret(str(value))
    return {**index, "scope": index.get("scope", "local"), "value": None if hidden else value,
        "status": "unknown" if not resolved or hidden else "aligned" if value == business_value else "different",
        "authoritative_source": "business_configuration", "repair_direction": "business_to_runtime_index"}


def plan_index_repair(context, payload):
    from .component_configuration import _declarations, _target, configuration_items, plan_component_governance
    from .file_transactions import digest, read_text
    field = str(payload.get("field_id") or "")
    declaration = next((item for item in _declarations(context, validate_formats=False) if item["id"] == field), None)
    value = next((item for item in configuration_items(context) if item["id"] == field), None)
    if (not declaration or not declaration.get("runtime_index") or not value
            or value.get("sensitive") or value.get("effective_value_status") != "resolved"):
        raise ValueError("seed_configuration_runtime_index_unavailable")
    index = declaration["runtime_index"]
    validate_index(context, index)
    public, private = plan_component_governance(context["root"], context["component"]["key"], {
        "action": "runtime.update", "revision": payload["revision"], "runtime_app_key": index["app_key"],
        "scope": index.get("scope", "local"), "values": {index["field"]: value["value"]}})
    private["governance_guard"]["configuration_read_guards"] = [
        {"target": target, "hash": digest(read_text(_target(context, target))[0])}
        for target in declaration.get("sources") or [declaration["target"]]]
    public.update(action="configuration.index.repair", authoritative_source="business_configuration", business_files_modified=False)
    return public, private

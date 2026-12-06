"""Replay inputs from the existing APM scripts; no stored RCA answers."""
from uuid import UUID

SCENARIOS = {
    "product_explorer": {
        "label": "Product Explorer",
        "fixture": "fire_real_apm.py",
        "payload": dict(alert_type="ui_component_slowdown", app_name="ebikes-lwc",
                        business_transaction="load_product_explorer", failing_tier="salesforce-lwc",
                        exact_slow_function="connectedCallback()", response_time_ms=4200,
                        baseline_time_ms=150),
    },
    "incident_1": {
        "label": "Incident 1 — Product Explorer slowdown",
        "fixture": "simulate_apm.py",
        "payload": dict(alert_type="ui_component_slowdown", app_name="ebikes-lwc",
                        business_transaction="load_product_explorer", failing_tier="salesforce-lwc",
                        exact_slow_function="connectedCallback() in productExplorer", response_time_ms=5200,
                        baseline_time_ms=300),
    },
    "incident_2": {
        "label": "Incident 2 — Category filter failure",
        "fixture": "simulate_night_shift.py",
        "payload": dict(alert_type="database_query_failure", app_name="ebikes-lwc",
                        business_transaction="filter_products_by_category", failing_tier="salesforce-lwc",
                        exact_slow_function="ProductController.getProducts()", response_time_ms=5000,
                        baseline_time_ms=200),
    },
}


def build_replay(scenario: str, run_id: str):
    """Return a fresh input with a unique correlation ID; never mutate a fixture."""
    entry = SCENARIOS[scenario]
    run = UUID(run_id)
    if run.version != 4:
        raise ValueError("run_id must be a version 4 UUID")
    alert_id = f"demo-{scenario}-{run.hex}"
    return {**entry["payload"], "trace_id": alert_id}, entry["fixture"]

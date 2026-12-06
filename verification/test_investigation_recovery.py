"""Recovery/API regressions with real FastAPI routes and temporary triage files.

Run: python -m unittest test_investigation_recovery -v

Relate and Chroma are replaced by in-memory adapters. No external APIs, models,
user graph, or existing triage files are opened by these tests.
"""
import asyncio
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import BackgroundTasks
from fastapi.testclient import TestClient


class MemoryGraphAdapter:
    def __init__(self, repo_name):
        self.repo_name = repo_name
        self.nodes = {}
        self.edges = []
        self.trace = SimpleNamespace(session="test-session", emit=Mock())
        self.outcome = {"details": [], "total_commits": 0, "excluded": []}
        self.investigated = []

    def close(self):
        pass

    def make_node_id(self, kind, item_id):
        return f"{self.repo_name}::{kind}::{item_id}"

    def has_node(self, node_id):
        return node_id in self.nodes

    def get_node(self, node_id):
        return deepcopy(self.nodes.get(node_id))

    def update_node(self, node_id, properties):
        if node_id in self.nodes:
            self.nodes[node_id].update(deepcopy(properties))

    def iter_nodes(self):
        return deepcopy(list(self.nodes.items()))

    def iter_edges(self):
        return deepcopy(self.edges)

    def neighbors(self, node_id):
        return list({b if a == node_id else a for a, b, _ in self.edges if node_id in (a, b)})

    def add_alert_node(self, alert_id, message):
        node_id = self.make_node_id("alert", alert_id)
        self.nodes.setdefault(node_id, {}).update(
            node_type="alert", alert_id=alert_id, message=message
        )
        return node_id

    def link_alert_to_service(self, alert_id, service):
        alert = self.make_node_id("alert", alert_id)
        service_id = self.make_node_id("service", service)
        self.nodes.setdefault(service_id, {"node_type": "microservice", "service_name": service})
        edge = (alert, service_id, {"link_type": "fired_on"})
        if edge not in self.edges:
            self.edges.append(edge)

    def sync_commit_file_evidence(self):
        pass

    def sync_validation_evidence(self, records):
        pass

    def investigate_candidates(self, alert_id, emit=True):
        self.investigated.append((str(alert_id), emit))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return deepcopy(self.outcome)

    def get_commit_context(self, commit_id):
        return {"pr_id": "pr-a", "ticket_id": "ticket-a", "jira_owner": "Engineer",
                "diff_summary": (self.get_node(self.make_node_id("commit", commit_id)) or {}).get("diff_summary")}


class InvestigationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        source = Path(__file__).resolve().parents[1]
        store_spec = importlib.util.spec_from_file_location("isolated_recovery_store", source / "triage_store.py")
        self.store = importlib.util.module_from_spec(store_spec)
        store_spec.loader.exec_module(self.store)
        self.store.STORE_FILE = self.root / "triage.json"

        graph_module = ModuleType("graph_manager")
        graph_module.GraphManager = MemoryGraphAdapter
        chroma_module = ModuleType("chroma_manager")
        chroma_module.chroma_manager = SimpleNamespace(
            query_semantic_similarity=Mock(return_value={"ids": [[]], "distances": [[]], "documents": [[]]})
        )
        llm_module = ModuleType("llm_client")
        llm_module.generate_text = Mock(side_effect=AssertionError("No live LLM allowed in this test"))
        jira_module = ModuleType("jira_service")
        jira_module.push_blueprint_to_jira = Mock(side_effect=AssertionError("No Jira writes allowed in this test"))
        self.modules = patch.dict(sys.modules, {
            "graph_manager": graph_module,
            "chroma_manager": chroma_module,
            "triage_store": self.store,
            "llm_client": llm_module,
            "jira_service": jira_module,
        })
        self.modules.start()
        main_spec = importlib.util.spec_from_file_location("isolated_recovery_main", source / "main.py")
        self.main = importlib.util.module_from_spec(main_spec)
        main_spec.loader.exec_module(self.main)
        self.graph = self.main.graph_manager
        self.rulebook = patch.object(self.main, "fetch_live_github_rulebook", AsyncMock(return_value="Test rulebook"))
        self.rulebook.start()
        # Fail immediately if a test accidentally attempts outbound HTTP.
        self.network = patch("httpx.AsyncClient.send", side_effect=AssertionError("No external HTTP allowed in this test"))
        self.network.start()
        self.client = TestClient(self.main.app, base_url="http://localhost", client=("127.0.0.1", 50000))
        self.client.__enter__()

    def tearDown(self):
        self.main._active_investigations.clear()
        self.main._pending_investigation_inputs.clear()
        self.client.__exit__(None, None, None)
        self.network.stop()
        self.rulebook.stop()
        self.modules.stop()
        self.temp.cleanup()

    def alert(self, alert_id="incident-a", service="example-api", message="Read operation timed out", **props):
        node = self.graph.add_alert_node(alert_id, message)
        values = {"source": "appdynamics", "last_observed_at": "2026-01-01T12:00:00+00:00", **props}
        if service:
            values["service"] = service
            self.graph.link_alert_to_service(alert_id, service)
        self.graph.update_node(node, values)
        return node

    def saved_result(self, alert_id="incident-a", validated=False):
        record = {
            "alert_id": alert_id, "service": "example-api",
            "status": "validated" if validated else "awaiting_validation",
            "candidates": [{"commit_id": "change-a", "rank": 1, "final_score": 0.72}],
            "feedback": {"correct_commit_id": "change-a", "incorrect_commit_ids": []} if validated else None,
            "rca_message": "Previously saved result",
        }
        self.store.save_triage(record)
        return record

    def retry(self, alert_id="incident-a"):
        return self.client.post(f"/api/incidents/{alert_id}/investigate", json={})

    def eligible_change(self, alert_id="incident-a"):
        """A small typed adapter response; the native graph is not exercised."""
        alert = self.graph.make_node_id("alert", alert_id)
        service = self.graph.make_node_id("service", "example-api")
        deployment = self.graph.make_node_id("deployment", "deployment-a")
        pr = self.graph.make_node_id("pr", "pr-a")
        commit = self.graph.make_node_id("commit", "change-a")
        self.graph.nodes[deployment] = {"node_type": "deployment", "deployment_id": "deployment-a", "status": "success"}
        self.graph.nodes[pr] = {"node_type": "pr", "pr_id": "pr-a"}
        self.graph.nodes[commit] = {"node_type": "commit", "commit_id": "change-a", "diff_summary": "Read timeout was reduced", "raw_diff": "-timeout = 30\n+timeout = 1"}
        rows = [(alert, service, "fired_on"), (deployment, service, "updates"),
                (pr, deployment, "deployed_in"), (commit, pr, "included_in")]
        for a, b, rel in rows:
            edge = (a, b, {"link_type": rel})
            if edge not in self.graph.edges:
                self.graph.edges.append(edge)
        path = [alert, service, deployment, pr, commit]
        evidence = {
            "path_ids": path,
            "nodes": [{"id": item, "properties": deepcopy(self.graph.nodes[item])} for item in path],
            "edges": [{"id": f"edge-{i}", "source": a, "target": b, "relationship": rel} for i, (a, b, rel) in enumerate(rows)],
        }
        self.graph.outcome = {"details": [{
            "commit_id": "change-a", "evidence": evidence, "path": ["alert", "service", "deployment", "pr", "commit"],
            "graph_score": 0.33, "feedback_score": 0.5, "feedback_baseline": 0.5,
            "feedback_confirmed": 0, "feedback_rejected": 0, "feedback_alerts": [],
            "component_matches": [], "warnings": [], "changed_files": ["service.py"],
        }], "total_commits": 1, "excluded": []}
        return [{"commit_id": "change-a", "rank": 1, "final_score": 0.84,
                 "semantic_score": 0.9, "graph_score": 0.33, "feedback_score": 0.5,
                 "reason": "Timeout change matches the observation", "ranking_source": "test_adapter"}]

    def test_retry_keeps_exact_alert_id_and_does_not_replace_another_result(self):
        self.alert("selected-incident", failing_tier="example-api", exact_slow_function="read()")
        self.alert("different-incident")
        other = self.saved_result("different-incident")
        nodes_before = set(self.graph.nodes)
        response = self.retry("selected-incident")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["alert_id"], "selected-incident")
        self.assertEqual(response.json()["status"], "queued")
        self.assertEqual(self.graph.investigated, [("selected-incident", True)])
        self.assertEqual(set(self.graph.nodes), nodes_before)
        saved = self.store.get_triage("selected-incident")
        self.assertEqual(saved["status"], "inconclusive")
        self.assertEqual(saved["candidates"], [])
        self.assertEqual(self.store.get_triage("different-incident"), other)
        detail = self.client.get("/api/incidents/selected-incident").json()
        self.assertEqual(detail["investigation"]["status"], "inconclusive")
        self.assertTrue(detail["investigation"]["can_retry"])

    def test_active_job_is_deduplicated_and_read_endpoints_do_not_start_work(self):
        self.alert()
        first_tasks = BackgroundTasks()
        second_tasks = BackgroundTasks()
        first = self.main._queue_investigation(self.main._stored_alert("incident-a"), first_tasks)
        second = self.main._queue_investigation(self.main._stored_alert("incident-a"), second_tasks)
        self.assertEqual(first["status"], "queued")
        self.assertEqual(second["status"], "queued")
        self.assertEqual(len(first_tasks.tasks), 1)
        self.assertEqual(len(second_tasks.tasks), 0)
        self.assertFalse(second["investigation"]["can_retry"])
        self.assertEqual(self.client.get("/api/incidents").json()[0]["investigation"]["status"], "queued")
        self.assertEqual(self.client.get("/api/incidents/incident-a").json()["investigation"]["status"], "queued")
        self.assertEqual(self.graph.investigated, [])
        asyncio.run(first_tasks())
        self.assertNotIn("incident-a", self.main._active_investigations)
        self.assertEqual(self.store.get_triage("incident-a")["status"], "inconclusive")

    def test_restart_reports_interrupted_instead_of_perpetually_pending(self):
        for stale_state in ("queued", "running"):
            with self.subTest(stale_state=stale_state):
                self.alert(rca_run_status=stale_state, rca_run_message="Old process was working")
                response = self.client.get("/api/incidents/incident-a")
                self.assertEqual(response.status_code, 200)
                info = response.json()["investigation"]
                self.assertEqual(info["status"], "interrupted")
                self.assertTrue(info["can_retry"])
                self.assertEqual(self.client.get("/api/incidents").json()[0]["investigation"]["status"], "interrupted")
        self.assertEqual(self.graph.investigated, [])

    def test_validated_result_is_immutable_and_not_scheduled(self):
        self.alert()
        record = self.saved_result(validated=True)
        response = self.retry()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "validated")
        self.assertFalse(response.json()["investigation"]["can_retry"])
        self.assertEqual(self.store.get_triage("incident-a"), record)
        self.assertEqual(self.graph.investigated, [])
        self.assertEqual(self.main._active_investigations, {})

    def test_pipeline_exception_is_saved_and_exposed_as_error(self):
        self.alert()
        self.graph.outcome = RuntimeError("Evidence query failed")
        response = self.retry()
        self.assertEqual(response.status_code, 200)
        record = self.store.get_triage("incident-a")
        self.assertEqual(record["status"], "error")
        self.assertIn("Evidence query failed", record["rca_message"])
        detail = self.client.get("/api/incidents/incident-a").json()
        self.assertEqual(detail["investigation"]["status"], "error")
        self.assertTrue(detail["investigation"]["can_retry"])

    def test_failed_or_inconclusive_retry_preserves_previous_candidates(self):
        self.alert()
        previous = self.saved_result()
        for outcome, state in ((RuntimeError("Evidence query failed"), "error"),
                               ({"details": [], "total_commits": 0, "excluded": []}, "inconclusive")):
            with self.subTest(state=state):
                self.graph.outcome = outcome
                self.assertEqual(self.retry().status_code, 200)
                self.assertEqual(self.store.get_triage("incident-a"), previous)
                # The detail endpoint must keep saved RCA accessible even when
                # reconstruction of an older record's graph path fails.
                detail = self.client.get("/api/incidents/incident-a")
                self.assertEqual(detail.status_code, 200)
                self.assertEqual(detail.json()["triage"], previous)
                self.assertEqual(detail.json()["investigation"]["status"], state)

    @staticmethod
    def apm_payload():
        return {
            "trace_id": "original-trace-id", "alert_type": "slow_response", "app_name": "sample-app",
            "business_transaction": "read", "failing_tier": "example-api", "exact_slow_function": "read()",
            "response_time_ms": 900, "baseline_time_ms": 100,
        }

    def test_duplicate_apm_delivery_recovers_missing_rca_without_new_alert(self):
        payload = self.apm_payload()
        tasks = BackgroundTasks()
        asyncio.run(self.main._ingest_apm_trace(self.main.APMPayload(**payload), tasks))
        self.assertEqual(len(tasks.tasks), 1)
        self.main._active_investigations.clear()  # Simulate loss of an in-process job on restart.
        nodes_before = set(self.graph.nodes)
        response = self.client.post("/webhook/appdynamics", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["alert_id"], payload["trace_id"])
        self.assertIn("missing RCA", response.json()["message"])
        self.assertEqual(set(self.graph.nodes), nodes_before)
        self.assertEqual(self.store.get_triage(payload["trace_id"])["status"], "inconclusive")

    def test_duplicate_datadog_delivery_recovers_missing_rca_without_new_alert(self):
        payload = {"alert_id": "original-monitor-id", "status": "Alert", "title": "Read timed out", "service": "example-api"}
        tasks = BackgroundTasks()
        asyncio.run(self.main.datadog_webhook(self.main.DatadogWebhookPayload(**payload), tasks))
        self.main._active_investigations.clear()
        nodes_before = set(self.graph.nodes)
        response = self.client.post("/webhook/alert", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["alert_id"], payload["alert_id"])
        self.assertIn("missing RCA", response.json()["message"])
        self.assertEqual(set(self.graph.nodes), nodes_before)
        self.assertEqual(self.store.get_triage(payload["alert_id"])["status"], "inconclusive")

    def test_missing_or_ambiguous_service_does_not_create_an_investigation(self):
        self.alert(service=None)
        self.assertEqual(self.retry().status_code, 422)
        self.assertEqual(self.retry("absent-alert").status_code, 404)
        self.graph.link_alert_to_service("incident-a", "api-one")
        self.graph.link_alert_to_service("incident-a", "api-two")
        self.assertEqual(self.retry().status_code, 422)
        self.assertEqual(self.main._active_investigations, {})
        self.assertEqual(self.store.list_triage(), [])

    def test_stored_input_uses_persisted_apm_fields_or_unique_service_edge(self):
        node = self.alert(service=None, appdynamics_error_msg="Actual APM observation", datadog_message="Original monitor observation")
        self.graph.link_alert_to_service("incident-a", "unique-api")
        restored = self.main._stored_alert("incident-a")
        self.assertEqual(restored.alert_id, "incident-a")
        self.assertEqual(restored.service, "unique-api")
        self.assertEqual(restored.error_msg, "Actual APM observation")
        self.graph.update_node(node, {"failing_tier": "trace-api", "service": "monitor-api"})
        self.assertEqual(self.main._stored_alert("incident-a").service, "trace-api")

    def test_wrapper_failure_is_visible_and_releases_active_job(self):
        self.alert()
        tasks = BackgroundTasks()
        self.main._queue_investigation(self.main._stored_alert("incident-a"), tasks)
        with patch.object(self.main, "get_triage", side_effect=ValueError("Unreadable triage store")):
            asyncio.run(tasks())
        self.assertEqual(self.main._active_investigations, {})
        info = self.client.get("/api/incidents/incident-a").json()["investigation"]
        self.assertEqual(info["status"], "error")
        self.assertIn("Unreadable triage store", info["message"])

    def test_new_alert_without_job_is_not_claimed_to_be_pending(self):
        self.alert()
        detail = self.client.get("/api/incidents/incident-a").json()
        self.assertEqual(detail["investigation"]["status"], "not_started")
        self.assertIsNone(detail["triage"])
        self.assertTrue(detail["investigation"]["can_retry"])
        self.assertEqual(self.graph.investigated, [])

    def test_changed_webhook_evidence_coalesces_one_followup_investigation(self):
        monitor = {"alert_id": "original-trace-id", "status": "Alert", "title": "Monitor timeout", "service": "example-api"}
        initial_tasks = BackgroundTasks()
        asyncio.run(self.main.datadog_webhook(self.main.DatadogWebhookPayload(**monitor), initial_tasks))
        original_process = self.main.process_alert_background
        inputs = []

        async def receive_trace_during_first_pass(alert):
            inputs.append(alert.error_msg)
            if len(inputs) == 1:
                for function in ("early_trace()", "latest_trace()"):
                    payload = {**self.apm_payload(), "exact_slow_function": function}
                    followup_tasks = BackgroundTasks()
                    await self.main._ingest_apm_trace(self.main.APMPayload(**payload), followup_tasks)
                    self.assertEqual(len(followup_tasks.tasks), 0)
            return await original_process(alert)

        with patch.object(self.main, "process_alert_background", receive_trace_during_first_pass):
            asyncio.run(initial_tasks())
        self.assertEqual(len(inputs), 2)
        self.assertEqual(inputs[0], "Monitor timeout")
        self.assertIn("latest_trace()", inputs[1])
        self.assertEqual(self.graph.investigated, [("original-trace-id", True), ("original-trace-id", True)])
        self.assertEqual(self.main._active_investigations, {})
        self.assertEqual(self.main._pending_investigation_inputs, {})
        self.assertEqual(self.store.get_triage("original-trace-id")["status"], "inconclusive")

    def test_successful_rerun_persists_new_result_and_captured_evidence(self):
        self.alert()
        leaderboard = self.eligible_change()
        with patch.object(self.main, "rank_candidate_commits", return_value=leaderboard):
            self.assertEqual(self.retry().status_code, 200)
        record = self.store.get_triage("incident-a")
        self.assertEqual(record["status"], "awaiting_validation")
        self.assertEqual(record["candidates"][0]["commit_id"], "change-a")
        self.assertEqual(record["graph_evidence"][0]["commit_id"], "change-a")
        detail = self.client.get("/api/incidents/incident-a").json()
        self.assertEqual(detail["investigation"]["status"], "completed")
        self.assertEqual(detail["lineages"][0]["commit_id"], "change-a")

    def test_feedback_submitted_during_ranking_is_retained(self):
        self.alert()
        previous = self.saved_result()
        leaderboard = self.eligible_change()
        feedback = {"correct_commit_id": "change-a", "incorrect_commit_ids": []}

        def rank_after_feedback(*args):
            self.store.record_feedback("incident-a", feedback)
            return leaderboard

        with patch.object(self.main, "rank_candidate_commits", side_effect=rank_after_feedback):
            self.assertEqual(self.retry().status_code, 200)
        saved = self.store.get_triage("incident-a")
        self.assertEqual(saved["status"], "validated")
        self.assertEqual(saved["feedback"], feedback)
        self.assertEqual(saved["candidates"], previous["candidates"])

    def test_feedback_between_read_and_atomic_save_is_not_overwritten(self):
        self.alert()
        previous = self.saved_result()
        leaderboard = self.eligible_change()
        feedback = {"correct_commit_id": "change-a", "incorrect_commit_ids": []}
        original_save = self.store.save_triage

        def validate_immediately_before_save(record, **kwargs):
            self.store.record_feedback("incident-a", feedback)
            return original_save(record, **kwargs)

        with patch.object(self.main, "rank_candidate_commits", return_value=leaderboard), \
                patch.object(self.main, "save_triage", side_effect=validate_immediately_before_save):
            self.assertEqual(self.retry().status_code, 200)
        saved = self.store.get_triage("incident-a")
        self.assertEqual(saved["status"], "validated")
        self.assertEqual(saved["feedback"], feedback)
        self.assertEqual(saved["candidates"], previous["candidates"])


if __name__ == "__main__":
    unittest.main()

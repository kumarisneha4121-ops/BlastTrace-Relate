"""Run with python test_graph.py. Does not touch the application's graph."""
from pathlib import Path
from tempfile import TemporaryDirectory
from graph_manager import GraphManager


def test_root_cause_traversal():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "test.rl"
        g = GraphManager("ebikes-lwc", path)
        try:
            alert = g.add_alert_node("ALERT-101", "Checkout service is returning HTTP 500")
            service = g.add_service_node("checkout-service")
            deployment = g.add_deployment_node("DEPLOY-501", "production", "success")
            pr = g.add_pr_node("42")
            commit = g.add_commit_node("abc123")
            g.link_alert_to_service("ALERT-101", "checkout-service")
            g.link_deployment_to_service("DEPLOY-501", "checkout-service")
            g.link_pr_to_deployment("42", "DEPLOY-501")
            g.link_commit_to_pr("abc123", "42")
            assert set(g.get_candidate_root_cause_nodes("ALERT-101")) == {"abc123"}
            assert g.shortest_path(alert, commit) == [alert, service, deployment, pr, commit]
            assert g.get_candidate_details("ALERT-101")[0]["graph_score"] == 0.33
            assert g.get_candidate_root_cause_nodes("not-found") == []
            other = g.add_commit_node("unconnected")
            assert g.shortest_path(alert, other) == []
            assert set(g.get_candidate_root_cause_nodes("ALERT-101")) == {"abc123"}
            print("PASS: original RCA traversal, shortest path, disconnected commit and path score")

            jira = g.add_jira_node("SFDC-TEST", "Test requirement", "Details", "Engineer")
            env = g.add_environment_node("production")
            g.link_ticket_to_commit("SFDC-TEST", "abc123")
            g.link_service_to_environment("checkout-service", "production")
            g.link_ticket_to_commit("SFDC-TEST", "abc123")
            assert len(g.iter_edges()) == 6
            assert g.get_commit_context("abc123")["ticket_id"] == "SFDC-TEST"
            assert g.get_commit_context("abc123")["jira_owner"] == "Engineer"
            g.update_commit_context("abc123", "Updated summary")
            g.update_node(jira, {"blueprint": "Test plan"})
            g.add_commit_node("abc123")
            assert g.get_node(commit)["diff_summary"] == "Updated summary"
            assert g.get_node(jira)["blueprint"] == "Test plan"
            g.apply_triage_feedback([alert, service, deployment, pr, commit], [], "abc123", [])
            assert g.get_edge_data(alert, service)["weight"] == 1.15
            assert g.calculate_feedback_score("abc123") == 0.65
            g.link_alert_to_service("ALERT-101", "checkout-service")
            assert g.get_edge_data(alert, service)["weight"] == 1.15
            print("PASS: metadata, context, repeated writes and feedback")

            g.link_ticket_to_commit("SFDC-TEST", "late-commit")
            late = g.make_node_id("commit", "late-commit")
            assert g.get_node(late)["is_stub"] is True
            g.add_commit_node("late-commit")
            assert g.get_node(late)["is_stub"] is False
            assert g.get_node(late)["commit_id"] == "late-commit"
            g.link_nodes(jira, service, "predicted_impact")
            assert service in g.successors(jira)
            g.remove_predicted_impacts(jira)
            assert service not in g.successors(jira)
            assert g.get_edge_data(jira, commit) is not None
            print("PASS: stub hydration and predicted-impact refresh")
        finally:
            g.close()
        reopened = GraphManager("ebikes-lwc", path)
        try:
            assert reopened.get_node(commit)["diff_summary"] == "Updated summary"
            assert reopened.calculate_feedback_score("abc123") == 0.65
            assert set(reopened.get_candidate_root_cause_nodes("ALERT-101")) == {"abc123", "late-commit"}
            assert reopened.get_edge_data(alert, service)["weight"] == 1.15
            assert reopened.get_node(env) is not None
            reopened.reset_graph()
            assert reopened.iter_nodes() == []
            assert reopened.iter_edges() == []
            print("PASS: persistent storage, reopen and reset")
        finally:
            reopened.close()
    print("ALL GRAPH TESTS PASSED")


if __name__ == "__main__":
    test_root_cause_traversal()

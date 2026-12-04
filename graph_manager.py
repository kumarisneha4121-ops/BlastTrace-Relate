"""BlastTrace graph operations backed by the embedded Relate database."""
from pathlib import Path
from relate_client import RelateClient

GRAPH_PATH = Path(__file__).resolve().parent / "data" / "blasttrace.rl"

class GraphManager:
    def __init__(self, repo_name: str, db_path=None):
        self.repo_name = self.clean_identifier(repo_name)
        if db_path is None:
            db_path = GRAPH_PATH
        self.db = RelateClient(db_path)

    def clean_identifier(self, name: str) -> str:
        return str(name).replace("::", "_")

    def make_node_id(self, node_type: str, item_id: str) -> str:
        clean_type = self.clean_identifier(node_type)
        clean_item = self.clean_identifier(item_id)
        return f"{self.repo_name}::{clean_type}::{clean_item}"

    def _upsert_node(self, node_id, **properties):
        properties.update(repo_scope=self.repo_name, is_stub=False)
        self.db.fetch("""
            MERGE (n:Entity {id: $id})
            SET n += $props
        """, {"id": node_id, "props": properties})
        return node_id

    def get_node(self, node_id):
        rows = self.db.fetch("""
            MATCH (n:Entity {id: $id})
            RETURN properties(n) AS props
        """, {"id": node_id})
        return self._node_properties(rows[0]["props"]) if rows else None

    def add_jira_node(self, jira_id, title, description, jira_owner="Unassigned"):
        return self._upsert_node(self.make_node_id("jira", jira_id),
            node_type="jira ticket", jira_id=jira_id, title=title,
            description=description, jira_owner=jira_owner)

    def add_commit_node(self, commit_id, diff_summary=None):
        node_id = self.make_node_id("commit", commit_id)
        self.db.fetch("""
            MERGE (n:Entity {id: $id})
            SET n.node_type = 'commit', n.commit_id = $commit_id,
                n.repo_scope = $repo, n.is_stub = false,
                n.feedback_score = coalesce(n.feedback_score, 0.50),
                n.diff_summary = coalesce($summary, n.diff_summary, 'No summary')
        """, {"id": node_id, "commit_id": commit_id,
              "repo": self.repo_name, "summary": diff_summary or None})
        return node_id

    def update_commit_context(self, commit_id: str, diff_summary: str):
        node_id = self.add_commit_node(commit_id)
        self.db.fetch("""
            MATCH (n:Entity {id: $id}) SET n.diff_summary = $summary
        """, {"id": node_id, "summary": diff_summary})

    def add_pr_node(self, pr_id):
        return self._upsert_node(self.make_node_id("pr", pr_id),
            node_type="pr", pr_id=pr_id)

    def add_deployment_node(self, deployment_id, environment=None, status=None):
        return self._upsert_node(self.make_node_id("deployment", deployment_id),
            node_type="deployment", deployment_id=deployment_id,
            environment=environment, status=status)

    def add_service_node(self, service_name):
        return self._upsert_node(self.make_node_id("service", service_name),
            node_type="microservice", service_name=service_name)

    def add_environment_node(self, environment_name):
        return self._upsert_node(self.make_node_id("environment", environment_name),
            node_type="environment", environment_name=environment_name)

    def add_alert_node(self, alert_id, message):
        return self._upsert_node(self.make_node_id("alert", alert_id),
            node_type="alert", alert_id=alert_id, message=message)

    def link_nodes(self, source_id: str, target_id: str,
                   relationship_type: str, weight: float = 1.0) -> bool:
        # A single LINK per ordered pair mirrors the original nx.DiGraph.
        self.db.fetch("""
            MERGE (a:Entity {id: $source})
            ON CREATE SET a += $source_props
            MERGE (b:Entity {id: $target})
            ON CREATE SET b += $target_props
            MERGE (a)-[r:LINK]->(b)
            ON CREATE SET r.weight = $weight
            SET r.link_type = $link_type,
                r.weight = coalesce(r.weight, $weight)
        """, {"source": source_id, "target": target_id,
              "source_props": self._stub_properties(source_id),
              "target_props": self._stub_properties(target_id),
              "weight": weight, "link_type": relationship_type})
        return True

    def save_graph(self):
        # Compatibility for the existing codebase indexer; writes auto-commit.
        pass

    def close(self):
        self.db.close()

    def link_ticket_to_service(self, ticket_id, service_name):
        return self.link_nodes(self.make_node_id("jira", ticket_id), self.make_node_id("service", service_name), "affects", weight=1.0)

    def link_ticket_to_commit(self, ticket_id, commit_id):
        return self.link_nodes(self.make_node_id("jira", ticket_id), self.make_node_id("commit", commit_id), "implemented_by", weight=1.0)

    def link_commit_to_pr(self, commit_id, pr_id):
        return self.link_nodes(self.make_node_id("commit", commit_id), self.make_node_id("pr", pr_id), "included_in", weight=1.0)

    def link_pr_to_deployment(self, pr_id, deployment_id):
        return self.link_nodes(self.make_node_id("pr", pr_id), self.make_node_id("deployment", deployment_id), "deployed_in", weight=1.0)

    def link_deployment_to_service(self, deployment_id, service_name):
        return self.link_nodes(self.make_node_id("deployment", deployment_id), self.make_node_id("service", service_name), "updates", weight=1.0)

    def link_service_to_service(self, source_service, target_service):
        return self.link_nodes(self.make_node_id("service", source_service), self.make_node_id("service", target_service), "depends_on", weight=1.0)
    
    def link_alert_to_service(self, alert_id, service_name):
        return self.link_nodes(self.make_node_id("alert", alert_id), self.make_node_id("service", service_name), "fired_on", weight=1.0)

    def link_service_to_environment(self, service_name, environment_name):
        return self.link_nodes(self.make_node_id("service", service_name), self.make_node_id("environment", environment_name), "runs_in", weight=1.0)

    def link_environment_to_deployment(self, environment_name, deployment_id):
        return self.link_nodes(self.make_node_id("environment", environment_name), self.make_node_id("deployment", deployment_id), "received", weight=1.0)

    def link_deployment_to_pr(self, deployment_id, pr_id):
        return self.link_nodes(self.make_node_id("deployment", deployment_id), self.make_node_id("pr", pr_id), "contains_pr", weight=1.0)

    def link_pr_to_commit(self, pr_id, commit_id):
        return self.link_nodes(self.make_node_id("pr", pr_id), self.make_node_id("commit", commit_id), "contains_commit", weight=1.0)

    def link_commit_to_jira(self, commit_id, ticket_id):
        return self.link_nodes(self.make_node_id("commit", commit_id), self.make_node_id("jira", ticket_id), "fixes_ticket", weight=1.0)

    @staticmethod
    def _node_properties(props):
        return {k: v for k, v in props.items() if k != "id"}

    @staticmethod
    def _stub_properties(node_id):
        parts = node_id.split("::", 2)
        kind = parts[1] if len(parts) > 1 else "unknown"
        props = {"node_type": kind, "is_stub": True}
        if len(parts) == 3:
            props["repo_scope"] = parts[0]
            if kind == "service":
                props["service_name"] = parts[2]
        return props

    def has_node(self, node_id):
        return self.get_node(node_id) is not None

    def update_node(self, node_id, properties):
        self.db.fetch("MATCH (n:Entity {id: $id}) SET n += $props", {"id": node_id, "props": properties})

    def iter_nodes(self):
        rows = self.db.fetch("MATCH (n:Entity) RETURN n.id AS id, properties(n) AS props")
        return [(r["id"], self._node_properties(r["props"])) for r in rows]

    def iter_edges(self):
        rows = self.db.fetch("MATCH (a:Entity)-[r:LINK]->(b:Entity) RETURN a.id AS source, b.id AS target, properties(r) AS props")
        return [(r["source"], r["target"], r["props"]) for r in rows]

    def get_edge_data(self, source, target):
        rows = self.db.fetch("MATCH (a:Entity {id: $source})-[r:LINK]->(b:Entity {id: $target}) RETURN properties(r) AS props", {"source": source, "target": target})
        return rows[0]["props"] if rows else None

    def remove_predicted_impacts(self, jira_node_id):
        self.db.fetch("MATCH (a:Entity {id: $id})-[r:LINK]->(b:Entity) WHERE r.link_type = 'predicted_impact' DELETE r", {"id": jira_node_id})

    def neighbors(self, node_id):
        rows = self.db.fetch("MATCH (a:Entity {id: $id})-[:LINK]-(b:Entity) RETURN DISTINCT b.id AS id", {"id": node_id})
        return [r["id"] for r in rows]

    def successors(self, node_id):
        rows = self.db.fetch("MATCH (a:Entity {id: $id})-[:LINK]->(b:Entity) RETURN DISTINCT b.id AS id", {"id": node_id})
        return [r["id"] for r in rows]

    def shortest_path(self, source, target):
        if source == target:
            return [source] if self.has_node(source) else []
        rows = self.db.fetch("""
            MATCH (a:Entity {id: $source}), (b:Entity {id: $target})
            MATCH p = shortestPath((a)-[:LINK*]-(b))
            RETURN [n IN nodes(p) | n.id] AS path
        """, {"source": source, "target": target})
        return rows[0]["path"] if rows and rows[0]["path"] else []

    def reset_graph(self):
        self.db.fetch("MATCH (n:Entity) DETACH DELETE n")

    def get_candidate_root_cause_nodes(self, alert_id: str):
        # Same undirected reachability as NetworkX, without exporting a Python graph.
        rows = self.db.fetch("""
            MATCH (a:Entity {id: $alert}), (c:Entity {node_type: 'commit'})
            WHERE c.commit_id IS NOT NULL
            MATCH p = shortestPath((a)-[:LINK*]-(c))
            WHERE p IS NOT NULL
            RETURN DISTINCT c.commit_id AS commit_id
        """, {"alert": self.make_node_id("alert", alert_id)})
        return [r["commit_id"] for r in rows if r["commit_id"]]

    def calculate_path_weight(self, path) -> float:
        if not path or len(path) < 2:
            return 0.60
        weights = []
        for u, v in zip(path, path[1:]):
            edge = self.get_edge_data(u, v)
            if edge is None:
                edge = self.get_edge_data(v, u)
            if edge is not None:
                weights.append(float(edge.get("weight", 1.0)))
        if weights:
            avg = sum(weights) / len(weights)
            return round(min(max(avg / 3.0, 0.2), 1.0), 2)
        return 0.60

    def calculate_feedback_score(self, commit_id: str) -> float:
        node = self.get_node(self.make_node_id("commit", commit_id)) or {}
        return float(node.get("feedback_score", 0.50))

    def get_candidate_details(self, alert_id: str):
        alert_node = self.make_node_id("alert", alert_id)
        details = []
        for commit_id in self.get_candidate_root_cause_nodes(alert_id):
            raw_path = self.shortest_path(alert_node, self.make_node_id("commit", commit_id))
            if not raw_path:
                continue
            details.append({
                "commit_id": commit_id,
                "path": [n.split("::")[1] if "::" in n else n for n in raw_path],
                "graph_score": self.calculate_path_weight(raw_path),
                "feedback_score": self.calculate_feedback_score(commit_id),
            })
        return details

    def get_commit_context(self, commit_id: str):
        node_id = self.make_node_id("commit", commit_id)
        ctx = {"pr_id": "UNKNOWN", "ticket_id": "UNKNOWN", "jira_owner": "Unassigned", "diff_summary": "No summary"}
        node = self.get_node(node_id)
        if node is None:
            return ctx
        ctx["diff_summary"] = node.get("diff_summary", "No summary")
        for neighbor in self.neighbors(node_id):
            if "::pr::" in neighbor:
                ctx["pr_id"] = neighbor.split("::pr::")[-1]
            elif "::jira::" in neighbor:
                ctx["ticket_id"] = neighbor.split("::jira::")[-1]
                ctx["jira_owner"] = (self.get_node(neighbor) or {}).get("jira_owner", "Unassigned")
        if ctx["ticket_id"] == "UNKNOWN" and ctx["pr_id"] != "UNKNOWN":
            pr_node = self.make_node_id("pr", ctx["pr_id"])
            for neighbor in self.neighbors(pr_node):
                if "::jira::" in neighbor:
                    ctx["ticket_id"] = neighbor.split("::jira::")[-1]
                    ctx["jira_owner"] = (self.get_node(neighbor) or {}).get("jira_owner", "Unassigned")
        return ctx

    def apply_triage_feedback(self, correct_path, rejected_paths, correct_commit_id, incorrect_commit_ids):
        for path, delta in [(correct_path, 0.15)] + [(path, -0.05) for path in rejected_paths]:
            for u, v in zip(path, path[1:]):
                for src, tgt in [(u, v), (v, u)]:
                    edge = self.get_edge_data(src, tgt)
                    if edge is not None:
                        weight = round(max(0.2, min(3.0, float(edge.get("weight", 1.0)) + delta)), 2)
                        self.db.fetch("MATCH (a:Entity {id: $source})-[r:LINK]->(b:Entity {id: $target}) SET r.weight = $weight", {"source": src, "target": tgt, "weight": weight})
        changes = ([(correct_commit_id, 0.15)] if correct_commit_id else []) + [(cid, -0.05) for cid in incorrect_commit_ids]
        for commit_id, delta in changes:
            node_id = self.make_node_id("commit", commit_id)
            node = self.get_node(node_id)
            if node is not None:
                current = float(node.get("feedback_score", 0.50))
                self.update_node(node_id, {"feedback_score": round(max(0.0, min(1.0, current + delta)), 2)})

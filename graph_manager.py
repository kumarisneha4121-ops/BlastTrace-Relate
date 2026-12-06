"""BlastTrace graph operations backed by the embedded Relate database."""
from pathlib import Path
from relate_client import RelateClient
from graph_trace import GraphTrace, node_view, edge_view
from functools import wraps
from time import perf_counter
from rca_reasoning import select_candidates, changed_paths


def traced_write(method):
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        with self.trace.lock:
            return method(self, *args, **kwargs)
    return wrapper

GRAPH_PATH = Path(__file__).resolve().parent / "data" / "blasttrace.rl"

class GraphManager:
    def __init__(self, repo_name: str, db_path=None):
        self.repo_name = self.clean_identifier(repo_name)
        if db_path is None:
            db_path = GRAPH_PATH
        self.db = RelateClient(db_path)
        self.trace = GraphTrace()

    def clean_identifier(self, name: str) -> str:
        return str(name).replace("::", "_")

    def make_node_id(self, node_type: str, item_id: str) -> str:
        clean_type = self.clean_identifier(node_type)
        clean_item = self.clean_identifier(item_id)
        return f"{self.repo_name}::{clean_type}::{clean_item}"

    @traced_write
    def _upsert_node(self, node_id, **properties):
        before = self.get_node(node_id)
        properties.update(repo_scope=self.repo_name, is_stub=False)
        self.db.fetch("""
            MERGE (n:Entity {id: $id})
            SET n += $props
        """, {"id": node_id, "props": properties})
        self._record_node(node_id, before)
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

    @traced_write
    def add_commit_node(self, commit_id, diff_summary=None):
        node_id = self.make_node_id("commit", commit_id)
        before = self.get_node(node_id)
        self.db.fetch("""
            MERGE (n:Entity {id: $id})
            SET n.node_type = 'commit', n.commit_id = $commit_id,
                n.repo_scope = $repo, n.is_stub = false,
                n.feedback_score = coalesce(n.feedback_score, 0.50),
                n.diff_summary = coalesce($summary, n.diff_summary, 'No summary')
        """, {"id": node_id, "commit_id": commit_id,
              "repo": self.repo_name, "summary": diff_summary or None})
        self._record_node(node_id, before)
        return node_id

    @traced_write
    def update_commit_context(self, commit_id: str, diff_summary: str):
        node_id = self.add_commit_node(commit_id)
        self.update_node(node_id, {"diff_summary": diff_summary})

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

    @traced_write
    def link_nodes(self, source_id: str, target_id: str,
                   relationship_type: str, weight: float = 1.0) -> bool:
        before_nodes = {i: self.get_node(i) for i in {source_id, target_id}}
        before_edge = self.get_edge_data(source_id, target_id)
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
        for i, before in before_nodes.items():
            self._record_node(i, before)
        self._record_edge(source_id, target_id, before_edge)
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

    @traced_write
    def update_node(self, node_id, properties):
        before = self.get_node(node_id)
        self.db.fetch("MATCH (n:Entity {id: $id}) SET n += $props", {"id": node_id, "props": properties})
        self._record_node(node_id, before)

    def iter_nodes(self):
        rows = self.db.fetch("MATCH (n:Entity) RETURN n.id AS id, properties(n) AS props")
        return [(r["id"], self._node_properties(r["props"])) for r in rows]

    def iter_edges(self):
        rows = self.db.fetch("MATCH (a:Entity)-[r:LINK]->(b:Entity) RETURN a.id AS source, b.id AS target, properties(r) AS props")
        return [(r["source"], r["target"], r["props"]) for r in rows]

    def get_edge_data(self, source, target):
        rows = self.db.fetch("MATCH (a:Entity {id: $source})-[r:LINK]->(b:Entity {id: $target}) RETURN properties(r) AS props", {"source": source, "target": target})
        return rows[0]["props"] if rows else None

    @traced_write
    def remove_predicted_impacts(self, jira_node_id):
        old = [edge_view(a,b,d) for a,b,d in self.iter_edges() if a == jira_node_id and d.get("link_type") == "predicted_impact"]
        self.db.fetch("MATCH (a:Entity {id: $id})-[r:LINK]->(b:Entity) WHERE r.link_type = 'predicted_impact' DELETE r", {"id": jira_node_id})
        if old:
            self.trace.emit("relationships_removed", removed_edges=[e["id"] for e in old], anchor=jira_node_id)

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

    @traced_write
    def reset_graph(self):
        self.db.fetch("MATCH (n:Entity) DETACH DELETE n")
        self.trace.emit("graph_reset")

    @traced_write
    def investigate_candidates(self, alert_id, emit=True):
        """Read actual Relate rows, apply typed path rules, capture the accepted evidence."""
        anchor = self.make_node_id("alert", alert_id)
        started = perf_counter()
        nodes = dict(self.iter_nodes())
        if anchor not in nodes:
            anchor = next((i for i,p in nodes.items() if str(p.get("alert_id")) == str(alert_id)), anchor)
        links = self.iter_edges()
        evidence = self.iter_evidence()
        result = select_candidates(nodes, links, evidence, anchor)
        for d in result["details"]:
            path = d.pop("path_ids")
            d["path"] = [n.split("::")[1] if "::" in n else n for n in path]
            d["evidence"] = {"path_ids":path, "nodes":[node_view(i,nodes[i]) for i in path],
                              "edges":[edge_view(a,b,p) for a,b,p in d.pop("edge_rows")]}
        if emit:
            self.trace.emit("candidate_query", anchor=anchor,
                            query="Relate node, LINK and EVIDENCE reads; application-side typed deployment traversal",
                            elapsed_ms=round((perf_counter()-started)*1000,2),
                            candidates=[d["commit_id"] for d in result["details"]],
                            total_commits=result["total_commits"], excluded=result["excluded"])
            self.trace.emit("candidate_paths", anchor=anchor,
                            candidates=[d["commit_id"] for d in result["details"]],
                            paths=[{"commit_id":d["commit_id"], **d["evidence"],
                                    **{k:d[k] for k in ("graph_score","feedback_score","feedback_baseline","feedback_confirmed","feedback_rejected","feedback_alerts","component_matches","warnings")}} for d in result["details"]])
        return result

    def get_candidate_root_cause_nodes(self, alert_id: str):
        return [d["commit_id"] for d in self.investigate_candidates(alert_id)["details"]]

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

    def get_candidate_details(self, alert_id: str, candidate_ids=None):
        details = self.investigate_candidates(alert_id)["details"]
        return details if candidate_ids is None else [d for d in details if d["commit_id"] in candidate_ids]

    @traced_write
    def link_stored_evidence(self, source, target, relationship):
        # Separate from LINK so validation and code provenance never create an RCA shortcut.
        before = self.db.fetch("MATCH (a:Entity {id: $source})-[r:EVIDENCE]->(b:Entity {id: $target}) RETURN properties(r) AS props", {"source":source,"target":target})
        if before and before[0]["props"].get("link_type") == relationship:
            return
        self.db.fetch("""MATCH (a:Entity {id: $source}), (b:Entity {id: $target})
            MERGE (a)-[r:EVIDENCE]->(b) SET r.link_type = $relationship""",
            {"source":source,"target":target,"relationship":relationship})
        rows = self.db.fetch("MATCH (a:Entity {id: $source})-[r:EVIDENCE]->(b:Entity {id: $target}) RETURN properties(r) AS props",
                             {"source":source,"target":target})
        if rows:
            self.trace.emit("evidence_recorded",anchor=source,edges=[edge_view(source,target,rows[0]["props"],"EVIDENCE")])

    @traced_write
    def sync_commit_file_evidence(self, commit_ids=None):
        nodes = dict(self.iter_nodes())
        files = {str(p.get("file_path", "")).replace(chr(92), "/"): i for i,p in nodes.items() if p.get("node_type") == "file" and (p.get("repo_scope")==self.repo_name or i.startswith(self.repo_name+"::"))}
        existing = {(a,b) for a,b,p in self.iter_evidence() if p.get("link_type")=="changed_file"}
        for cid,p in nodes.items():
            if p.get("node_type") != "commit" or (p.get("repo_scope")!=self.repo_name and not cid.startswith(self.repo_name+"::")) or (commit_ids is not None and p.get("commit_id") not in commit_ids):
                continue
            for path in changed_paths(p):
                file_id=files.get(path)
                if not file_id:
                    file_id=self.add_file_node(path, file_provenance="commit_diff")
                    files[path]=file_id
                if (cid,file_id) not in existing:
                    self.link_stored_evidence(cid,file_id,"changed_file")
                    existing.add((cid,file_id))

    @traced_write
    def sync_validation_evidence(self, records):
        """Import only explicit existing engineer decisions, not old AI predictions."""
        nodes = dict(self.iter_nodes())
        alerts = {str(p.get("alert_id")):i for i,p in nodes.items() if p.get("node_type")=="alert" and p.get("alert_id") is not None}
        commits = {str(p.get("commit_id")):i for i,p in nodes.items() if p.get("node_type")=="commit" and p.get("commit_id") is not None}
        stored = {(a,b):p.get("link_type") for a,b,p in self.iter_evidence()}
        for record in records:
            if record.get("status")!="validated" or not isinstance(record.get("feedback"),dict): continue
            source=alerts.get(str(record.get("alert_id")))
            if not source: continue
            allowed={str(c.get("commit_id")) for c in record.get("candidates",[])}
            feedback=record["feedback"]
            correct=str(feedback.get("correct_commit_id"))
            rejected=set(map(str,feedback.get("incorrect_commit_ids") or []))
            if correct not in allowed or correct in rejected or not rejected.issubset(allowed): continue
            for cid,rel in [(correct,"validated_cause")]+[(cid,"rejected_cause") for cid in sorted(rejected)]:
                target=commits.get(cid)
                if target and (source,target) not in stored:
                    self.link_stored_evidence(source,target,rel)
                    stored[(source,target)]=rel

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

    @traced_write
    def apply_triage_feedback(self, correct_path, rejected_paths, correct_commit_id, incorrect_commit_ids):
        for path, delta in [(correct_path, 0.15)] + [(path, -0.05) for path in rejected_paths]:
            for u, v in zip(path, path[1:]):
                for src, tgt in [(u, v), (v, u)]:
                    edge = self.get_edge_data(src, tgt)
                    if edge is not None:
                        weight = round(max(0.2, min(3.0, float(edge.get("weight", 1.0)) + delta)), 2)
                        self.db.fetch("MATCH (a:Entity {id: $source})-[r:LINK]->(b:Entity {id: $target}) SET r.weight = $weight", {"source": src, "target": tgt, "weight": weight})
                        self._record_edge(src, tgt, edge)
        changes = ([(correct_commit_id, 0.15)] if correct_commit_id else []) + [(cid, -0.05) for cid in incorrect_commit_ids]
        for commit_id, delta in changes:
            node_id = self.make_node_id("commit", commit_id)
            node = self.get_node(node_id)
            if node is not None:
                current = float(node.get("feedback_score", 0.50))
                self.update_node(node_id, {"feedback_score": round(max(0.0, min(1.0, current + delta)), 2)})


    def _record_node(self, node_id, before):
        old = node_view(node_id, before)
        new = node_view(node_id, self.get_node(node_id))
        if new and new != old:
            self.trace.emit("node_created" if old is None else "node_updated", nodes=[new], anchor=node_id, previous=old)

    def _record_edge(self, source, target, before):
        old = edge_view(source, target, before)
        new = edge_view(source, target, self.get_edge_data(source, target))
        if new and new != old:
            self.trace.emit("relationship_created" if old is None else "relationship_updated", edges=[new], anchor=source, previous=old)

    def add_file_node(self, file_path, **metadata):
        return self._upsert_node(self.make_node_id("file", file_path), node_type="file", file_path=file_path, **metadata)

    @traced_write
    def clear_code_matches(self, jira_id):
        old = [edge_view(a,b,d,"EVIDENCE") for a,b,d in self.iter_evidence() if a == jira_id]
        self.db.fetch("MATCH (a:Entity {id: $id})-[r:EVIDENCE]->(b:Entity) DELETE r", {"id":jira_id})
        if old:
            self.trace.emit("relationships_removed", anchor=jira_id, removed_edges=[e["id"] for e in old])

    @traced_write
    def link_code_match(self, jira_id, file_id, chunk_count, service=None):
        # Separate relationship type: evidence edges must not change legacy RCA traversal over LINK.
        self.db.fetch("""MATCH (a:Entity {id: $jira}), (b:Entity {id: $file})
            MERGE (a)-[r:EVIDENCE]->(b)
            SET r.link_type = 'matched_code', r.chunk_count = $count, r.source_type = 'chroma', r.matched_service = $service""",
            {"jira":jira_id,"file":file_id,"count":chunk_count,"service":service or "unknown"})
        rows = self.db.fetch("MATCH (a:Entity {id: $jira})-[r:EVIDENCE]->(b:Entity {id: $file}) RETURN properties(r) AS props", {"jira":jira_id,"file":file_id})
        if rows:
            self.trace.emit("code_match_recorded", anchor=jira_id, edges=[edge_view(jira_id,file_id,rows[0]["props"],"EVIDENCE")])

    def iter_evidence(self):
        rows = self.db.fetch("MATCH (a:Entity)-[r:EVIDENCE]->(b:Entity) RETURN a.id AS source, b.id AS target, properties(r) AS props")
        return [(r["source"],r["target"],r["props"]) for r in rows]

    def capture_path(self, path):
        nodes = [node_view(i,self.get_node(i)) for i in path]
        edges = []
        for left,right in zip(path,path[1:]):
            props = self.get_edge_data(left,right)
            edge = edge_view(left,right,props)
            if edge is None:
                edge = edge_view(right,left,self.get_edge_data(right,left))
            if edge is not None:
                edges.append(edge)
        return {"nodes":[n for n in nodes if n], "edges":edges, "path_ids":path}

    def graph_snapshot(self):
        with self.trace.lock:
            nodes = [node_view(i,p) for i,p in self.iter_nodes()]
            edges = [edge_view(a,b,p) for a,b,p in self.iter_edges()]
            edges += [edge_view(a,b,p,"EVIDENCE") for a,b,p in self.iter_evidence()]
            return {"session":self.trace.session,"cursor":self.trace.seq,"nodes":nodes,"edges":edges,
                    "node_count":len(nodes),"edge_count":len(edges)}

import json
import os
import asyncio
from contextlib import asynccontextmanager
from threading import Lock
from pathlib import Path
from types import SimpleNamespace
from dotenv import load_dotenv
from starlette.concurrency import run_in_threadpool
import httpx
from fastapi import FastAPI, HTTPException, Request, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone

from graph_manager import GraphManager
from demo_incidents import SCENARIOS, build_replay
from webhook_models import (
    JiraWebhookPayload, 
    AlertWebhookPayload, 
    GitHubWebhookPayload, 
    DeploymentWebhookPayload,
    DatadogWebhookPayload,
    normalize_datadog
)
from diff_analyzer import analyze_code_diff, rank_candidate_commits, generate_predictive_test_plan
from chroma_manager import chroma_manager
from jira_service import push_blueprint_to_jira  

from triage_store import save_triage, get_triage, list_triage, record_feedback, reset_triage_store
from triage_models import TriageFeedbackPayload
from triage_service import enrich_candidates, build_triage_record

from pr_models import PRVerificationRequest
from pr_verifier import verify_pr_against_blueprint

from feedback_models import DeepFeedbackPayload
from feedback_service import store_feedback_context


load_dotenv()
DEFAULT_REPO = os.getenv("BLASTTRACE_REPO_NAME", "ebikes-lwc")
graph_manager = GraphManager(DEFAULT_REPO)

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        graph_manager.close()

app = FastAPI(title="BlastTrace API Gateway", lifespan=lifespan)

_workflow_lock = Lock()
_index_lock = Lock()
_investigation_lock = Lock()
_active_investigations = {}
_pending_investigation_inputs = {}

def run_graph_workflow(fn, *args):
    with _workflow_lock:
        asyncio.run(fn(*args))



app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def _node_type(data: dict) -> str:
    return str(data.get("node_type") or data.get("type") or "").lower()

def _edge_type(data: dict) -> Optional[str]:
    if not data:
        return None
    return data.get("link_type") or data.get("edge_type")

def _find_node(node_kind: str, item_id: str):
    """
    Resolve a graph node using GraphManager's canonical id first,
    then fall back to matching stored attributes. This supports both
    the older manually-created nodes and GraphManager-created nodes.
    """
    canonical = graph_manager.make_node_id(node_kind, item_id)
    if graph_manager.has_node(canonical):
        return canonical

    possible_fields = {
        "jira": ("jira_id", "ticket_id"),
        "alert": ("alert_id",),
        "commit": ("commit_id",),
        "pr": ("pr_id",),
        "deployment": ("deployment_id",),
    }

    for node_id, data in graph_manager.iter_nodes():
        for field in possible_fields.get(node_kind, ()):
            if str(data.get(field)) == str(item_id):
                return node_id

    return None

def _parse_json_attribute(value):
    if value in (None, ""):
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return value


def _utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def _investigation_info(data, record=None):
    """Report actual job state separately from the last saved RCA result."""
    alert_id = str(data.get("alert_id") or (record or {}).get("alert_id") or "")
    with _investigation_lock:
        active = dict(_active_investigations.get(alert_id) or {})
    if active:
        return {**active, "can_retry": False}

    saved_status = (record or {}).get("status")
    status = data.get("rca_run_status")
    message = data.get("rca_run_message")
    if saved_status == "validated":
        status, message = "completed", "Engineer-validated RCA is saved for this incident."
    elif status in ("queued", "running"):
        # Process-local jobs do not survive a restart. A stored flag is not a live job.
        status = "interrupted"
        message = "The previous RCA job is no longer running. Retry this incident using its stored evidence."
    elif status == "completed" and not record:
        status = "error"
        message = "This incident has no accessible saved RCA result. Retry it using its stored evidence."
    elif not status:
        if record:
            status = "completed" if record.get("candidates") else (saved_status or "inconclusive")
            message = record.get("rca_message") or "Saved RCA result loaded for this incident."
        else:
            status = "not_started"
            message = "Alert stored; no RCA result has been saved for this incident. Run RCA to investigate it."
    return {
        "status": status,
        "message": message,
        "queued_at": data.get("rca_queued_at") or None,
        "started_at": data.get("rca_started_at") or None,
        "finished_at": data.get("rca_finished_at") or None,
        "can_retry": saved_status != "validated",
    }


def _set_investigation_state(alert_id, status, message, **timestamps):
    alert_id = str(alert_id)
    with _investigation_lock:
        if alert_id in _active_investigations:
            _active_investigations[alert_id].update(status=status, message=message, **timestamps)
    node_id = _find_node("alert", alert_id)
    if node_id:
        properties = {"rca_run_status": status, "rca_run_message": message,
                      "rca_run_session": graph_manager.trace.session}
        properties.update({"rca_" + key: value or "" for key, value in timestamps.items()})
        graph_manager.update_node(node_id, properties)
        graph_manager.trace.emit("investigation_state", anchor=node_id, alert_id=alert_id,
                                 status=status, message=message)


def _finish_investigation(alert_id, status, message):
    state = "completed" if status in ("awaiting_validation", "validated") else status
    _set_investigation_state(alert_id, state, message, finished_at=_utc_now_iso())


def _run_investigation(alert):
    """Run one scheduled incident; interrupted jobs can be retried after restart."""
    while True:
        try:
            with _workflow_lock:
                _set_investigation_state(alert.alert_id, "running", "Investigating recorded graph and code evidence.",
                                         started_at=_utc_now_iso(), finished_at=None)
                result = asyncio.run(process_alert_background(alert))
                with _investigation_lock:
                    state = (_active_investigations.get(str(alert.alert_id)) or {}).get("status")
                if state == "running":
                    _finish_investigation(alert.alert_id, (result or {}).get("status", "error"),
                                         (result or {}).get("rca_message") or "Investigation finished.")
        except Exception as exc:
            # This also covers failures before process_alert_background enters its try block.
            import traceback
            traceback.print_exc()
            try:
                _finish_investigation(alert.alert_id, "error", f"RCA stopped: {str(exc)[:300]}")
            except Exception:
                traceback.print_exc()
        with _investigation_lock:
            next_alert = _pending_investigation_inputs.pop(str(alert.alert_id), None)
            if next_alert is None:
                _active_investigations.pop(str(alert.alert_id), None)
                return
            # A changed trace received during this pass still needs investigation.
            # Coalesce it into one follow-up; repeated Retry clicks never add a job.
            _active_investigations[str(alert.alert_id)].update(
                status="queued", message="New incident evidence is queued for investigation.")
        alert = next_alert


def _queue_investigation(alert, background_tasks, *, new_evidence=False):
    alert_id = str(alert.alert_id)
    record = get_triage(alert_id)
    if record and record.get("status") == "validated":
        node_id = _find_node("alert", alert_id)
        data = graph_manager.get_node(node_id) if node_id else {"alert_id": alert_id}
        return {"alert_id": alert_id, "status": "validated", "investigation": _investigation_info(data, record)}
    queued = {"status": "queued", "message": "RCA is queued for this incident.",
              "queued_at": _utc_now_iso(), "started_at": None, "finished_at": None}
    with _investigation_lock:
        active = _active_investigations.get(alert_id)
        if active:
            if new_evidence:
                _pending_investigation_inputs[alert_id] = alert
            return {"alert_id": alert_id, "status": active["status"],
                    "investigation": {**active, "can_retry": False}}
        _active_investigations[alert_id] = dict(queued)
    try:
        _set_investigation_state(alert_id, **queued)
        background_tasks.add_task(_run_investigation, alert)
    except Exception:
        with _investigation_lock:
            _active_investigations.pop(alert_id, None)
        raise
    return {"alert_id": alert_id, "status": "queued", "investigation": {**queued, "can_retry": False}}


def _stored_alert(alert_id):
    """Rebuild the RCA input from this alert's persisted fields, without a replay fixture."""
    node_id = _find_node("alert", alert_id)
    if not node_id:
        raise HTTPException(404, "Alert not found")
    data = graph_manager.get_node(node_id) or {}
    service = data.get("failing_tier") or data.get("datadog_service") or data.get("service")
    if not service:
        names = set()
        for source, target, edge in graph_manager.iter_edges():
            if source == node_id and _edge_type(edge) == "fired_on":
                props = graph_manager.get_node(target) or {}
                name = props.get("service_name") or props.get("name")
                if name:
                    names.add(name)
        if len(names) == 1:
            service = next(iter(names))
    message = data.get("appdynamics_error_msg") or data.get("datadog_message") or data.get("message")
    if not service or not message:
        raise HTTPException(422, "The stored alert needs a service and error message before RCA can run.")
    return SimpleNamespace(alert_id=str(alert_id), service=service, error_msg=message,
                           source=data.get("source") or "stored_alert")


def _event_signature(values: dict) -> str:
    """Stable signature used only to make webhook delivery idempotent."""
    return json.dumps(values, sort_keys=True, separators=(",", ":"), default=str)


def _parse_unified_diff(raw_diff: str):
    """
    Parse the real unified diff received by /webhook/github.
    File names and counts come only from raw_diff.
    """
    files = []
    current = None
    old_path = None

    def clean_path(value):
        if not value:
            return None
        value = str(value).split("	", 1)[0].strip()
        if value == "/dev/null":
            return None
        if value.startswith("a/") or value.startswith("b/"):
            value = value[2:]
        return value

    for line in str(raw_diff or "").splitlines():
        if line.startswith("--- "):
            old_path = clean_path(line[4:])
            continue

        if line.startswith("+++ "):
            new_path = clean_path(line[4:])
            path = new_path or old_path
            if not path:
                current = None
                continue

            if old_path is None and new_path is not None:
                status = "added"
            elif old_path is not None and new_path is None:
                status = "deleted"
            else:
                status = "modified"

            current = {
                "path": path,
                "old_path": old_path,
                "status": status,
                "additions": 0,
                "deletions": 0,
            }
            files.append(current)
            continue

        if current is None:
            continue

        if line.startswith("+") and not line.startswith("+++"):
            current["additions"] += 1
        elif line.startswith("-") and not line.startswith("---"):
            current["deletions"] += 1

    return files


def _append_observability_source(node_data: dict, source: str):
    current = _parse_json_attribute(node_data.get("observability_sources"))
    if not isinstance(current, list):
        current = []
    if source and source not in current:
        current.append(source)
    node_data["observability_sources"] = json.dumps(current)


def _serialize_graph_node(node_id: str, data: dict):
    node_type = _node_type(data) or "node"

    display_id = (
        data.get("alert_id")
        or data.get("jira_id")
        or data.get("ticket_id")
        or data.get("commit_id")
        or data.get("pr_id")
        or data.get("deployment_id")
        or data.get("service_name")
        or data.get("name")
        or node_id
    )

    return {
        "node_id": node_id,
        "type": node_type,
        "id": display_id,
        "title": data.get("title"),
        "message": data.get("message"),
        "description": data.get("description"),
        "diff_summary": data.get("diff_summary"),
        "environment": data.get("environment"),
        "status": data.get("status"),
        "jira_owner": data.get("jira_owner"),
        "service": data.get("service_name") or data.get("name"),
    }


def _build_incident_lineages(alert_id: str, triage_record):
    if not triage_record:
        return []

    alert_node_id = _find_node("alert", alert_id)
    if not alert_node_id:
        return []

    lineages=[]
    saved_paths={str(p.get("commit_id")):p for p in (triage_record.get("graph_evidence") or [])}
    candidates=triage_record.get("candidates") or []
    # Read-only reconstruction for old records; never emit fresh RCA events for a page refresh.
    reconstructed={}
    if any(str(c.get("commit_id")) not in saved_paths for c in candidates):
        try:
            reconstructed={str(d["commit_id"]):d["evidence"] for d in graph_manager.investigate_candidates(alert_id,emit=False)["details"]}
        except Exception as exc:
            # Optional live lineage reconstruction must not hide a persisted RCA.
            print(f"[RCA] Stored result retained; lineage reconstruction unavailable: {str(exc)[:200]}")
    for candidate in candidates:
        cid=str(candidate.get("commit_id"))
        saved=saved_paths.get(cid)
        evidence=saved or reconstructed.get(cid)
        if not evidence: continue
        properties={n["id"]:n.get("properties",{}) for n in evidence.get("nodes",[])}
        nodes=[_serialize_graph_node(i,properties.get(i,{})) for i in evidence.get("path_ids",[]) if i in properties]
        edges=[{"from":e["source"],"to":e["target"],"relationship":e.get("relationship"),"id":e.get("id")} for e in evidence.get("edges",[])]
        lineages.append({"commit_id":cid,"evidence_source":"captured_during_rca" if saved else "reconstructed_current_graph",
                         **{k:candidate.get(k) for k in ("rank","final_score","semantic_score","graph_score","feedback_score","reason")},
                         "nodes":nodes,"edges":edges})
    return lineages


class APMPayload(BaseModel):
    alert_type: str
    app_name: str
    business_transaction: str
    failing_tier: str
    exact_slow_function: str
    response_time_ms: int
    baseline_time_ms: int
    trace_id: Optional[str] = None
    occurred_at: Optional[str] = None
    environment: Optional[str] = None


@app.get("/", tags=["System Check"])
async def check():
    return {"message": "BlastTrace Backend is running"}


async def fetch_live_github_rulebook(repo_owner: str = None, repo_name: str = None) -> str:
    repo_name=repo_name or DEFAULT_REPO
    repo_path=os.getenv("BLASTTRACE_REPO_PATH")
    if repo_path:
        path=Path(repo_path)/".blasttrace_rules.md"
        if path.is_file():
            try: return path.read_text(encoding="utf-8")
            except OSError: pass
    repo_owner=repo_owner or os.getenv("BLASTTRACE_GITHUB_OWNER","kumarisneha4121-ops" if repo_name=="ebikes-lwc" else "")
    if not repo_owner: return "No rulebook configured. Evaluate the recorded evidence."
    legacy_ref="release/SFDC-2100-product-explorer-demo" if repo_name=="ebikes-lwc" else ""
    refs=[os.getenv("BLASTTRACE_RULEBOOK_REF",legacy_ref),"main","master"]
    urls_to_try=[f"https://raw.githubusercontent.com/{repo_owner}/{repo_name}/{ref}/.blasttrace_rules.md" for ref in dict.fromkeys(refs) if ref]
    
    async with httpx.AsyncClient() as client:
        for url in urls_to_try:
            try:
                response = await client.get(url, timeout=5.0)
                if response.status_code == 200:
                    print(f" [LIVE FETCH] Rulebook successfully fetched over-the-wire: {url}")
                    return response.text
            except Exception:
                continue
                
    print(" Rulebook fetch failed. Proceeding with baseline heuristics.")
    return "No rulebook found. Default to raw semantic proximity matching."


async def process_jira_background(ticket_id: str, title: str, description: str, jira_owner: str):
    jira_node_id = f"{DEFAULT_REPO}::jira::{ticket_id}"
    print(f"\n [BACKGROUND TASK] Processing AI Blueprint for: {jira_node_id}")
    
    try:
        jira_node_id = graph_manager.make_node_id("jira", ticket_id)
        existing_jira = graph_manager.get_node(jira_node_id) or {}
        jira_received_at = existing_jira.get("jira_received_at") or _utc_now_iso()
        graph_manager.add_jira_node(ticket_id, title, description, jira_owner)
        graph_manager.update_node(jira_node_id, {"type": "jira", "ticket_id": ticket_id,
                                                 "jira_received_at": jira_received_at})

        print(f" Graph updated: JIRA Ticket Node {jira_node_id} initialized.")
        
        search_query = f"{title} {description or ''}"
        print(f"  Running RAG Blast Radius query for: '{title[:40]}...'")
        
        results = chroma_manager.collection.query(
            query_texts=[search_query],
            n_results=3,
            where={"$and": [
                {"source_type": "code_file"},
                {"repo_name": DEFAULT_REPO}
            ]}
        )
        
        matched_chunks = []
        predicted_services = set()
        evidence_list = []
        
        graph_manager.remove_predicted_impacts(jira_node_id)
        graph_manager.clear_code_matches(jira_node_id)
        code_matches = {}

        if results and results['documents'] and len(results['documents'][0]) > 0:
            for idx, doc in enumerate(results['documents'][0]):
                meta = results['metadatas'][0][idx]
                file_path = meta.get("file_path", "unknown")
                service = meta.get("service", "unknown-service")
                
                matched_chunks.append({
                    "file_path": file_path,
                    "service": service,
                    "text": doc
                })
                if file_path != "unknown":
                    key = (file_path, service)
                    code_matches[key] = code_matches.get(key, 0) + 1
                predicted_services.add(service)
                evidence_list.append(f"Matched code vector inside: {file_path}")
                
                service_node_id = graph_manager.add_service_node(service)
                graph_manager.update_node(service_node_id, {"type": "service", "name": service})
                # Record predicted relationships after the matched-file evidence below.
        else:
            print("  ChromaDB codebase search yielded 0 entries. Run seed_mock_code.py to populate.")

        graph_manager.trace.emit("semantic_code_search", anchor=jira_node_id,
            provider="ChromaDB", matches=[{"file_path":f,"service":svc,"chunk_count":n} for (f,svc),n in code_matches.items()])
        for (file_path, service), count in code_matches.items():
            # If the vector came from a seed fixture, record its provenance, not an indexed-file claim.
            file_id = graph_manager.make_node_id("file", file_path)
            if not graph_manager.get_node(file_id) or (graph_manager.get_node(file_id) or {}).get("is_stub"):
                graph_manager.add_file_node(file_path)
            # matched_code is evidence-only and not used in the existing RCA LINK traversal.
            graph_manager.link_code_match(jira_node_id, file_id, count, service)
        for service in sorted(predicted_services):
            graph_manager.link_nodes(jira_node_id, graph_manager.make_node_id("service",service), "predicted_impact")
        graph_manager.trace.emit("blast_radius_ready", anchor=jira_node_id, services=sorted(predicted_services))

        print(" Connecting to remote workspace configuration layer...")
        rulebook_text = await fetch_live_github_rulebook()
       
        blueprint = generate_predictive_test_plan(
            jira_id=ticket_id,
            jira_title=title,
            jira_desc=description or "",
            matched_chunks=matched_chunks,
            rulebook_text=rulebook_text
        )
        
        print("\n AUTOMATED PREDICTIVE TEST PLAN SYNTHESIZED!")
        print("=" * 70)
        print(blueprint)
        print("=" * 70)

        # Persist the exact generated blueprint so the frontend can read it.
        graph_manager.update_node(jira_node_id, {"blueprint": blueprint})
        graph_manager.trace.emit("blueprint_ready", anchor=jira_node_id)

        push_blueprint_to_jira(ticket_id, blueprint)
        print(f" [+] SUCCESS: Enterprise Blueprint posted directly to JIRA ticket {ticket_id}!")
        
    except Exception as e:
        graph_manager.trace.emit("software_factory_error", anchor=jira_node_id, message=str(e)[:300])
        print(f" [ERROR] Background processing failed: {str(e)}")


async def process_alert_background(alert):
    """Always persist an investigation outcome, including insufficient evidence or errors."""
    anchor = _find_node("alert", alert.alert_id) or graph_manager.make_node_id("alert", alert.alert_id)
    previous = get_triage(alert.alert_id)
    selection = {"total_commits":0,"excluded":[],"eligible":0,"shortlisted":0}
    candidate_details=[]
    if previous and previous.get("status")=="validated" and previous.get("feedback"):
        # A confirmed historical investigation is immutable; new replay IDs start fresh.
        return previous

    def save_result(leaderboard, status, message):
        latest = get_triage(alert.alert_id)
        if latest and latest.get("status") == "validated":
            _finish_investigation(alert.alert_id, "validated", "Engineer-validated RCA is retained for this incident.")
            return latest
        if not leaderboard and previous and previous.get("candidates"):
            # Keep the last successful result visible while exposing the failed retry separately.
            _finish_investigation(alert.alert_id, status, message + " The previous saved RCA is retained.")
            return previous
        record = build_triage_record(alert, leaderboard)
        record.update(status=status, rca_message=message, selection=selection,
                      investigated_at=_utc_now_iso(), graph_evidence=[{"commit_id":d["commit_id"], **d["evidence"],
                      **{k:d[k] for k in ("graph_score","feedback_score","feedback_baseline","feedback_confirmed","feedback_rejected","feedback_alerts","component_matches","warnings")}} for d in candidate_details])
        if previous and previous.get("feedback"):
            # Don't erase a completed validation if the same incident receives another trace.
            record["feedback"] = previous["feedback"]
            record["status"] = "validated" if leaderboard else status
        record = save_triage(record, preserve_validated=True)
        if record.get("status") == "validated":
            status, message = "validated", "Engineer-validated RCA is retained for this incident."
        _finish_investigation(alert.alert_id, status, message)
        return record

    try:
        # Backfill only file paths already recorded from real diffs. Never infer an absent file.
        graph_manager.sync_commit_file_evidence()
        graph_manager.sync_validation_evidence(list_triage())
        outcome=graph_manager.investigate_candidates(alert.alert_id)
        candidate_details=outcome["details"]
        selection.update(total_commits=outcome["total_commits"],excluded=outcome["excluded"],eligible=len(candidate_details))
        ids=[d["commit_id"] for d in candidate_details]
        if not ids:
            message="No commit has a supported deployment path for this alert. Check recorded deployment, PR and service links."
            graph_manager.trace.emit("rca_no_candidates",anchor=anchor,message=message)
            return save_result([],"inconclusive",message)

        # Retrieve vectors for eligible commits only, in order to retain feedback-relevant
        # and directly observed component matches in the shortlist.
        alert_props=graph_manager.get_node(anchor) or {}
        context_fields={k:alert_props[k] for k in ("alert_type","business_transaction","exact_slow_function","response_time_ms","baseline_time_ms","datadog_message","failing_tier") if alert_props.get(k) is not None}
        alert_text=alert.error_msg + "\n" + json.dumps(context_fields,ensure_ascii=False)
        vectors={}
        try:
            results=chroma_manager.query_semantic_similarity(query_text=alert_text,n_results=len(ids),candidate_commit_ids=ids,source_type="commit_diff")
            for idx,doc_id in enumerate((results.get("ids") or [[]])[0]):
                cid=str(doc_id).removeprefix("commit_")
                if cid not in ids: continue
                distance=float(results["distances"][0][idx])
                vectors[cid]={"semantic_distance":round(distance,4),"semantic_score":round(1/(1+max(distance,0)),4),
                              "ai_insight":results["documents"][0][idx]}
        except Exception as exc:
            graph_manager.trace.emit("semantic_search_warning",anchor=anchor,message=str(exc)[:250])
            print(f"[RCA] Semantic search unavailable: {exc}")
        available=[]
        for d in candidate_details:
            cid=d["commit_id"]
            commit_node=_find_node("commit",cid)
            props=graph_manager.get_node(commit_node) if commit_node else {}
            props=props or {}
            vector=vectors.get(cid,{})
            summary=vector.get("ai_insight") or props.get("diff_summary")
            if summary == "No summary": summary=None
            raw_diff=props.get("raw_diff") or ""
            if not (summary or raw_diff or d["changed_files"]): continue
            entry={"commit_id":cid,"raw_diff":raw_diff,"ai_insight":summary or "No functional summary available",**vector}
            # Positive component evidence and validated history guide retrieval, never invent a match.
            # For unknown vector similarity, use no semantic contribution to shortlist selection.
            priority=(float(vector.get("semantic_score",0))*.60+d["graph_score"]*.25+d["feedback_score"]*.15)
            available.append((bool(d["component_matches"]),priority,cid,entry))
        available.sort(key=lambda x:(-int(x[0]),-x[1],x[2]))
        identified=[item[3] for item in available[:3]]
        selection["shortlisted"]=len(identified)
        graph_manager.trace.emit("semantic_commit_search",anchor=anchor,provider="ChromaDB",candidates=[c["commit_id"] for c in identified],
                                 vector_matches=len(vectors),shortlisted=len(identified),total_eligible=len(ids))
        if not identified:
            message="Deployment paths exist, but no stored commit diff, summary or changed-file evidence is available."
            graph_manager.trace.emit("rca_no_vector_match",anchor=anchor,message=message)
            return save_result([],"inconclusive",message)
        rulebook_text=await fetch_live_github_rulebook()
        raw_leaderboard=rank_candidate_commits(alert_text,identified,rulebook_text,candidate_details)
        allowed={c["commit_id"] for c in identified}
        raw_leaderboard=[c for c in raw_leaderboard if c.get("commit_id") in allowed]
        for i,c in enumerate(raw_leaderboard,1): c["rank"]=i
        leaderboard=enrich_candidates(graph_manager,raw_leaderboard,candidate_details)
        if not leaderboard:
            message="RCA ranking unavailable: no usable AI or vector scores. Connected evidence is retained."
            graph_manager.trace.emit("rca_error",anchor=anchor,message=message)
            return save_result([],"inconclusive",message)
        message="Ranked hypotheses require engineer validation."
        if all(c.get("ranking_source")=="vector_only" for c in leaderboard):
            message="AI ranking unavailable. Showing vector-based hypotheses only."
        record=save_result(leaderboard,"awaiting_validation",message)
        graph_manager.trace.emit("rca_ranked",anchor=anchor,candidates=record.get("candidates", []),
                                 selection=record.get("selection", selection))
        return record
    except Exception as exc:
        import traceback
        traceback.print_exc()
        message=f"RCA stopped: {str(exc)[:300]}"
        graph_manager.trace.emit("rca_error",anchor=anchor,message=message)
        # A failed rerun must not destroy a previously saved result.
        if previous and previous.get("candidates"):
            _finish_investigation(alert.alert_id, "error", message + " The previous saved RCA is retained.")
            return previous
        return save_result([],"error",message)


@app.post("/webhook/jira", tags=["1. Software Factory (Proactive)"])
async def jira_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Instantly acknowledges the webhook to prevent Jira timeout loops, 
    then passes the payload to the background task.
    """
    raw_payload = await request.json()
    jira_owner = "Unassigned"
    
    if "issue" in raw_payload:
        ticket_id = raw_payload["issue"].get("key", "UNKNOWN")
        fields = raw_payload["issue"].get("fields", {})
        title = fields.get("summary", "No Title")
        description = str(fields.get("description", "")) 
        
        assignee = fields.get("assignee")
        if assignee:
            jira_owner = assignee.get("displayName", "Unassigned")
    else:
        ticket_id = raw_payload.get("ticket_id", "UNKNOWN")
        title = raw_payload.get("title", "No Title")
        description = raw_payload.get("description", "")
        jira_owner = raw_payload.get("jira_owner", "Unassigned")

    print(f"\n [WEBHOOK] Live JIRA Ticket Received: {ticket_id}. Offloading to background...")
    
    background_tasks.add_task(run_graph_workflow, process_jira_background, ticket_id, title, description, jira_owner)

    return {
        "status": "Accepted",
        "message": "Processing in background to prevent Jira timeout.",
        "ticket_id": ticket_id
    }


@app.post("/webhook/github", tags=["1. Software Factory (Proactive)"])
async def github_webhook(payload: GitHubWebhookPayload):
    print(f"\n [WEBHOOK] GitHub PR Received: PR-{payload.pr_id}")
    print(f" Linked JIRA Ticket: {payload.ticket_id}")
    try:
        graph_manager.add_commit_node(payload.commit_id)
        graph_manager.add_pr_node(payload.pr_id)
        graph_manager.link_ticket_to_commit(payload.ticket_id, payload.commit_id)
        graph_manager.link_commit_to_pr(payload.commit_id, payload.pr_id)
        print(" Graph updated: JIRA -> Commit -> PR")
        
        commit_node_id = graph_manager.make_node_id("commit",payload.commit_id)
        graph_manager.update_node(commit_node_id, {"raw_diff":payload.raw_diff,
            "changed_files":json.dumps(_parse_unified_diff(payload.raw_diff)),"github_received_at":_utc_now_iso()})
        graph_manager.sync_commit_file_evidence([payload.commit_id])
        print(" Processing Raw Code Diff...")
        functional_summary = await run_in_threadpool(analyze_code_diff, payload.raw_diff)
        graph_manager.update_commit_context(payload.commit_id, functional_summary)

        print(" Fusing Vector to DB...")
        chroma_manager.add_context(
            document_id=f"commit_{payload.commit_id}",
            text_content=functional_summary,
            metadata={
                "repo_name": DEFAULT_REPO,
                "source_type": "commit_diff", 
                "pr_id": payload.pr_id, 
                "ticket_id": payload.ticket_id,
                "service": payload.service or "unknown"
            }
        )
        print(" Code Syntax Vector Fused Successfully!")
        return {"status": "Code Analyzed & Fused"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/webhook/github/verify", tags=["1. Software Factory (Proactive)"])
async def verify_github_pr(payload: PRVerificationRequest):
    print(f"\n [PR VERIFICATION] Intercepted PR-{payload.pr_id} for Ticket {payload.ticket_id}")
    
    verification_result = await run_in_threadpool(verify_pr_against_blueprint,
        raw_diff=payload.raw_diff, jira_blueprint_text=payload.jira_blueprint_text)
    
    if not verification_result.get("is_compliant"):
        print(" [ALERT] PR missed acceptance criteria. Initiating self-correction feedback loop...")
    else:
        print(" [SUCCESS] PR meets all blueprint criteria. Safe to merge.")

    pr_node_id = _find_node("pr", payload.pr_id)
    if not pr_node_id:
        pr_node_id = graph_manager.add_pr_node(payload.pr_id)

    if graph_manager.has_node(pr_node_id):
        pr_node = graph_manager.get_node(pr_node_id)
        pr_node["verification_result"] = json.dumps(verification_result)
        pr_node["verification_received_at"] = _utc_now_iso()
        pr_node["verification_ticket_id"] = payload.ticket_id
        pr_node["verification_commit_id"] = payload.commit_id
        graph_manager.update_node(pr_node_id, pr_node)

    return verification_result


@app.post("/webhook/deployment", tags=["1. Software Factory (Proactive)"])
async def deployment_webhook(payload: DeploymentWebhookPayload):
    print(f"\n [DEPLOYMENT] Deployment Event Received: {payload.deployment_id} ({payload.status})")
    try:
        graph_manager.add_deployment_node(
            deployment_id=payload.deployment_id,
            environment=payload.environment,
            status=payload.status
        )

        deployment_node_id = _find_node("deployment", payload.deployment_id)
        if deployment_node_id and graph_manager.has_node(deployment_node_id):
            existing = graph_manager.get_node(deployment_node_id) or {}
            graph_manager.update_node(deployment_node_id, {"deployment_received_at": existing.get("deployment_received_at") or _utc_now_iso(), **({"deployed_at": payload.deployed_at} if payload.deployed_at else {})})

        graph_manager.link_deployment_to_pr(payload.deployment_id, payload.pr_id)
        graph_manager.link_deployment_to_service(payload.deployment_id, payload.service)
        print(f" Graph updated: PR-{payload.pr_id} -> Deployment-{payload.deployment_id} -> Service: {payload.service}")
        return {
            "status": "Deployment Tracked", 
            "deployment_id": payload.deployment_id,
            "environment": payload.environment
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




@app.post("/webhook/alert", tags=["2. Observability Engine (Reactive)"])
async def datadog_webhook(payload: DatadogWebhookPayload, background_tasks: BackgroundTasks):
    print("\n [WEBHOOK] REAL DATADOG PAYLOAD RECEIVED. Offloading to background...")
    try:
        alert = normalize_datadog(payload)
        if not alert.service:
            deployed_services = {b for a,b,e in graph_manager.iter_edges() if e.get("link_type")=="updates"}
            names = {str(p.get("service_name") or p.get("name")) for i,p in graph_manager.iter_nodes()
                     if i in deployed_services and (p.get("service_name") or p.get("name"))}
            if len(names)==1: alert.service=next(iter(names))
            else: raise HTTPException(422,"No unambiguous Datadog service; supply service, a service: tag or BLASTTRACE_DEFAULT_SERVICE.")
        

        datadog_signature = _event_signature({
            "alert_id": alert.alert_id,
            "message": alert.error_msg,
            "service": alert.service,
            "status": alert.status,
            "severity": getattr(alert, "severity", None),
            "source": getattr(alert, "source", "datadog"),
        })

        existing_alert_node_id = _find_node("alert", alert.alert_id)
        if existing_alert_node_id:
            existing_alert = graph_manager.get_node(existing_alert_node_id)
            if existing_alert.get("datadog_event_signature") == datadog_signature:
                try:
                    duplicate_count = int(existing_alert.get("datadog_duplicate_count", 0))
                except (TypeError, ValueError):
                    duplicate_count = 0

                existing_alert["datadog_duplicate_count"] = duplicate_count + 1
                existing_alert["datadog_last_duplicate_at"] = _utc_now_iso()

                graph_manager.update_node(existing_alert_node_id, existing_alert)

                if not get_triage(alert.alert_id):
                    job = _queue_investigation(alert, background_tasks)
                    return {**job, "message": "Existing alert retained; its missing RCA has been scheduled."}
                print(f" [WEBHOOK] Duplicate Datadog delivery ignored for {alert.alert_id}.")
                return {
                    "status": "Duplicate Ignored",
                    "message": "Identical Datadog event was already processed.",
                    "alert_id": alert.alert_id
                }

        graph_manager.add_alert_node(alert.alert_id, alert.error_msg)

        # Preserve observability metadata on the existing alert node.
        alert_node_id = graph_manager.make_node_id("alert", alert.alert_id)
        if graph_manager.has_node(alert_node_id):
            alert_node = graph_manager.get_node(alert_node_id)
            alert_node["source"] = getattr(alert, "source", "datadog")
            alert_node["service"] = alert.service
            alert_node["status"] = alert.status
            if payload.occurred_at: alert_node["occurred_at"] = payload.occurred_at
            if payload.environment: alert_node["environment"] = payload.environment
            if getattr(alert, "severity", None) is not None:
                alert_node["severity"] = alert.severity

            # Preserve Datadog evidence even when an AppDynamics trace later
            # arrives with the same alert_id / trace_id.
            received_at = _utc_now_iso()
            alert_node["datadog_received"] = True
            alert_node["datadog_received_at"] = received_at
            alert_node["last_observed_at"] = received_at
            alert_node["datadog_event_signature"] = datadog_signature
            alert_node["datadog_message"] = alert.error_msg
            alert_node["datadog_service"] = alert.service
            alert_node["datadog_status"] = alert.status
            if getattr(alert, "severity", None) is not None:
                alert_node["datadog_severity"] = alert.severity
            _append_observability_source(alert_node, getattr(alert, "source", "datadog"))

            graph_manager.update_node(alert_node_id, alert_node)

        graph_manager.link_alert_to_service(alert.alert_id, alert.service)
        print(f" Graph updated: Linked {alert.alert_id} -> {alert.service}")
        
        job = _queue_investigation(alert, background_tasks, new_evidence=True)
        
        return {
            "status": "Accepted",
            "message": "RCA Processing in background to prevent Datadog timeout.",
            "alert_id": alert.alert_id,
            "investigation": job["investigation"],
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    

@app.post("/webhook/appdynamics", tags=["2. Observability Engine (Reactive)"])
async def ingest_apm_trace(payload: APMPayload, background_tasks: BackgroundTasks):
    return await _ingest_apm_trace(payload, background_tasks)


async def _ingest_apm_trace(payload: APMPayload, background_tasks: BackgroundTasks, *, demo_scenario=None, demo_fixture=None):
    print("\n" + "="*50)
    print(f" [APM TRACE ALERT] {payload.alert_type.upper()}")
    print(f" App: {payload.app_name} | Transaction: {payload.business_transaction}")
    print(f" Failing Tier: {payload.failing_tier}")
    print(f" Bottleneck: '{payload.exact_slow_function}' took {payload.response_time_ms}ms (Baseline: {payload.baseline_time_ms}ms)")
    print("="*50 + "\n")
    
    if not payload.trace_id:
        raise HTTPException(
            status_code=400,
            detail="trace_id is required so AppDynamics can correlate to an existing incident."
        )

    alert_id = payload.trace_id
    error_msg = f"APM Bytecode Trace: {payload.exact_slow_function} runtime spike in {payload.failing_tier}"
    

    appdynamics_signature = _event_signature({
        "trace_id": alert_id,
        "alert_type": payload.alert_type,
        "app_name": payload.app_name,
        "business_transaction": payload.business_transaction,
        "failing_tier": payload.failing_tier,
        "exact_slow_function": payload.exact_slow_function,
        "response_time_ms": payload.response_time_ms,
        "baseline_time_ms": payload.baseline_time_ms,
    })

    alert_node_id = graph_manager.make_node_id("alert", alert_id)
    alert_already_exists = graph_manager.has_node(alert_node_id)

    if alert_already_exists:
        existing_alert = graph_manager.get_node(alert_node_id)
        if existing_alert.get("appdynamics_event_signature") == appdynamics_signature:
            try:
                duplicate_count = int(existing_alert.get("appdynamics_duplicate_count", 0))
            except (TypeError, ValueError):
                duplicate_count = 0

            existing_alert["appdynamics_duplicate_count"] = duplicate_count + 1
            existing_alert["appdynamics_last_duplicate_at"] = _utc_now_iso()

            graph_manager.update_node(alert_node_id, existing_alert)

            if not get_triage(alert_id):
                job = _queue_investigation(_stored_alert(alert_id), background_tasks)
                return {**job, "message": "Existing alert retained; its missing RCA has been scheduled."}
            print(f" [APM] Duplicate AppDynamics delivery ignored for {alert_id}.")
            return {
                "status": "Duplicate Ignored",
                "message": "Identical AppDynamics event was already processed.",
                "alert_id": alert_id
            }

    # If AppDynamics is attaching to an existing Datadog alert (same id),
    # preserve the original Datadog alert message/source instead of replacing it.
    if not alert_already_exists:
        graph_manager.add_alert_node(alert_id, error_msg)
        alert_node_id = graph_manager.make_node_id("alert", alert_id)

    # Preserve the actual AppDynamics trace fields for the frontend.
    if graph_manager.has_node(alert_node_id):
        alert_node = graph_manager.get_node(alert_node_id)
        if not alert_node.get("datadog_received"):
            alert_node["source"] = "appdynamics"
            alert_node["service"] = payload.failing_tier
        received_at = _utc_now_iso()
        if demo_scenario:
            alert_node["input_provenance"] = "replayed_apm_fixture"
            alert_node["demo_scenario"] = demo_scenario
            alert_node["demo_fixture"] = demo_fixture
        alert_node["appdynamics_received"] = True
        alert_node["appdynamics_received_at"] = received_at
        alert_node["last_observed_at"] = received_at
        alert_node["appdynamics_event_signature"] = appdynamics_signature
        alert_node["appdynamics_error_msg"] = error_msg
        alert_node["alert_type"] = payload.alert_type
        alert_node["app_name"] = payload.app_name
        alert_node["business_transaction"] = payload.business_transaction
        alert_node["failing_tier"] = payload.failing_tier
        alert_node["exact_slow_function"] = payload.exact_slow_function
        alert_node["response_time_ms"] = payload.response_time_ms
        alert_node["baseline_time_ms"] = payload.baseline_time_ms
        if payload.occurred_at: alert_node["occurred_at"] = payload.occurred_at
        if payload.environment: alert_node["environment"] = payload.environment
        _append_observability_source(alert_node, "appdynamics")
        graph_manager.update_node(alert_node_id, alert_node)

    graph_manager.link_alert_to_service(alert_id, payload.failing_tier)
    print(f" Graph updated: Linked APM Trace {alert_id} -> {payload.failing_tier}")
    
    class MockAlert:
        def __init__(self, id, msg, svc, src):
            self.alert_id = id
            self.error_msg = msg
            self.service = svc
            self.source = src
            
    simulated_alert = MockAlert(alert_id, error_msg, payload.failing_tier, "appdynamics")
    
    job = _queue_investigation(simulated_alert, background_tasks, new_evidence=True)
    
    return {
        "status": "Accepted",
        "alert_id": alert_id,
        "investigation": job["investigation"],
        "message": "APM bytecode trace ingested.",
        "isolated_tier": payload.failing_tier,
        "next_step": "Initiating graph traversal and RCA in background..."
    }


@app.get("/triage", tags=["2. Observability Engine (Reactive)"])
async def get_all_triage():
    return list_triage()


@app.get("/triage/{alert_id}", tags=["2. Observability Engine (Reactive)"])
async def get_single_triage(alert_id: str):
    record = get_triage(alert_id)
    if not record:
        raise HTTPException(status_code=404, detail="Alert not found")
    return record


@app.post("/triage/{alert_id}/feedback", tags=["2. Observability Engine (Reactive)"])
async def submit_feedback(alert_id: str, payload: TriageFeedbackPayload):
    record = get_triage(alert_id)
    if not record:
        raise HTTPException(status_code=404, detail="Alert not found")
        
    alert_node=_find_node("alert",alert_id)
    if not alert_node: raise HTTPException(409,"The alert is missing from Relate; cannot attach validation evidence.")
    candidate_ids={str(c.get("commit_id")) for c in record.get("candidates",[])}
    correct=str(payload.correct_commit_id)
    rejected=set(map(str,payload.incorrect_commit_ids))
    if correct not in candidate_ids or correct in rejected or not rejected.issubset(candidate_ids):
        raise HTTPException(400,"Feedback must reference this investigation's actual candidates without contradictions.")
    existing=record.get("feedback")
    if existing:
        if str(existing.get("correct_commit_id"))!=correct or set(map(str,existing.get("incorrect_commit_ids",[])))!=rejected:
            raise HTTPException(409,"This incident is already validated. Run a new investigation to record another decision.")
    decisions={correct:"validated_cause",**{cid:"rejected_cause" for cid in sorted(rejected)}}
    targets={cid:_find_node("commit",cid) for cid in decisions}
    if any(not node for node in targets.values()):
        raise HTTPException(409,"A selected commit is missing from Relate.")
    for cid,relationship in decisions.items():
        graph_manager.link_stored_evidence(alert_node,targets[cid],relationship)
    record_feedback(alert_id,payload.model_dump())
    graph_manager.trace.emit("engineer_feedback",anchor=alert_node,correct_commit_id=correct,
                             rejected_commit_ids=sorted(rejected),learning_scope="matching incident context")
    return {"status":"Feedback recorded","alert_id":alert_id,"correct_commit_id":correct,
            "message":"Validation evidence is persisted; matching future investigations use it in feedback scoring."}


@app.post("/triage/{alert_id}/deep-feedback", tags=["2. Observability Engine (Reactive)"])
async def submit_deep_feedback(alert_id: str, payload: DeepFeedbackPayload):
    try:
        result = store_feedback_context(payload)
        return {
            "status": "success", 
            "message": "Deep feedback stored successfully", 
            "alert_id": alert_id, 
            "storage_result": result
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to store deep feedback: {str(exc)}") from exc




# ===========================================================================
# FRONTEND READ API
# Read-only views over the state already created by existing backend logic.
# ===========================================================================

@app.get("/api/overview", tags=["Frontend Read"])
async def get_frontend_overview():
    counts = {
        "jira_tickets": 0,
        "commits": 0,
        "pull_requests": 0,
        "deployments": 0,
        "services": 0,
        "alerts": 0,
        "triage_records": len(list_triage()),
    }

    for _, data in graph_manager.iter_nodes():
        node_type = _node_type(data)

        if node_type in ("jira", "jira ticket"):
            counts["jira_tickets"] += 1
        elif node_type == "commit":
            counts["commits"] += 1
        elif node_type == "pr":
            counts["pull_requests"] += 1
        elif node_type == "deployment":
            counts["deployments"] += 1
        elif node_type in ("service", "microservice"):
            counts["services"] += 1
        elif node_type == "alert":
            counts["alerts"] += 1

    return counts


@app.get("/api/software-factory", tags=["Frontend Read"])
async def get_software_factory():
    tickets = []

    for node_id, data in graph_manager.iter_nodes():
        if _node_type(data) not in ("jira", "jira ticket"):
            continue

        ticket_id = data.get("jira_id") or data.get("ticket_id")
        if not ticket_id:
            continue

        tickets.append({
            "ticket_id": ticket_id,
            "title": data.get("title"),
            "description": data.get("description"),
            "jira_owner": data.get("jira_owner"),
            "blueprint": data.get("blueprint"),
            "jira_received_at": data.get("jira_received_at"),
        })

    tickets.sort(
        key=lambda item: item.get("jira_received_at") or "",
        reverse=True
    )

    return tickets


@app.get("/api/software-factory/{ticket_id}", tags=["Frontend Read"])
async def get_software_factory_ticket(ticket_id: str):
    jira_node_id = _find_node("jira", ticket_id)

    if not jira_node_id:
        raise HTTPException(status_code=404, detail="JIRA ticket not found")

    jira_data = graph_manager.get_node(jira_node_id)

    predicted_services = []
    commits = []

    # Predicted impact is directional from Jira -> service in existing code.
    for neighbor in graph_manager.successors(jira_node_id):
        node_data = graph_manager.get_node(neighbor)
        edge_data = graph_manager.get_edge_data(jira_node_id, neighbor) or {}

        if (
            _node_type(node_data) in ("service", "microservice")
            and _edge_type(edge_data) in ("predicted_impact", "affects")
        ):
            predicted_services.append({
                "service": node_data.get("service_name") or node_data.get("name"),
                "relationship": _edge_type(edge_data),
            })

    # Existing graph relationship methods can use different edge directions,
    # so use an undirected view only for reading the Jira->Commit->PR->Deployment chain.
    for neighbor in graph_manager.neighbors(jira_node_id):
        commit_data = graph_manager.get_node(neighbor)
        if _node_type(commit_data) != "commit":
            continue
        changed_files = _parse_json_attribute(commit_data.get("changed_files"))
        if not isinstance(changed_files, list):
            changed_files = []

        commit_item = {
            "commit_id": commit_data.get("commit_id"),
            "diff_summary": commit_data.get("diff_summary"),
            "feedback_score": commit_data.get("feedback_score"),
            "github_received_at": commit_data.get("github_received_at"),
            "changed_files": changed_files,
            "pull_requests": [],
        }

        for pr_node_id in graph_manager.neighbors(neighbor):
            pr_data = graph_manager.get_node(pr_node_id)
            if _node_type(pr_data) != "pr":
                continue

            pr_item = {
                "pr_id": pr_data.get("pr_id"),
                "verification": _parse_json_attribute(
                    pr_data.get("verification_result")
                ),
                "verification_received_at": pr_data.get("verification_received_at"),
                "deployments": [],
            }

            for deployment_node_id in graph_manager.neighbors(pr_node_id):
                deployment_data = graph_manager.get_node(deployment_node_id)
                if _node_type(deployment_data) != "deployment":
                    continue

                deployment_item = {
                    "deployment_id": deployment_data.get("deployment_id"),
                    "environment": deployment_data.get("environment"),
                    "status": deployment_data.get("status"),
                    "deployment_received_at": deployment_data.get("deployment_received_at"),
                    "services": [],
                }

                for service_node_id in graph_manager.neighbors(deployment_node_id):
                    service_data = graph_manager.get_node(service_node_id)
                    if _node_type(service_data) not in ("service", "microservice"):
                        continue

                    service_name = (
                        service_data.get("service_name")
                        or service_data.get("name")
                    )

                    if service_name:
                        deployment_item["services"].append(service_name)

                pr_item["deployments"].append(deployment_item)

            commit_item["pull_requests"].append(pr_item)

        commits.append(commit_item)

    return {
        "ticket_id": jira_data.get("jira_id") or jira_data.get("ticket_id") or ticket_id,
        "title": jira_data.get("title"),
        "description": jira_data.get("description"),
        "jira_owner": jira_data.get("jira_owner"),
        "jira_received_at": jira_data.get("jira_received_at"),
        "blueprint": jira_data.get("blueprint"),
        "predicted_services": predicted_services,
        "commits": commits,
    }


@app.get("/api/incidents", tags=["Frontend Read"])
async def get_incidents():
    triage_by_alert = {
        str(record.get("alert_id")): record
        for record in list_triage()
        if record.get("alert_id") is not None
    }

    incidents = []

    for node_id, data in graph_manager.iter_nodes():
        if _node_type(data) != "alert":
            continue

        alert_id = data.get("alert_id")
        services = []

        for neighbor in graph_manager.neighbors(node_id):
            neighbor_data = graph_manager.get_node(neighbor)
            if _node_type(neighbor_data) not in ("service", "microservice"):
                continue

            service_name = (
                neighbor_data.get("service_name")
                or neighbor_data.get("name")
            )
            if service_name and service_name not in services:
                services.append(service_name)

        sources = _parse_json_attribute(data.get("observability_sources"))
        if not isinstance(sources, list):
            sources = []
        if data.get("source") and data.get("source") not in sources:
            sources.append(data.get("source"))

        triage_record = triage_by_alert.get(str(alert_id))

        incidents.append({
            "alert_id": alert_id,
            "message": data.get("datadog_message") or data.get("message") or data.get("appdynamics_error_msg"),
            "source": data.get("source"),
            "sources": sources,
            "status": data.get("datadog_status") or data.get("status"),
            "severity": data.get("datadog_severity") or data.get("severity"),
            "service": data.get("datadog_service") or data.get("service") or data.get("failing_tier"),
            "services": services,
            "has_appdynamics": bool(data.get("appdynamics_received")),
            "datadog_received_at": data.get("datadog_received_at"),
            "appdynamics_received_at": data.get("appdynamics_received_at"),
            "last_observed_at": data.get("last_observed_at"),
            "input_provenance": data.get("input_provenance"),
            "demo_scenario": data.get("demo_scenario"),
            "triage_status": triage_record.get("status") if triage_record else None,
            "triage": triage_record,
            "investigation": _investigation_info(data, triage_record),
        })

    incidents.sort(
        key=lambda item: item.get("last_observed_at") or "",
        reverse=True
    )

    return incidents


@app.get("/api/incidents/{alert_id}", tags=["Frontend Read"])
async def get_incident(alert_id: str):
    alert_node_id = _find_node("alert", alert_id)

    if not alert_node_id:
        raise HTTPException(status_code=404, detail="Alert not found")

    data = graph_manager.get_node(alert_node_id)

    services = []
    service_nodes = []
    for neighbor in graph_manager.neighbors(alert_node_id):
        neighbor_data = graph_manager.get_node(neighbor)
        if _node_type(neighbor_data) not in ("service", "microservice"):
            continue

        service_name = (
            neighbor_data.get("service_name")
            or neighbor_data.get("name")
        )
        if service_name and service_name not in services:
            services.append(service_name)
            service_nodes.append(_serialize_graph_node(neighbor, neighbor_data))

    sources = _parse_json_attribute(data.get("observability_sources"))
    if not isinstance(sources, list):
        sources = []
    if data.get("source") and data.get("source") not in sources:
        sources.append(data.get("source"))

    triage_record = get_triage(alert_id)

    datadog = None
    if data.get("datadog_received"):
        datadog = {
            "message": data.get("datadog_message"),
            "service": data.get("datadog_service"),
            "status": data.get("datadog_status"),
            "severity": data.get("datadog_severity"),
        }

    appdynamics = None
    if data.get("appdynamics_received") or data.get("source") == "appdynamics":
        appdynamics = {
            "message": data.get("appdynamics_error_msg"),
            "alert_type": data.get("alert_type"),
            "app_name": data.get("app_name"),
            "business_transaction": data.get("business_transaction"),
            "failing_tier": data.get("failing_tier"),
            "exact_slow_function": data.get("exact_slow_function"),
            "response_time_ms": data.get("response_time_ms"),
            "baseline_time_ms": data.get("baseline_time_ms"),
        }

    return {
        "alert_id": data.get("alert_id") or alert_id,
        "message": data.get("datadog_message") or data.get("message") or data.get("appdynamics_error_msg"),
        "source": data.get("source"),
        "sources": sources,
        "status": data.get("datadog_status") or data.get("status"),
        "severity": data.get("datadog_severity") or data.get("severity"),
        "service": data.get("datadog_service") or data.get("service") or data.get("failing_tier"),
        "services": services,
        "service_nodes": service_nodes,
        "input_provenance": data.get("input_provenance"),
        "demo_scenario": data.get("demo_scenario"),
        "demo_fixture": data.get("demo_fixture"),
        "datadog": datadog,
        "appdynamics": appdynamics,
        "datadog_received_at": data.get("datadog_received_at"),
        "appdynamics_received_at": data.get("appdynamics_received_at"),
        "last_observed_at": data.get("last_observed_at"),
        "triage": triage_record,
        "investigation": _investigation_info(data, triage_record),
        "lineages": _build_incident_lineages(alert_id, triage_record),
    }


@app.post("/api/incidents/{alert_id}/investigate", tags=["2. Observability Engine (Reactive)"])
async def retry_incident(alert_id: str, request: Request, background_tasks: BackgroundTasks):
    _require_local_graph(request)
    return _queue_investigation(_stored_alert(alert_id), background_tasks)


@app.post("/system/reset", tags=["System Management"])
async def reset_system():
    print("\n  [SYSTEM] Wiping Graph Cache, ChromaDB, and Triage Store...")
    try:
        graph_manager.reset_graph()
        all_ids = chroma_manager.collection.get()['ids']
        if all_ids:
            chroma_manager.collection.delete(ids=all_ids)
            
        reset_triage_store()
        
        print("  Clear complete! Database ready for new project profiles.")
        return {"status": "Database cleared successfully"}
    except Exception as e:
        return {"status": "Reset partially successful", "detail": str(e)}

def _require_local_graph(request: Request):
    # New graph APIs expose repository metadata; do not expose them on a public webhook tunnel.
    if (request.client is None or request.client.host not in ("127.0.0.1", "::1")
            or request.url.hostname not in ("localhost", "127.0.0.1", "::1")):
        raise HTTPException(403, "Use the local BlastTrace graph API at localhost:8000")
    origin = request.headers.get("origin", "")
    if origin and origin not in ("null", "http://localhost:5500", "http://127.0.0.1:5500", "http://localhost:8000", "http://127.0.0.1:8000"):
        raise HTTPException(403, "Use the local demo frontend on port 5500")

@app.get("/api/graph", tags=["Graph Intelligence"])
def get_knowledge_graph(request: Request):
    _require_local_graph(request)
    return graph_manager.graph_snapshot()

@app.get("/api/graph/events", tags=["Graph Intelligence"])
def get_graph_events(request: Request, after: int = 0):
    _require_local_graph(request)
    return graph_manager.trace.since(after)

@app.get("/api/graph/index-status", tags=["Graph Intelligence"])
def graph_index_status(request: Request):
    _require_local_graph(request)
    return {"configured": bool(os.getenv("BLASTTRACE_REPO_PATH")), "running": _index_lock.locked()}

@app.post("/api/graph/index", tags=["Graph Intelligence"])
def start_graph_index(request: Request, background_tasks: BackgroundTasks):
    # Local, opt-in demo action. Never accept an arbitrary path from the browser.
    _require_local_graph(request)
    repo = os.getenv("BLASTTRACE_REPO_PATH")
    if not repo or not Path(repo).is_dir():
        raise HTTPException(400, "Set BLASTTRACE_REPO_PATH to the local repository in .env and restart")
    if not _index_lock.acquire(blocking=False):
        raise HTTPException(409, "Indexing is already running")
    def index_job():
        try:
            from codebase_indexer import index_repository
            with _workflow_lock:
                index_repository(repo, DEFAULT_REPO, graph_manager=graph_manager)
        except Exception as exc:
            graph_manager.trace.emit("index_error", message=str(exc)[:300])
        finally:
            _index_lock.release()
    background_tasks.add_task(index_job)
    return {"status":"Indexing scheduled"}


class DemoIncidentRequest(BaseModel):
    run_id: str


@app.post("/api/demo/incidents/{scenario}", tags=["Local demo"])
async def replay_demo_incident(scenario: str, payload: DemoIncidentRequest, request: Request, background_tasks: BackgroundTasks):
    _require_local_graph(request)
    # Explicit JSON requests from the local frontend; do not accept arbitrary webhook data.
    if scenario not in SCENARIOS:
        raise HTTPException(404, "Unknown demo incident")
    try:
        values, fixture = build_replay(scenario, payload.run_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    alert_id = values["trace_id"]
    if graph_manager.has_node(graph_manager.make_node_id("alert", alert_id)):
        raise HTTPException(409, "This replay ID already exists")
    graph_manager.trace.emit("demo_alert_replay", anchor=graph_manager.make_node_id("alert", alert_id),
                             scenario=scenario, fixture=fixture, input_provenance="replayed_apm_fixture")
    result = await _ingest_apm_trace(APMPayload(**values), background_tasks,
                                     demo_scenario=scenario, demo_fixture=fixture)
    return {**result, "alert_id": alert_id, "input_provenance": "replayed_apm_fixture"}

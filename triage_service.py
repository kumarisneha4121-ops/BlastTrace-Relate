def enrich_candidates(graph_manager, leaderboard, candidate_details):
    enriched = []
    details_map = {c["commit_id"]: c for c in candidate_details}
    
    for item in leaderboard:
        c_id = item["commit_id"]
        ctx = graph_manager.get_commit_context(c_id)
        details = details_map.get(c_id, {})
        
        item["pr_id"] = ctx.get("pr_id", "UNKNOWN")
        item["ticket_id"] = ctx.get("ticket_id", "UNKNOWN")
        item["jira_owner"] = ctx.get("jira_owner", "Unassigned")
        item["diff_summary"] = ctx.get("diff_summary", "No summary")
        item["path"] = details.get("path", [])
        
        enriched.append(item)
    return enriched

def build_triage_record(alert, enriched_leaderboard):
    return {
        "alert_id": alert.alert_id,
        "service": alert.service,
        "status": "awaiting_validation",
        "candidates": enriched_leaderboard,
        "feedback": None
    }
"""Evidence-based RCA over records read from Relate, without scenario-specific rules.
The graph is authoritative for deployment eligibility; incomplete evidence is reported,
not silently converted into a valid path. Feedback is scoped to matching incident context.
"""
from collections import defaultdict, deque
from datetime import datetime, timezone
import json
import re
import math


def numeric(value, fallback):
    try:
        number=float(value)
        return number if math.isfinite(number) else fallback
    except (TypeError,ValueError):
        return fallback


def kind(props):
    return str(props.get('node_type') or props.get('type') or '').lower()


def iso_time(value):
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return result if result.tzinfo else result.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def incident_context(props):
    """Never use replay IDs, fixture names, or the candidate being investigated."""
    normalize = lambda x: ' '.join(str(x or '').casefold().split())
    service = normalize(props.get('failing_tier') or props.get('datadog_service') or props.get('service'))
    function = normalize(props.get('exact_slow_function'))
    transaction = normalize(props.get('business_transaction'))
    if function or transaction:
        return (service, normalize(props.get('alert_type')), transaction, function)
    message = normalize(props.get('datadog_message') or props.get('message'))
    return (service, message) if message and service else None


def changed_paths(props):
    value = props.get('changed_files') or []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return []
    if not isinstance(value, list):
        return []
    return sorted({str(p).replace('\\', '/') for row in value if isinstance(row, dict)
                   for p in (row.get('path'), row.get('old_path')) if p and p != '/dev/null'})


def component_matches(alert, commit):
    """Positive hints only: absence of a symbol/file match is not proof of innocence."""
    function = str(alert.get('exact_slow_function') or '')
    if not function:
        return []
    # Prefer qualified identifiers and exact tokens over substring matches.
    tokens = set(re.findall(r'[A-Za-z_$][\w$]*', function)) - {'in', 'at'}
    files = changed_paths(commit)
    diff = str(commit.get('raw_diff') or '')
    corpus = set(re.findall(r'[A-Za-z_$][\w$]*', '\n'.join(files) + '\n' + diff))
    return sorted(tokens & corpus)


def select_candidates(nodes, links, evidence, alert_node):
    """Inputs: node dict and (source, target, properties) rows from Relate.
    Both legacy delivery edge orientations are recognized, but unrelated / predicted
    edges cannot supply deployment evidence. All returned paths preserve stored edges.
    """
    alert = nodes.get(alert_node, {})
    commits = {i: p for i, p in nodes.items() if kind(p) == 'commit' and p.get('commit_id') and not p.get('is_stub')}
    adj = defaultdict(list)
    for a, b, props in links:
        if a not in nodes or b not in nodes:
            continue
        rel = props.get('link_type') or props.get('edge_type')
        adj[a].append((b, rel, (a,b,props), True))
        adj[b].append((a, rel, (a,b,props), False))

    # Walk actual runtime dependencies in the caller -> dependency direction only.
    service_paths = {}
    q = deque()
    for s, rel, edge, forward in adj[alert_node]:
        if rel == 'fired_on' and forward and kind(nodes[s]) in ('service','microservice'):
            service_paths[s] = ([alert_node,s], [edge]); q.append(s)
    while q:
        s = q.popleft()
        path, edges = service_paths[s]
        for t, rel, edge, forward in adj[s]:
            if rel == 'depends_on' and forward and t not in service_paths and kind(nodes[t]) in ('service','microservice'):
                service_paths[t] = (path+[t], edges+[edge]); q.append(t)

    observed = iso_time(alert.get('occurred_at') or alert.get('last_observed_at') or alert.get('appdynamics_received_at') or alert.get('datadog_received_at'))
    valid_paths = {}
    exclusions = defaultdict(set)
    for s,(base_path,base_edges) in service_paths.items():
        for d, rel, de, fwd in adj[s]:
            if rel != 'updates' or fwd or kind(nodes[d]) != 'deployment':
                continue
            dep = nodes[d]
            status = str(dep.get('status') or '').casefold().strip()
            deployed = iso_time(dep.get('deployed_at'))
            received = iso_time(dep.get('deployment_received_at'))
            invalid = None
            if status in {'failed','failure','error','cancelled','canceled','aborted','pending','queued','in_progress','running','not_deployed','rolled_back'}:
                invalid = 'Deployment not successful: '+status
            elif observed and deployed and deployed > observed:
                invalid = 'Deployment recorded after alert'
            elif alert.get('environment') and dep.get('environment') and str(alert['environment']).casefold()!=str(dep['environment']).casefold():
                invalid = 'Different recorded environment'
            if dep.get('is_stub'):
                invalid = 'Deployment is an unresolved placeholder'
            for pr, rel2, pe, forward2 in adj[d]:
                if kind(nodes[pr]) != 'pr' or not ((rel2=='contains_pr' and forward2) or (rel2=='deployed_in' and not forward2)):
                    continue
                for c, rel3, ce, forward3 in adj[pr]:
                    if c not in commits or not ((rel3=='contains_commit' and forward3) or (rel3=='included_in' and not forward3)):
                        continue
                    if invalid:
                        exclusions[c].add(invalid); continue
                    path = base_path+[d,pr,c]
                    path_edges = base_edges+[de,pe,ce]
                    # Prefer shortest actual dependency chain, then stable node IDs.
                    key=(len(path),tuple(path))
                    if c not in valid_paths or key < valid_paths[c][0]:
                        warnings=[]
                        if not status: warnings.append('Deployment status unavailable')
                        if not deployed or not observed: warnings.append('Actual deployment/alert chronology incomplete')
                        if observed and received and received > observed and not deployed: warnings.append('Deployment receipt follows alert; actual deployment time unknown')
                        valid_paths[c]=(key,path,path_edges,warnings)

    signature=incident_context(alert)
    # One edge per historical alert/commit, explicitly scoped to the same symptom.
    history=defaultdict(dict)
    if signature:
        for a,c,p in evidence:
            outcome=p.get('link_type')
            if a==alert_node or c not in valid_paths or outcome not in ('validated_cause','rejected_cause'):
                continue
            historic=nodes.get(a,{})
            historical_time=iso_time(historic.get('occurred_at') or historic.get('last_observed_at'))
            if observed and historical_time and historical_time>observed: continue
            if incident_context(historic)==signature:
                history[c][a]=outcome

    details=[]
    for c,(_,path,edges,warnings) in valid_paths.items():
        props=commits[c]
        confirmed=sum(v=='validated_cause' for v in history[c].values())
        rejected=sum(v=='rejected_cause' for v in history[c].values())
        # Preserve legacy neutral/learned score when no context-specific feedback exists.
        base=max(0,min(1,numeric(props.get('feedback_score'),.5)))
        learned=(2*base+confirmed)/(2+confirmed+rejected) if confirmed+rejected else base
        # Same graph weighting formula as the baseline, on the actual accepted path.
        weights=[numeric(p.get('weight'),1.0) for _,_,p in edges]
        graph_score=round(min(max((sum(weights)/len(weights))/3,.2),1),2)
        details.append(dict(commit_id=str(props['commit_id']),path_ids=path,edge_rows=edges,
                            graph_score=graph_score,feedback_score=round(learned,4),
                            feedback_baseline=base,feedback_confirmed=confirmed,feedback_rejected=rejected,
                            feedback_alerts=sorted(history[c]),component_matches=component_matches(alert,props),
                            changed_files=changed_paths(props),warnings=warnings))
    details.sort(key=lambda d:(-len(d['component_matches']),-d['feedback_score'],d['commit_id']))
    excluded=[{'commit_id':str(p['commit_id']),'reasons':sorted(exclusions[c]) or ['No recorded alert/service/deployment/PR/commit path']}
              for c,p in sorted(commits.items()) if c not in valid_paths]
    return {'details':details,'excluded':excluded,'total_commits':len(commits),'service_count':len(service_paths)}

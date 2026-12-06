"""Bounded, process-local application trace; Relate remains the graph source of truth."""
from collections import deque
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4
from copy import deepcopy

# Deliberately avoid exporting full code, raw webhook payloads, or blueprint text.
NODE_FIELDS = ('node_type','type','jira_id','ticket_id','title','description','jira_owner','commit_id','pr_id',
    'deployment_id','deployed_at','deployment_received_at','service_name','name','environment_name','environment','status',
    'alert_id','occurred_at','last_observed_at','message','source','input_provenance','demo_scenario','demo_fixture','file_path','file_hash','chunk_count','is_stub',
    'feedback_score','file_provenance','diff_summary','verification_received_at','verification_ticket_id','verification_commit_id','exact_slow_function','response_time_ms','baseline_time_ms')

def node_view(node_id, props):
    if props is None:
        return None
    return {'id': node_id, 'label': node_id.split('::')[-1],
            'type': props.get('node_type') or props.get('type') or 'unknown',
            'properties': {k: props[k] for k in NODE_FIELDS if k in props and props[k] is not None}}

def edge_view(source, target, props, kind='LINK'):
    if props is None:
        return None
    return {'id': f'{kind}|{source}|{target}', 'source': source, 'target': target,
            'relationship': props.get('link_type') or kind.lower(), 'weight': props.get('weight'),
            'properties': {k:v for k,v in props.items() if k in ('link_type','weight','chunk_count','distance','source_type','matched_service')},
            'kind': kind}

class GraphTrace:
    def __init__(self, capacity=10000):
        self.lock = RLock()
        self.session = uuid4().hex
        self.events = deque(maxlen=capacity)
        self.seq = 0

    def emit(self, action, *, nodes=(), edges=(), removed_edges=(), **detail):
        with self.lock:
            self.seq += 1
            event = {'seq':self.seq, 'at':datetime.now(timezone.utc).isoformat(), 'action':action,
                     'nodes':list(nodes), 'edges':list(edges), 'removed_edges':list(removed_edges), **detail}
            self.events.append(deepcopy(event))
            return event

    def since(self, after):
        with self.lock:
            oldest = self.events[0]['seq'] if self.events else self.seq+1
            return {'session':self.session,'cursor':self.seq,'gap':after < oldest-1 or after>self.seq,
                    'events':[e for e in self.events if e['seq']>after]}

"""Run: python test_graph_visualization.py. Uses a temporary Relate database, not your application DB."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from graph_trace import GraphTrace

class TraceTests(unittest.TestCase):
    def test_trace_cursor(self):
        trace=GraphTrace(2)
        trace.emit('a');trace.emit('b');trace.emit('c')
        self.assertTrue(trace.since(0)['gap'])
        self.assertEqual([e['seq'] for e in trace.since(1)['events']], [2,3])
        self.assertFalse(trace.since(3)['gap'])

    def test_real_graph_events_and_evidence(self):
        from graph_manager import GraphManager
        with TemporaryDirectory() as tmp:
            g=GraphManager('ebikes-lwc', Path(tmp)/'test.rl')
            try:
                f=g.add_file_node('force-app/main/default/lwc/productExplorer/productExplorer.js',chunk_count=2)
                service=g.add_service_node('salesforce-lwc')
                g.link_nodes(f,service,'belongs_to_service')
                jira=g.add_jira_node('SFDC-99','Improve product explorer','test fixture')
                g.link_code_match(jira,f,2,'salesforce-lwc')
                g.link_nodes(jira,service,'predicted_impact')
                snap=g.graph_snapshot()
                self.assertEqual(snap['node_count'],3)
                self.assertEqual(snap['edge_count'],3)
                self.assertTrue(any(e['relationship']=='matched_code' and e['kind']=='EVIDENCE' for e in snap['edges']))
                self.assertEqual(len(g.iter_edges()),2) # matched-code does not alter RCA LINK traversal
                events=g.trace.since(0)['events']
                self.assertEqual(sum(e['action']=='node_created' for e in events),3)
                self.assertEqual(sum(e['action']=='relationship_created' for e in events),2)
                cursor=snap['cursor']
                g.add_service_node('salesforce-lwc')
                self.assertFalse(g.trace.since(cursor)['events']) # no fabricated node creation
                g.clear_code_matches(jira)
                g.remove_predicted_impacts(jira)
                self.assertEqual(g.graph_snapshot()['edge_count'],1)
                commit=g.add_commit_node('lwc_commit_001')
                pr=g.add_pr_node('505');deployment=g.add_deployment_node('DEP-LWC-prod','prod','success')
                g.link_commit_to_pr('lwc_commit_001','505')
                g.link_deployment_to_pr('DEP-LWC-prod','505')
                g.link_deployment_to_service('DEP-LWC-prod','salesforce-lwc')
                alert=g.add_alert_node('APM-TEST','slow product explorer');g.link_alert_to_service('APM-TEST','salesforce-lwc')
                candidates=g.get_candidate_root_cause_nodes('APM-TEST')
                self.assertEqual(candidates,['lwc_commit_001'])
                detail=g.get_candidate_details('APM-TEST',candidates)[0]
                self.assertEqual(detail['evidence']['path_ids'],[alert,service,deployment,pr,commit])
                self.assertTrue(all(e['source'] and e['target'] for e in detail['evidence']['edges']))
                self.assertEqual(detail['graph_score'],.33)
                g.apply_triage_feedback(detail['evidence']['path_ids'],[],'lwc_commit_001',[])
                self.assertTrue(any(e['action']=='relationship_updated' for e in g.trace.since(0)['events']))
                g.reset_graph()
                self.assertEqual(g.graph_snapshot()['node_count'],0)
                self.assertEqual(g.trace.since(0)['events'][-1]['action'],'graph_reset')
            finally:g.close()

if __name__=='__main__':unittest.main()

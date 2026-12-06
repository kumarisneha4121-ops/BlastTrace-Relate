"""Native Relate regression checks on a fresh temporary database. Run locally."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from graph_manager import GraphManager

class RelateTests(unittest.TestCase):
    def test_graph_filter_and_persistent_feedback(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.rl';g=GraphManager('test-repo',path)
            try:
                for c in ('a','b','incorrect'):
                    g.add_commit_node(c,'Generic change summary')
                    g.add_pr_node('pr-'+c);g.link_commit_to_pr(c,'pr-'+c)
                for c in ('a','b'):
                    g.add_deployment_node('dep-'+c,'production','success');g.link_deployment_to_pr('dep-'+c,'pr-'+c);g.link_deployment_to_service('dep-'+c,'api')
                j=g.add_jira_node('T','Test','Description');s=g.add_service_node('api');g.link_nodes(j,s,'predicted_impact');g.link_ticket_to_commit('T','incorrect')
                a=g.add_alert_node('first','slow');g.update_node(a,{'service':'api','exact_slow_function':'read()','business_transaction':'read','alert_type':'slow'});g.link_alert_to_service('first','api')
                result=g.investigate_candidates('first');self.assertEqual({d['commit_id'] for d in result['details']},{'a','b'});self.assertEqual(result['excluded'][0]['commit_id'],'incorrect')
                g.link_stored_evidence(a,g.make_node_id('commit','b'),'validated_cause');g.link_stored_evidence(a,g.make_node_id('commit','a'),'rejected_cause')
                snap=g.graph_snapshot();self.assertEqual(sum(e['relationship'] in ('validated_cause','rejected_cause') for e in snap['edges']),2)
            finally:g.close()
            g=GraphManager('test-repo',path)
            try:
                a2=g.add_alert_node('second','slow');g.update_node(a2,{'service':'api','exact_slow_function':'read()','business_transaction':'read','alert_type':'slow'});g.link_alert_to_service('second','api')
                scores={d['commit_id']:d['feedback_score'] for d in g.investigate_candidates('second')['details']}
                self.assertGreater(scores['b'],scores['a']);self.assertAlmostEqual(scores['b'],.6667,places=4)
                print('Native Relate persisted validation and filtered candidate evidence:',scores)
            finally:g.close()

if __name__=='__main__':unittest.main()

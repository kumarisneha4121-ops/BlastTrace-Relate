"""Synthetic, isolated logic tests. No application database or API credentials required."""
import unittest
from unittest.mock import patch
from rca_reasoning import select_candidates
from diff_analyzer import rank_candidate_commits

class RCATests(unittest.TestCase):
    def setUp(self):
        self.nodes={};self.edges=[];self.evidence=[]
        self.add('alert','alert',service='api',exact_slow_function='fetchItems()',business_transaction='read',alert_type='slow',occurred_at='2026-01-02T00:00:00Z')
        self.add('service','microservice',service_name='api');self.link('alert','service','fired_on')
        self.add('dependency','microservice',service_name='db');self.link('service','dependency','depends_on')
        self.deploy('a','service',status='success',deployed_at='2026-01-01T00:00:00Z')
        self.deploy('b','dependency',reverse=True,status='success')
        self.deploy('failed','service',status='failed')
        self.deploy('future','service',status='success',deployed_at='2026-01-03T00:00:00Z')
        self.add('jira','jira ticket');self.add('predicted','commit',commit_id='predicted')
        self.link('jira','service','predicted_impact');self.link('jira','predicted','implemented_by')
        self.add('other','microservice');self.link('other','service','depends_on');self.deploy('unrelated','other',status='success')
        self.add('isolated','commit',commit_id='isolated')
    def add(self,id,t,**p):self.nodes[id]={'node_type':t,**p}
    def link(self,a,b,r):self.edges.append((a,b,{'link_type':r,'weight':1.0}))
    def deploy(self,c,s,reverse=False,**p):
        self.add(c,'commit',commit_id=c,feedback_score=.5);self.add(c+'-pr','pr');self.add(c+'-d','deployment',**p)
        self.link(c+'-d',s,'updates')
        if reverse:
            self.link(c+'-pr',c+'-d','deployed_in');self.link(c+'-pr',c,'contains_commit')
        else:
            self.link(c+'-d',c+'-pr','contains_pr');self.link(c,c+'-pr','included_in')
    def result(self,alert='alert'):return select_candidates(self.nodes,self.edges,self.evidence,alert)
    def test_filter(self):
        r=self.result();self.assertEqual({d['commit_id'] for d in r['details']},{'a','b'})
        self.assertEqual({c['commit_id'] for c in r['excluded']},{'predicted','failed','future','isolated','unrelated'})
        self.assertEqual(r['total_commits'],7)
        byid={d['commit_id']:d for d in r['details']}
        self.assertEqual(byid['a']['path_ids'],['alert','service','a-d','a-pr','a'])
        self.assertEqual(byid['b']['path_ids'],['alert','service','dependency','b-d','b-pr','b'])
        self.assertTrue(all(e in self.edges for d in r['details'] for e in d['edge_rows']))
    def test_missing_deployment(self):
        self.edges=[e for e in self.edges if e[2]['link_type']!='updates']
        self.assertFalse(self.result()['details'])
    def test_actual_file_symbol_match(self):
        self.nodes['a']['raw_diff']='+ function fetchItems() { return []; }'
        self.nodes['a']['changed_files']='[{"path":"src/fetchItems.js"}]'
        self.assertEqual(self.result()['details'][0]['component_matches'],['fetchItems'])
        self.assertEqual(self.result()['details'][0]['changed_files'],['src/fetchItems.js'])
    def test_feedback_is_context_specific_and_improves_rank(self):
        before=self.result()['details']
        self.add('prior','alert',service='api',exact_slow_function='fetchItems()',business_transaction='read',alert_type='slow',occurred_at='2026-01-01T00:00:00Z')
        self.evidence=[('prior','b',{'link_type':'validated_cause'}),('prior','a',{'link_type':'rejected_cause'})]
        after=self.result()['details'];scores={d['commit_id']:d['feedback_score'] for d in after}
        self.assertAlmostEqual(scores['a'],.3333,places=4);self.assertAlmostEqual(scores['b'],.6667,places=4)
        # Repeated identical records cannot count as multiple votes.
        self.evidence*=2;self.assertEqual(self.result()['details'],after)
        payload=[dict(commit_id=c,semantic_score=.8,ai_insight='generic summary') for c in ('a','b')]
        with patch('diff_analyzer.generate_text',return_value='[{"commit_id":"a","semantic_score":0.8,"reason":"test"},{"commit_id":"b","semantic_score":0.8,"reason":"test"}]'):
            self.assertEqual(rank_candidate_commits('slow',payload,'rules',before)[0]['commit_id'],'a')
            self.assertEqual(rank_candidate_commits('slow',payload,'rules',after)[0]['commit_id'],'b')
        self.nodes['alert']['exact_slow_function']='otherFunction()'
        self.assertEqual({d['feedback_score'] for d in self.result()['details']},{.5})
    def test_untrusted_ai_output_and_missing_scores(self):
        c=[dict(commit_id='a',semantic_score=.8,ai_insight='one'),dict(commit_id='b',semantic_score=.7,ai_insight='two')]
        with patch('diff_analyzer.generate_text',return_value='[{"commit_id":"invented","semantic_score":1},{"commit_id":"a","semantic_score":"nan"}]'):
            ranks=rank_candidate_commits('slow',c,'rules',self.result()['details'])
        self.assertEqual({r['commit_id'] for r in ranks},{'a','b'});self.assertTrue(all(r['ranking_source']=='vector_only' for r in ranks))
        with patch('diff_analyzer.generate_text',side_effect=RuntimeError('offline')):
            self.assertEqual(rank_candidate_commits('slow',[dict(commit_id='a',ai_insight='one')],'rules'),[])

if __name__=='__main__':unittest.main()

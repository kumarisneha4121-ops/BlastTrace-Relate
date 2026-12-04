"""Run without credentials: python test_llm_client.py
Live smoke test: python test_llm_client.py --live
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock

from llm_client import generate_text


class ProviderTests(unittest.TestCase):
    @patch.dict(os.environ, {'LLM_PROVIDER': 'groq', 'GROQ_API_KEY': 'fake-test-key', 'GROQ_MODEL': 'openai/gpt-oss-120b'}, clear=True)
    @patch('llm_client.requests.post')
    def test_groq(self, post):
        post.return_value = Mock(ok=True)
        post.return_value.json.return_value = {'choices': [{'message': {'content': 'OK', 'reasoning': 'ignored'}, 'finish_reason': 'stop'}]}
        self.assertEqual(generate_text('test'), 'OK')
        kwargs = post.call_args.kwargs
        self.assertEqual(kwargs['json']['messages'], [{'role': 'user', 'content': 'test'}])
        self.assertEqual(kwargs['json']['model'], 'openai/gpt-oss-120b')
        self.assertFalse(kwargs['json']['include_reasoning'])
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer fake-test-key')

    @patch.dict(os.environ, {'LLM_PROVIDER': 'groq', 'GROQ_API_KEY': ''}, clear=True)
    def test_missing_key(self):
        with self.assertRaisesRegex(RuntimeError, 'GROQ_API_KEY'):
            generate_text('test')

    @patch.dict(os.environ, {'LLM_PROVIDER': 'groq', 'GROQ_API_KEY': 'fake-test-key'}, clear=True)
    @patch('llm_client.requests.post')
    def test_rate_limit(self, post):
        post.return_value = Mock(ok=False, status_code=429)
        with self.assertRaisesRegex(RuntimeError, '429'):
            generate_text('test')

    @patch.dict(os.environ, {'LLM_PROVIDER': 'ollama'}, clear=True)
    def test_ollama(self):
        fake = SimpleNamespace(generate=Mock(return_value={'response': 'LOCAL'}))
        with patch.dict(sys.modules, {'ollama': fake}):
            self.assertEqual(generate_text('test'), 'LOCAL')
        fake.generate.assert_called_once_with(model='llama3:8b', prompt='test')

    @patch.dict(os.environ, {'LLM_PROVIDER': 'groq', 'GROQ_API_KEY': 'fake-test-key'}, clear=True)
    @patch('llm_client.requests.post')
    def test_existing_workflows(self, post):
        from ai_engine import generate_and_verify_test_plan
        from diff_analyzer import analyze_code_diff, rank_candidate_commits, generate_predictive_test_plan
        from pr_verifier import verify_pr_against_blueprint
        outputs = iter(['draft', 'verified', 'summary', '[{"commit_id":"abc","semantic_score":0.9,"reason":"test"}]', 'blueprint', '{"is_compliant":true,"coverage_score":1,"missing_criteria":[],"feedback_comment":"OK"}'])
        def completion(*args, **kwargs):
            result = Mock(ok=True)
            result.json.return_value = {'choices': [{'message': {'content': next(outputs)}, 'finish_reason': 'stop'}]}
            return result
        post.side_effect = completion
        self.assertEqual(generate_and_verify_test_plan('task', ['svc'], 'rules'), 'verified')
        self.assertEqual(analyze_code_diff('diff'), 'summary')
        ranks = rank_candidate_commits('alert', [{'commit_id':'abc','ai_insight':'summary','semantic_score':0.8}], 'rules', [{'commit_id':'abc','graph_score':0.8,'feedback_score':0.5}])
        self.assertEqual(ranks[0]['final_score'], round(0.9 * 0.60 + 0.8 * 0.25 + 0.5 * 0.15, 2))
        self.assertEqual(generate_predictive_test_plan('J-1','task','desc', [], 'rules'), 'blueprint')
        self.assertTrue(verify_pr_against_blueprint('diff','blueprint')['is_compliant'])
        self.assertEqual(post.call_count, 6)


if __name__ == '__main__':
    if '--live' in sys.argv:
        print(generate_text('Reply with exactly: BLASTTRACE LLM OK'))
    else:
        unittest.main()

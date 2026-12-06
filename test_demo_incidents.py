"""Unit tests for fixture replay. No database, paid service or credentials needed."""
import ast
from pathlib import Path
import unittest
from uuid import uuid4
from demo_incidents import SCENARIOS, build_replay

ROOT = Path(__file__).resolve().parent

class DemoReplayTests(unittest.TestCase):
    def test_payloads_match_original_scripts(self):
        for key, entry in SCENARIOS.items():
            tree = ast.parse((ROOT / entry['fixture']).read_text(encoding='utf-8'))
            original = next(ast.literal_eval(node.value) for node in tree.body
                            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
                            and any(isinstance(k, ast.Constant) and k.value == 'alert_type' for k in node.value.keys))
            original.pop('trace_id', None)
            values, source = build_replay(key, str(uuid4()))
            self.assertEqual(source, entry['fixture'])
            self.assertTrue(values.pop('trace_id').startswith('demo-' + key + '-'))
            self.assertEqual(values, original)

    def test_unique_ids_and_unchanged_input(self):
        a, _ = build_replay('product_explorer', str(uuid4()))
        b, _ = build_replay('product_explorer', str(uuid4()))
        self.assertNotEqual(a['trace_id'], b['trace_id'])
        a.pop('trace_id'); b.pop('trace_id')
        self.assertEqual(a, b)
        self.assertNotIn('trace_id', SCENARIOS['product_explorer']['payload'])

    def test_reject_unknown_fixture_and_invalid_id(self):
        with self.assertRaises(KeyError):
            build_replay('arbitrary_payload', str(uuid4()))
        with self.assertRaises(ValueError):
            build_replay('incident_1', 'not-a-uuid')
        with self.assertRaises(ValueError):
            build_replay('incident_2', '00000000-0000-0000-0000-000000000000')

if __name__ == '__main__':
    unittest.main()

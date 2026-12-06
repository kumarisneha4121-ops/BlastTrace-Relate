"""Run with: python -m unittest test_triage_store -v

These checks only write temporary directories; no graph, API keys or live data
are needed.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import warnings


class TriageStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.launch_a = self.root / "launch-a"
        self.launch_b = self.root / "launch-b"
        self.launch_a.mkdir()
        self.launch_b.mkdir()
        self.source = self.project / "triage_store.py"
        shutil.copyfile(Path(__file__).resolve().parents[1] / "triage_store.py", self.source)
        self.original_cwd = Path.cwd()
        self.env = patch.dict(os.environ, {"BLASTTRACE_TRIAGE_STORE": ""})
        self.env.start()

    def tearDown(self):
        os.chdir(self.original_cwd)
        self.env.stop()
        self.temp.cleanup()

    def load_store(self, cwd):
        os.chdir(cwd)
        spec = importlib.util.spec_from_file_location("isolated_triage_store", self.source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def record(alert_id="incident-a"):
        return {
            "alert_id": alert_id,
            "service": "example-api",
            "status": "awaiting_validation",
            "candidates": [{"commit_id": "change-a", "final_score": 0.72}],
            "feedback": None,
        }

    def test_restart_from_another_directory_keeps_saved_rca(self):
        store = self.load_store(self.launch_a)
        record = self.record()
        store.save_triage(record)
        self.assertTrue((self.project / "triage_store.json").exists())
        self.assertFalse((self.launch_a / "triage_store.json").exists())
        restarted = self.load_store(self.launch_b)
        self.assertEqual(restarted.get_triage(record["alert_id"]), record)

    def test_valid_legacy_store_is_copied_and_original_preserved(self):
        record = self.record()
        legacy = self.launch_a / "triage_store.json"
        original = json.dumps({record["alert_id"]: record}, indent=2)
        legacy.write_text(original, encoding="utf-8")
        store = self.load_store(self.launch_a)
        self.assertEqual(store.get_triage(record["alert_id"]), record)
        self.assertEqual(legacy.read_text(encoding="utf-8"), original)
        self.assertTrue((self.project / "triage_store.json").exists())
        self.assertEqual(self.load_store(self.launch_b).get_triage(record["alert_id"]), record)

    def test_existing_project_store_is_never_replaced_or_merged(self):
        stable = self.record("stable-incident")
        legacy = self.record("legacy-incident")
        target = self.project / "triage_store.json"
        target.write_text(json.dumps({stable["alert_id"]: stable}), encoding="utf-8")
        (self.launch_a / "triage_store.json").write_text(
            json.dumps({legacy["alert_id"]: legacy}), encoding="utf-8"
        )
        original = target.read_bytes()
        store = self.load_store(self.launch_a)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self.assertEqual(store.list_triage(), [stable])
        self.assertEqual(len(caught), 1)
        self.assertIn("not merged", str(caught[0].message))
        self.assertEqual(target.read_bytes(), original)
        self.assertIsNone(store.get_triage(legacy["alert_id"]))

    def test_corrupt_legacy_or_selected_store_surfaces_error(self):
        legacy = self.launch_a / "triage_store.json"
        legacy.write_text("{broken", encoding="utf-8")
        store = self.load_store(self.launch_a)
        with self.assertRaises(json.JSONDecodeError):
            store.list_triage()
        self.assertFalse((self.project / "triage_store.json").exists())
        self.assertEqual(legacy.read_text(encoding="utf-8"), "{broken")
        legacy.unlink()
        target = self.project / "triage_store.json"
        target.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Invalid triage store format"):
            store.save_triage(self.record())
        self.assertEqual(target.read_text(encoding="utf-8"), "[]")

    def test_configured_path_is_explicit_and_stable(self):
        os.environ["BLASTTRACE_TRIAGE_STORE"] = "custom/results.json"
        store = self.load_store(self.launch_a)
        store.save_triage(self.record())
        expected = self.project / "custom" / "results.json"
        self.assertEqual(Path(store.STORE_FILE), expected)
        self.assertTrue(expected.exists())
        self.assertEqual(self.load_store(self.launch_b).list_triage(), [self.record()])
        self.assertFalse((self.project / "triage_store.json").exists())

    def test_atomic_write_failure_keeps_previous_result_and_feedback_contract(self):
        store = self.load_store(self.launch_a)
        record = self.record()
        store.save_triage(record)
        target = Path(store.STORE_FILE)
        original = target.read_bytes()
        before_files = set(self.project.iterdir())
        with patch.object(store.os, "replace", side_effect=OSError("write blocked")):
            with self.assertRaisesRegex(OSError, "write blocked"):
                store.save_triage(self.record("new-incident"))
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(set(self.project.iterdir()), before_files)
        feedback = {"correct_commit_id": "change-a", "incorrect_commit_ids": []}
        self.assertTrue(store.record_feedback(record["alert_id"], feedback))
        saved = store.get_triage(record["alert_id"])
        self.assertEqual(saved["candidates"], record["candidates"])
        self.assertEqual(saved["feedback"], feedback)
        self.assertEqual(saved["status"], "validated")
        self.assertFalse(store.record_feedback("missing", feedback))

    def test_reset_does_not_restore_old_legacy_results_after_restart(self):
        record = self.record()
        legacy = self.launch_a / "triage_store.json"
        legacy.write_text(json.dumps({record["alert_id"]: record}), encoding="utf-8")
        store = self.load_store(self.launch_a)
        self.assertEqual(len(store.list_triage()), 1)
        store.reset_triage_store()
        self.assertEqual(store.list_triage(), [])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            self.assertEqual(self.load_store(self.launch_a).list_triage(), [])
        self.assertTrue(legacy.exists())

    def test_store_file_override_remains_compatible(self):
        store = self.load_store(self.launch_a)
        store.STORE_FILE = self.root / "isolated.json"
        store.save_triage(self.record())
        self.assertEqual(store.list_triage(), [self.record()])
        self.assertFalse((self.project / "triage_store.json").exists())

    def test_investigation_save_atomically_preserves_engineer_validation(self):
        store = self.load_store(self.launch_a)
        original = self.record()
        store.save_triage(original)
        feedback = {"correct_commit_id": "change-a", "incorrect_commit_ids": []}
        store.record_feedback(original["alert_id"], feedback)
        validated = store.get_triage(original["alert_id"])
        replacement = self.record()
        replacement["candidates"] = [{"commit_id": "change-b", "final_score": 0.91}]
        retained = store.save_triage(replacement, preserve_validated=True)
        self.assertEqual(retained, validated)
        self.assertEqual(store.get_triage(original["alert_id"]), validated)
        # Existing explicit callers retain the old replacement contract.
        self.assertEqual(store.save_triage(replacement), replacement)


if __name__ == "__main__":
    unittest.main()

import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from studio import db, engine, settings, server


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.patches = [patch.object(module, "HOME", self.home) for module in (db, settings, engine, server)]
        for p in self.patches:
            p.start()
        db.migrate()
        self.job = db.create_job("test")
        db.save(self.job, "news-editor", "topics", {"candidates": [{"id": "test/project", "url": "https://example.com"}]})

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def gate(self):
        db.phase(self.job, "DISCOVERING", "WAITING_TOPIC_APPROVAL")

    def test_migrations_are_idempotent(self):
        db.migrate(); db.migrate()
        with db.connect() as c:
            self.assertEqual(c.execute("SELECT MAX(version) FROM schema_version").fetchone()[0], 2)
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_waiting_gate_cannot_execute_models(self):
        self.gate()
        with patch.object(engine, "task") as task:
            result = engine.advance(self.job)
            task.assert_not_called()
        self.assertTrue(result["blocked_by_approval"])

    def test_employee_cannot_approve(self):
        self.gate()
        with self.assertRaises(PermissionError):
            db.approve(self.job, "approve", 1, selected="test/project", actor="news-manager")

    def test_stale_approval_rejected(self):
        self.gate()
        with self.assertRaises(ValueError):
            db.approve(self.job, "approve", 0, selected="test/project")

    def test_topic_selection_must_exist(self):
        self.gate()
        with self.assertRaises(ValueError):
            db.approve(self.job, "approve", 1, selected="invented/project")

    def test_topic_approval_proceeds(self):
        self.gate(); db.approve(self.job, "approve", 1, selected="test/project")
        self.assertEqual(db.get_job(self.job)["phase"], "INVESTIGATING")
        self.assertEqual(len(db.snapshot()["approvals"]), 1)

    def test_reject_creates_correct_rework_phase(self):
        self.gate(); db.approve(self.job, "reject", 1, note="换新闻")
        self.assertEqual(db.get_job(self.job)["phase"], "DISCOVERING")

    def test_reject_does_not_reuse_stale_script(self):
        db.phase(self.job, "DISCOVERING", "WAITING_SCRIPT_APPROVAL")
        with db.connect() as c:
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)", ("old", self.job, "news-writer", "script_initial", "issue", "heartbeat", "succeeded", db.now()))
        db.approve(self.job, "reject", 1, note="重新写开场")
        with db.connect() as c:
            self.assertIsNone(c.execute("SELECT id FROM runs WHERE job=? AND stage='script_initial'", (self.job,)).fetchone())
            self.assertEqual(c.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1)

    def test_paused_job_returns_to_original_approval_gate(self):
        self.gate(); db.approve(self.job, "pause", 1)
        db.resume_paused(self.job)
        with patch.object(engine, "task") as task:
            result = engine.advance(self.job)
            task.assert_not_called()
        self.assertTrue(result["blocked_by_approval"])

    def test_budget_reservation_is_atomic_under_concurrency(self):
        import concurrent.futures
        config = {"max_daily_model_calls": 1, "max_calls_per_job": 2}
        def reserve(name):
            try:
                db.reserve_call(self.job, name, "test", config)
                return True
            except RuntimeError:
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, ["news-researcher", "news-community"]))
        self.assertEqual(sum(results), 1)
        self.assertEqual(db.get_job(self.job)["model_calls"], 1)

    def test_synthetic_operations_cannot_enter_production_job(self):
        production = db.create_job("production")
        with self.assertRaises(PermissionError):
            engine.operations_test(production)

    def test_duplicate_approval_cannot_replay(self):
        self.gate(); db.approve(self.job, "approve", 1, selected="test/project")
        with self.assertRaises(ValueError):
            db.approve(self.job, "approve", 1, selected="test/project")

    def test_publish_without_video_approval_denied(self):
        with self.assertRaises(PermissionError):
            db.publish_check(self.job)

    def test_publish_requires_current_revision(self):
        db.phase(self.job, "DISCOVERING", "WAITING_VIDEO_APPROVAL")
        db.approve(self.job, "approve", 1)
        self.assertFalse(db.publish_check(self.job)["uploaded"])
        with db.connect() as c:
            c.execute("UPDATE jobs SET revision=revision+1 WHERE id=?", (self.job,))
        with self.assertRaises(PermissionError):
            db.publish_check(self.job)

    def test_database_reopen_preserves_state_and_comments(self):
        self.gate(); db.event(self.job, "news-researcher", "discussion", {"body": "核验来源"})
        db.migrate()
        self.assertEqual(db.get_job(self.job)["phase"], "WAITING_TOPIC_APPROVAL")
        self.assertEqual(db.load(self.job, "topics")["candidates"][0]["id"], "test/project")
        self.assertIn("核验来源", db.snapshot()["events"][0]["body"])

    def test_cross_company_job_denied(self):
        with self.assertRaises(PermissionError):
            db.get_job(self.job, "another-company")

    def test_company_template_id_is_used_and_foreign_creation_denied(self):
        (self.home / "company.json").write_text(json.dumps({"company_id": "second-company"}))
        second = db.create_job("test")
        self.assertEqual(db.get_job(second)["company"], "second-company")
        with self.assertRaises(PermissionError):
            db.create_job("test", "ai-news-studio")
        with self.assertRaises(PermissionError):
            db.get_job(self.job)

    def test_portable_configs_disable_unsafe_defaults(self):
        root = Path(__file__).resolve().parents[1]
        company = json.loads((root / "templates/company.json.example").read_text())
        self.assertFalse(company["paid_api_enabled"])
        self.assertLessEqual(company["concurrency"], 2)
        profile = json.loads((root / "templates/hermes-profile.json.example").read_text())
        self.assertEqual(profile["toolsets"], ["news"])
        self.assertFalse(profile["memory"]["user_profile_enabled"])
        adapter = json.loads((root / "templates/paperclip-hermes.json.example").read_text())
        self.assertFalse(adapter["runtimeConfig"]["heartbeat"]["enabled"])
        self.assertFalse(adapter["gateway_alternative"]["enabled"])

    def test_path_traversal_denied(self):
        with self.assertRaises(PermissionError):
            settings.safe_path("../../../private.txt")

    def test_symlink_escape_denied(self):
        root = self.home / "data" / "artifacts"
        (root / "escape").symlink_to(self.home, target_is_directory=True)
        with self.assertRaises(PermissionError):
            settings.safe_path("escape/company.json")

    def test_modified_artifact_detected(self):
        a = db.snapshot()["artifacts"][0]
        settings.safe_path(a["path"]).write_text("{}")
        with self.assertRaises(ValueError):
            db.load(self.job, "topics")

    def test_model_success_without_artifact_not_done(self):
        with db.connect() as c:
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)", ("r1", self.job, "news-editor", "missing", "i1", "h1", "running", db.now()))
        with patch.object(engine.paperclip, "api", return_value={"status": "succeeded"}):
            engine.recover()
        self.assertEqual(db.snapshot()["runs"][0]["status"], "failed")

    def test_recovery_does_not_repeat_model(self):
        with db.connect() as c:
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)", ("r1", self.job, "news-editor", "topics", "i1", "h1", "running", db.now()))
        with patch.object(engine.paperclip, "api", return_value={"status": "succeeded"}) as api:
            engine.recover()
            self.assertFalse(any(call.args[0] == "POST" for call in api.call_args_list))
        self.assertEqual(db.snapshot()["runs"][0]["status"], "succeeded")

    def test_employee_capability_expiry(self):
        with db.connect() as c:
            c.execute("INSERT INTO capabilities VALUES(?,?,?,?,?)", (hashlib.sha256(b"token").hexdigest(), self.job, "news-editor", "r1", time.time() - 1))
        with self.assertRaises(PermissionError):
            server.employee_tool("token", {"tool": "news_context"})

    def test_employee_tool_cannot_approve_or_publish(self):
        with db.connect() as c:
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)", ("r1", self.job, "news-editor", "topics", "i1", "h1", "running", db.now()))
            c.execute("INSERT INTO capabilities VALUES(?,?,?,?,?)", (hashlib.sha256(b"token").hexdigest(), self.job, "news-editor", "r1", time.time() + 60))
        for tool in ["approve", "publish", "read_file", "news_investigate"]:
            with self.assertRaises(PermissionError):
                server.employee_tool("token", {"tool": tool})


if __name__ == "__main__":
    unittest.main()

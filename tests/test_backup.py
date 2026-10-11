import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from studio import backup, db, settings


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name) / "company"
        self.home.mkdir()
        self.patches = [patch.object(m, "HOME", self.home) for m in (db, settings, backup)]
        for p in self.patches:
            p.start()
        (self.home / "runtime").mkdir()
        agents = {name: "fixture-" + name for name in backup.ROLES}
        (self.home / "company.json").write_text(json.dumps({"agents": agents, "paperclip_company_id": "test-company", "paperclip_port": 1, "hermes_executable": "NOT_PORTABLE", "daily_discovery_enabled": True}))
        for name in agents:
            root = self.home / "hermes" / "profiles" / name
            root.mkdir(parents=True)
            (root / "SOUL.md").write_text("测试岗位说明")
            (root / "config.yaml").write_text(json.dumps({"mcp_servers": {"news": {"env": {"NEWS_CAPABILITY": "EXCLUDED_TEST_VALUE"}}}}))
            (root / "auth.json").write_text("EXCLUDED_TEST_CREDENTIAL")
            (root / "sessions").mkdir()
            (root / "sessions" / "history.jsonl").write_text('{"content":"本公司测试会话"}')
        db.migrate()
        self.job = db.create_job("test")
        db.save(self.job, "news-editor", "topics", {"candidates": [{"id": "fixture"}]})
        self.issue = {"id": "old-issue", "title": "测试任务", "description": "测试恢复", "status": "done", "priority": "medium", "assigneeAgentId": agents["news-editor"]}

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def make_backup(self):
        def api(method, path, data=None):
            return [{"body": "明确标记的测试讨论", "createdAt": "test-time"}] if path.endswith("/comments") else [self.issue]
        with patch.object(backup.paperclip, "api", side_effect=api):
            return Path(backup.backup()["file"])

    def test_encrypted_restore_preserves_state_without_credentials(self):
        file = self.make_backup()
        destination = Path(self.temp.name) / "restored"
        result = backup.restore(file, destination)
        self.assertEqual(result["integrity"], "ok")
        self.assertEqual(result["counts"]["jobs"], 1)
        self.assertEqual(result["paperclip_archived_tasks"], 1)
        self.assertFalse(list(destination.rglob("auth.json")))
        self.assertIn("本公司测试会话", (destination / "hermes/profiles/news-editor/sessions/history.jsonl").read_text())
        self.assertFalse(json.loads((destination / "company.json").read_text())["daily_discovery_enabled"])
        self.assertNotIn("EXCLUDED_TEST_VALUE", (destination / "hermes/profiles/news-editor/config.template.json").read_text())
        with self.assertRaises(FileExistsError):
            backup.restore(file, destination)

    def test_modified_ciphertext_rejected_before_creating_destination(self):
        file = self.make_backup()
        raw = bytearray(file.read_bytes()); raw[-1] ^= 1; file.write_bytes(raw)
        destination = Path(self.temp.name) / "tampered"
        with self.assertRaises(InvalidTag):
            backup.restore(file, destination)
        self.assertFalse(destination.exists())

    def test_archive_cannot_escape_restore_directory(self):
        file = self.make_backup()
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            info = tarfile.TarInfo("../escape.txt"); info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
        key = (self.home / "runtime/backup.key").read_bytes(); nonce = b"test-nonce12"
        file.write_bytes(b"NEWS1" + nonce + AESGCM(key).encrypt(nonce, buffer.getvalue(), b"ai-news-studio-backup-v1"))
        with self.assertRaises(PermissionError):
            backup.restore(file, Path(self.temp.name) / "malicious")
        self.assertFalse((Path(self.temp.name) / "escape.txt").exists())

    def test_interrupted_task_import_does_not_duplicate_tasks_or_comments(self):
        record = {"original_id": "old", "title": "测试任务", "description": "", "status": "done", "priority": "medium", "employee": "news-editor", "comments": [{"body": "一", "createdAt": "t1"}, {"body": "二", "createdAt": "t2"}]}
        (self.home / "data/paperclip-archive.json").write_text(json.dumps([record]))
        comments, created, fail = [], [], [True]
        def api(method, path, data=None):
            if method == "POST" and path.endswith("/issues"):
                created.append(data); return {"id": "new"}
            if method == "GET":
                return comments
            if len(comments) == 1 and fail[0]:
                fail[0] = False; raise ConnectionError("模拟中断")
            comments.append(data); return data
        with patch.object(backup.paperclip, "api", side_effect=api):
            with self.assertRaises(ConnectionError):
                backup.import_paperclip_archive()
            backup.import_paperclip_archive(); backup.import_paperclip_archive()
        self.assertEqual(len(created), 1)
        self.assertEqual(len(comments), 2)

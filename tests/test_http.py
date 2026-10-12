"""通过真实HTTP请求验证老板权限和批准继续，所有员工派发均被Mock拦住。"""
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from studio import db, server, settings


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.patches = [patch.object(m, "HOME", self.home) for m in (db, server, settings)]
        for p in self.patches:
            p.start()
        db.migrate()
        (self.home / "runtime").mkdir()
        (self.home / "runtime/owner.token").write_text("offline-owner-fixture")
        self.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port_patch = patch.object(server, "PORT", self.http.server_port)
        self.port_patch.start()
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.job = db.create_job("test")
        db.save(self.job, "news-editor", "topics", {"candidates": [{"id": "fixture"}]})
        db.phase(self.job, "DISCOVERING", "WAITING_TOPIC_APPROVAL")

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        self.port_patch.stop()
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def request(self, path, data=None, headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.http.server_port}{path}", data=None if data is None else json.dumps(data).encode(), headers=headers or {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as r:
            return r.code, json.load(r)

    def test_owner_state_rejects_unauthenticated_request(self):
        self.assertEqual(self.request("/api/state")[0], 403)

    def test_cookie_cannot_approve_from_other_site(self):
        status, _ = self.request("/api/approve", {"job_id": self.job, "decision": "approve", "revision": 1, "selected": "fixture"}, {"Cookie": "news_owner=offline-owner-fixture", "Origin": "https://example.com", "X-News-CSRF": "1"})
        self.assertEqual(status, 403)
        self.assertEqual(db.get_job(self.job)["phase"], "WAITING_TOPIC_APPROVAL")

    def test_approved_job_automatically_launches_next_stage(self):
        with patch.object(server, "launch", return_value={"started": True}) as launch:
            status, _ = self.request("/api/approve", {"job_id": self.job, "decision": "approve", "revision": 1, "selected": "fixture"}, {"Authorization": "Bearer offline-owner-fixture"})
            self.assertEqual(status, 200)
            launch.assert_called_once_with(self.job)
        self.assertEqual(db.get_job(self.job)["phase"], "INVESTIGATING")


class CompanyProcessTests(unittest.TestCase):
    def test_shared_code_path_is_not_process_ownership(self):
        from scripts import manage
        home = Path(tempfile.gettempdir()) / "company-a"
        other = home.with_name("company-b")
        with patch.object(manage, "HOME", home):
            self.assertFalse(manage.process_belongs_to_company(f"python shared-code/studio/server.py NEWS_STUDIO_HOME={other}"))
            self.assertFalse(manage.process_belongs_to_company(f"python NEWS_STUDIO_HOME={home}-copy"))
            self.assertTrue(manage.process_belongs_to_company(f"python NEWS_STUDIO_HOME={home} PATH=fixture"))

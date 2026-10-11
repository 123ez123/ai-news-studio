import concurrent.futures
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import secrets
import threading
import time
from urllib.parse import parse_qs, urlparse

from . import db, engine, paperclip, research
from .settings import HOME, CODE, PORT, PAPERCLIP_PORT, safe_path, read_config

POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2)
ACTIVE = set()
LOCK = threading.Lock()


def drive(job):
    try:
        for _ in range(5):
            result = engine.advance(job)
            if result.get("blocked_by_approval") or result.get("phase", "").startswith("WAITING_"):
                break
    except Exception:
        pass  # 具体异常已持久化在节目和日志里，前端可以看到。
    finally:
        with LOCK:
            ACTIVE.discard(job)


def launch(job):
    db.get_job(job)
    with LOCK:
        if job in ACTIVE:
            return {"already_running": True}
        ACTIVE.add(job)
    with db.connect() as c:
        c.execute("UPDATE jobs SET error=NULL WHERE id=?", (job,))
    POOL.submit(drive, job)
    return {"started": True}


def employee_tool(token, data):
    digest = hashlib.sha256(token.encode()).hexdigest()
    with db.connect() as c:
        cap = c.execute("SELECT * FROM capabilities WHERE token_hash=? AND expires>?", (digest, time.time())).fetchone()
        if cap is None:
            raise PermissionError("员工任务凭证无效或过期")
        run = c.execute("SELECT * FROM runs WHERE id=? AND status='running'", (cap["run_id"],)).fetchone()
    if run is None:
        raise PermissionError("任务未运行")
    job, employee, stage = cap["job"], cap["employee"], run["stage"]
    tool, args = data["tool"], data.get("args", {})
    if tool == "news_context":
        return engine.context(job, stage)
    if tool == "news_discover" and employee == "news-editor":
        return db.save(job, employee, "raw_topics", research.discover())
    if tool == "news_investigate" and employee == "news-researcher":
        return db.save(job, employee, "raw_research", research.investigate(db.get_job(job)["selected"]))
    if tool == "news_community" and employee == "news-community":
        return db.save(job, employee, "raw_community", research.community(db.get_job(job)["selected"]))
    if tool == "news_comment":
        body = args["body"]
        if not isinstance(body, str) or not 1 <= len(body) <= 3500:
            raise ValueError("讨论内容长度无效")
        with db.connect() as c:
            count = c.execute("SELECT COUNT(*) FROM events WHERE job=? AND employee=? AND type='discussion' AND body LIKE ?",
                              (job, employee, '%"run_id": "' + cap["run_id"] + '"%')).fetchone()[0]
        if count >= 2:
            raise ValueError("本任务最多两条实质讨论")
        db.event(job, employee, "discussion", {"body": body, "run_id": cap["run_id"], "issue_id": run["issue_id"]})
        paperclip.api("POST", f"/issues/{run['issue_id']}/comments", {"body": f"[桥代传 {employee} · 执行 {cap['run_id']}]\n{body}"})
        return {"saved": True, "issue_id": run["issue_id"]}
    if tool == "news_submit":
        value = args["content"]
        if not isinstance(value, dict) or len(json.dumps(value)) > 45000:
            raise ValueError("产物结构或大小无效")
        if stage == "topics":
            raw = db.load(job, "raw_topics")
            by_id = {x["id"]: x for x in raw["candidates"]}
            if len(by_id) < 8:
                raise ValueError("真实候选不足8个，不能完成每日简报")
            proposed = {x["id"]: x for x in value.get("candidates", [])}
            if set(proposed) != set(by_id):
                raise ValueError("必须覆盖真实检索的8个候选；不可编造项目")
            value["candidates"] = [{**x, "summary": proposed[k].get("summary", x["summary"]), "value": proposed[k].get("value", x["value"])} for k, x in by_id.items()]
            value["searched_at"] = raw["searched_at"]
        if stage.startswith("script"):
            segments = value.get("segments", [])
            if not 6 <= len(segments) <= 8 or any(not isinstance(x.get("text"), str) or not x["text"].strip() for x in segments):
                raise ValueError("口播需要6至8段且每段有文本")
        if stage.startswith("qc_") and (type(value.get("passed")) is not bool or not isinstance(value.get("issues"), list)):
            raise ValueError("QC必须明确passed与issues")
        db.save(job, employee, stage, value)
        return {"submitted": True, "job_id": job, "employee": employee, "stage": stage}
    raise PermissionError("工具超出岗位权限")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # 不记录URL查询参数，避免打开后台时的本机登录凭证进入日志。
        print(db.now(), self.command, urlparse(self.path).path, flush=True)

    def send_json(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def trusted_host(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def owner(self):
        wanted = (HOME / "runtime" / "owner.token").read_text().strip()
        auth = self.headers.get("Authorization", "")
        candidate = auth[7:] if auth.startswith("Bearer ") else ""
        if not candidate:
            for cookie in self.headers.get("Cookie", "").split(";"):
                if cookie.strip().startswith("news_owner="):
                    candidate = cookie.strip()[11:]
        if not self.trusted_host() or not candidate or not hmac.compare_digest(candidate, wanted):
            raise PermissionError("请通过‘打开公司’启动文件登录老板后台")
        if self.command == "POST" and not auth:
            origin = self.headers.get("Origin", "")
            if origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}") or self.headers.get("X-News-CSRF") != "1":
                raise PermissionError("拒绝跨站操作")

    def do_GET(self):
        path = urlparse(self.path)
        try:
            if not self.trusted_host():
                raise PermissionError("拒绝非本机主机名")
            if path.path == "/health":
                return self.send_json({"service": "ai-news-studio", "status": "ok"})
            if path.path == "/login":
                token = parse_qs(path.query).get("token", [""])[0]
                if not hmac.compare_digest(token, (HOME / "runtime" / "owner.token").read_text().strip()):
                    raise PermissionError("登录无效")
                self.send_response(303)
                self.send_header("Set-Cookie", f"news_owner={token}; HttpOnly; SameSite=Strict; Path=/")
                self.send_header("Location", "/")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                return
            if path.path == "/":
                raw = (CODE / "web" / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self'; media-src 'self'; connect-src 'self'; frame-ancestors 'none'")
                self.end_headers(); self.wfile.write(raw)
                return
            self.owner()
            if path.path == "/api/state":
                state = db.snapshot()
                state["active"] = list(ACTIVE)
                state["company"] = {"name": "AI 资讯媒体公司", "paperclip_url": f"http://127.0.0.1:{PAPERCLIP_PORT}"}
                try:
                    config = read_config()
                    state["employees"] = paperclip.api("GET", f"/companies/{config['paperclip_company_id']}/agents")
                    # 不向浏览器返回员工适配器配置中的凭证字段。
                    state["employees"] = [{k: a.get(k) for k in ("name", "title", "status", "id")} for a in state["employees"]]
                    state["tasks"] = paperclip.api("GET", f"/companies/{config['paperclip_company_id']}/issues")
                except Exception as e:
                    state["paperclip_error"] = type(e).__name__
                return self.send_json(state)
            if path.path.startswith("/api/artifact/"):
                _, _, _, job, kind = path.path.split("/", 4)
                return self.send_json(db.load(job, kind))
            if path.path.startswith("/files/"):
                p = safe_path(path.path[7:])
                if not p.is_file():
                    raise FileNotFoundError(p.name)
                raw = p.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers(); self.wfile.write(raw)
                return
            self.send_json({"error": "路径不存在"}, 404)
        except PermissionError as e:
            self.send_json({"error": str(e)}, 403)
        except Exception as e:
            self.send_json({"error": str(e)}, 400)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 100000:
                raise ValueError("请求大小无效")
            data = json.loads(self.rfile.read(length))
            path = urlparse(self.path).path
            if not self.trusted_host():
                raise PermissionError("只接受本机请求")
            if path == "/api/employee":
                return self.send_json(employee_tool(self.headers.get("Authorization", "")[7:], data))
            self.owner()
            if path == "/api/jobs":
                ident = db.create_job(data.get("mode", "production"))
                return self.send_json({"job_id": ident, **launch(ident)}, 201)
            job = data["job_id"]
            db.get_job(job)
            if path == "/api/approve":
                db.approve(job, data["decision"], data["revision"], data.get("note", ""), data.get("selected"))
                if data["decision"] in ("approve", "reject"):
                    launch(job)
                return self.send_json(db.get_job(job))
            if path == "/api/advance":
                return self.send_json(launch(job), 202)
            if path == "/api/resume":
                db.resume_paused(job)
                return self.send_json(db.get_job(job))
            if path == "/api/publish-dry-run":
                return self.send_json(db.publish_check(job))
            if path == "/api/operations-test":
                return self.send_json(engine.operations_test(job))
            raise ValueError("接口不存在")
        except PermissionError as e:
            self.send_json({"error": str(e)}, 403)
        except Exception as e:
            self.send_json({"error": str(e)}, 409)


def daily():
    from datetime import datetime
    while True:
        time.sleep(30)
        c = read_config()
        date = datetime.now().date().isoformat()
        marker = HOME / "runtime" / "last-discovery-date"
        if c.get("daily_discovery_enabled") and datetime.now().hour >= c["daily_discovery_hour"] and (not marker.exists() or marker.read_text() != date):
            marker.write_text(date)
            launch(db.create_job("production"))


def main():
    db.migrate()
    engine.recover()
    threading.Thread(target=daily, daemon=True).start()
    print(f"AI 资讯媒体公司: http://127.0.0.1:{PORT} · 审批启用 · 真实上传禁用", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()

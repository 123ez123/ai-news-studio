import contextlib
import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone

from .settings import HOME, safe_path


def now():
    return datetime.now(timezone.utc).isoformat()


@contextlib.contextmanager
def connect():
    HOME.joinpath("data").mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(HOME / "data" / "workflow.db", timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA journal_mode=WAL")
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def migrate():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS schema_version(version INTEGER PRIMARY KEY);
        INSERT OR IGNORE INTO schema_version VALUES(1);
        CREATE TABLE IF NOT EXISTS jobs(
          id TEXT PRIMARY KEY, company TEXT NOT NULL, mode TEXT NOT NULL,
          phase TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
          selected TEXT, created TEXT NOT NULL, updated TEXT NOT NULL,
          model_calls INTEGER NOT NULL DEFAULT 0, error TEXT);
        CREATE TABLE IF NOT EXISTS artifacts(
          id TEXT PRIMARY KEY, job TEXT REFERENCES jobs(id), employee TEXT,
          kind TEXT, path TEXT, sha256 TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY, job TEXT, employee TEXT, type TEXT,
          body TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS approvals(
          id INTEGER PRIMARY KEY, job TEXT, gate TEXT, decision TEXT,
          revision INTEGER, actor TEXT, note TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS runs(
          id TEXT PRIMARY KEY, job TEXT, employee TEXT, stage TEXT,
          issue_id TEXT, heartbeat_id TEXT, status TEXT, created TEXT,
          UNIQUE(job,stage));
        CREATE TABLE IF NOT EXISTS capabilities(
          token_hash TEXT PRIMARY KEY, job TEXT, employee TEXT,
          run_id TEXT, expires REAL);
        CREATE TABLE IF NOT EXISTS model_call_log(
          id TEXT PRIMARY KEY, job TEXT, employee TEXT, stage TEXT, created TEXT);
        """)
        if not c.execute("SELECT 1 FROM schema_version WHERE version=2").fetchone():
            # 老版本已消耗的调度额度也迁入账本，失败尝试不能因任务重建而消失。
            for job in c.execute("SELECT id,model_calls,created FROM jobs").fetchall():
                for index in range(job["model_calls"]):
                    c.execute("INSERT OR IGNORE INTO model_call_log VALUES(?,?,?,?,?)",
                              (f"legacy-{job['id']}-{index}", job["id"], "legacy", "legacy", job["created"]))
            c.execute("INSERT INTO schema_version VALUES(2)")


def reserve_call(job, employee, stage, config):
    """事务内先预留额度，两个并发员工不能同时越过剩余的一次调用预算。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        today = c.execute("SELECT COUNT(*) FROM model_call_log WHERE substr(created,1,10)=substr(?,1,10)", (now(),)).fetchone()[0]
        row = c.execute("SELECT model_calls FROM jobs WHERE id=?", (job,)).fetchone()
        if today >= config["max_daily_model_calls"] or row[0] >= config["max_calls_per_job"]:
            raise RuntimeError("模型调用预算已用完；失败调度也计入上限")
        c.execute("INSERT INTO model_call_log VALUES(?,?,?,?,?)", (uuid.uuid4().hex, job, employee, stage, now()))
        c.execute("UPDATE jobs SET model_calls=model_calls+1 WHERE id=?", (job,))


def resume_paused(job):
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT phase FROM jobs WHERE id=?", (job,)).fetchone()
        approval = c.execute("SELECT gate FROM approvals WHERE job=? AND decision='pause' ORDER BY id DESC LIMIT 1", (job,)).fetchone()
        if row is None or row[0] != "PAUSED" or approval is None:
            raise ValueError("节目不在暂停状态")
        c.execute("UPDATE jobs SET phase=?,revision=revision+1,error=NULL,updated=? WHERE id=?", (approval[0], now(), job))
    event(job, "boss", "resumed", {"phase": approval[0], "approval_required": True})


def event(job, employee, kind, body):
    with connect() as c:
        c.execute("INSERT INTO events(job,employee,type,body,created) VALUES(?,?,?,?,?)",
                  (job, employee, kind, json.dumps(body, ensure_ascii=False), now()))


def current_company():
    path = HOME / "company.json"
    return json.loads(path.read_text()).get("company_id", "ai-news-studio") if path.exists() else "ai-news-studio"


def create_job(mode="production", company=None):
    own_company = current_company()
    if company is not None and company != own_company:
        raise PermissionError("禁止创建其他公司的节目")
    company = own_company
    if mode not in ("production", "test"):
        raise ValueError("未知环境")
    ident = uuid.uuid4().hex[:16]
    with connect() as c:
        c.execute("INSERT INTO jobs(id,company,mode,phase,created,updated) VALUES(?,?,?,?,?,?)",
                  (ident, company, mode, "DISCOVERING", now(), now()))
    event(ident, "boss", "created", {"mode": mode})
    return ident


def get_job(job, company=None):
    own_company = current_company()
    if company is not None and company != own_company:
        raise PermissionError("禁止访问其他公司的节目")
    company = own_company
    with connect() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=? AND company=?", (job, company)).fetchone()
    if row is None:
        raise PermissionError("公司内无此节目")
    return dict(row)


def phase(job, expected, target):
    """只允许从预期阶段前进，重试和并行请求不能跳过审批。"""
    with connect() as c:
        result = c.execute("UPDATE jobs SET phase=?,revision=revision+1,updated=?,error=NULL WHERE id=? AND phase=?",
                           (target, now(), job, expected))
        if result.rowcount != 1:
            raise ValueError("阶段不匹配；请刷新后重试")
    event(job, "system", "phase", {"from": expected, "to": target})


GATES = {
    "WAITING_TOPIC_APPROVAL": ("INVESTIGATING", "DISCOVERING"),
    "WAITING_SCRIPT_APPROVAL": ("MATERIALS", "WRITING"),
    "WAITING_VIDEO_APPROVAL": ("PUBLISH_READY", "MATERIALS"),
}


def approve(job, decision, revision, note="", selected=None, actor="boss"):
    if actor != "boss":
        raise PermissionError("只有老板可以审批")
    if decision not in ("approve", "reject", "pause"):
        raise ValueError("审批决定无效")
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
        if row is None or row["revision"] != revision or row["phase"] not in GATES:
            raise ValueError("审批已过期或节目不在待审批阶段")
        if row["phase"] == "WAITING_TOPIC_APPROVAL" and decision == "approve" and not selected:
            raise ValueError("需要选择候选题")
        if selected:
            candidates = load(job, "topics")["candidates"]
            if not any(x["id"] == selected for x in candidates):
                raise ValueError("候选题不存在")
        target = "PAUSED" if decision == "pause" else GATES[row["phase"]][0 if decision == "approve" else 1]
        if decision == "reject":
            # 退回必须使后续执行缓存失效；历史运行改名保留，不删除证据或旧稿。
            invalidate = list(__import__("studio.engine", fromlist=["PROMPTS"]).PROMPTS)
            if row["phase"] == "WAITING_SCRIPT_APPROVAL":
                invalidate = [x for x in invalidate if x not in ("topics", "manager_handoff", "research", "community", "research_reply")]
            elif row["phase"] == "WAITING_VIDEO_APPROVAL":
                invalidate = ["materials", "edit_plan", "qc_video", "analytics", "next_topics"]
            placeholders = ",".join("?" for _ in invalidate)
            c.execute(f"UPDATE runs SET stage=stage||? WHERE job=? AND stage IN ({placeholders})",
                      ("_archived_" + str(revision), job, *invalidate))
        c.execute("INSERT INTO approvals(job,gate,decision,revision,actor,note,created) VALUES(?,?,?,?,?,?,?)",
                  (job, row["phase"], decision, revision, actor, note, now()))
        c.execute("UPDATE jobs SET phase=?,revision=revision+1,selected=COALESCE(?,selected),updated=? WHERE id=?",
                  (target, selected, now(), job))
    event(job, actor, "approval", {"decision": decision, "gate": row["phase"], "note": note})


def save(job, employee, kind, content):
    get_job(job)
    if not kind.replace("_", "").isalnum():
        raise ValueError("产物名非法")
    ident = uuid.uuid4().hex
    relative = f"{job}/{kind}-{ident[:8]}.json"
    p = safe_path(relative)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(content, ensure_ascii=False, indent=2))
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    with connect() as c:
        c.execute("INSERT INTO artifacts VALUES(?,?,?,?,?,?,?)", (ident, job, employee, kind, relative, digest, now()))
    event(job, employee, "artifact", {"kind": kind, "path": relative, "sha256": digest})
    return content


def load(job, kind):
    get_job(job)
    with connect() as c:
        a = c.execute("SELECT * FROM artifacts WHERE job=? AND kind=? ORDER BY rowid DESC LIMIT 1", (job, kind)).fetchone()
    if not a:
        raise FileNotFoundError(kind)
    p = safe_path(a["path"])
    if hashlib.sha256(p.read_bytes()).hexdigest() != a["sha256"]:
        raise ValueError("产物哈希不匹配")
    return json.loads(p.read_text())


def publish_check(job):
    row = get_job(job)
    with connect() as c:
        approved = c.execute("SELECT 1 FROM approvals WHERE job=? AND gate='WAITING_VIDEO_APPROVAL' AND decision='approve' AND revision=?",
                             (job, row["revision"] - 1)).fetchone()
    if row["phase"] != "PUBLISH_READY" or not approved:
        raise PermissionError("未经老板批准成片，禁止发布")
    return {"dry_run": True, "uploaded": False, "reason": "V1未配置YouTube OAuth，真实上传保持禁用"}


def snapshot():
    with connect() as c:
        return {k: [dict(x) for x in c.execute(f"SELECT * FROM {k} ORDER BY rowid DESC")] for k in ("jobs", "events", "artifacts", "approvals", "runs")}

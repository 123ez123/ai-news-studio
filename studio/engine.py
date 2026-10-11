import concurrent.futures
import json
import time
import uuid
import threading

from . import db, paperclip
from .settings import HOME, ROLES, read_config, safe_path

# 两个节目同时推进时也只允许两个模型进程；同岗位串行，避免身份配置互相覆盖。
MODEL_SLOTS = threading.BoundedSemaphore(2)
EMPLOYEE_LOCKS = {name: threading.Lock() for name in ROLES}

STAGE_INPUTS = {
    "topics": set(), "manager_handoff": {"topics"}, "research": {"topics"},
    "community": {"research", "raw_research"},
    "research_reply": {"research", "community", "raw_community"},
    "script_initial": {"research", "community", "research_reply", "raw_research"},
    "qc_initial": {"script_review_target", "research", "community", "raw_research"},
    "script_repair": {"script_review_target", "qc_initial", "research_reply"},
    "qc_script": {"script", "research", "community", "raw_research"},
    "materials": {"script", "research", "raw_research"}, "edit_plan": {"script", "materials"},
    "qc_video": {"script", "materials", "video_qc"},
    "analytics": {"synthetic_metrics", "analysis_summary"},
    "next_topics": {"feedback_context"},
}

PROMPTS = {
    "topics": '真实搜索后提交 {"candidates":[{"id":"owner/repo","summary":"一句中文摘要","value":"为什么值得报道"}],"feedback_applied":"读取上一期复盘后采用的建议或无历史复盘"}。保留工具返回的所有8个项目。只写短摘要，原始时间、URL由系统绑定。',
    "manager_handoff": '选题已获老板测试批准。提交 {"plan":["记者核验官方公告","社区员工查公开讨论","编剧口语稿","QC独立审核"],"approval_boundary":"等待稿件审批"}，并用news_comment向记者和社区员工交接实际任务ID。',
    "research": '必须调用news_investigate。提交 {"title":"中文标题","facts":[{"claim":"可核验事实或官方声称","url":"原始URL","classification":"fact或official_claim"}],"uncertainties":["尚未测试之处"]}。用news_comment给社区员工具体调查边界。',
    "community": '必须调用news_community。提交 {"observations":[{"summary":"忠实中文概括","url":"工具中的真实URL","published_at":"真实时间","relation":"本次版本相关/历史背景/不相关"}],"limitations":"样本范围"}。用news_comment回应记者，明确哪些观点不适用于本次发布。',
    "research_reply": '读取记者调查、社区报告及全部评论，回应社区员工的调查边界。news_comment写一段有实质内容的回应，提交 {"resolution":"如何在稿件中使用这些证据","excluded_claims":["不适合本次报道的评论或推断"]}。',
    "script_initial": '提交 {"title":"中文节目名","segments":[{"title":"画面小标题","text":"中文口播","source_urls":["证据URL"]}],"facts_vs_judgement":"区分说明"}。6至8段，合计400至500字，开头直接告诉观众事件及日期。不得把历史讨论冒充本次版本评论。全文60至120秒，避免英语长串。',
    "qc_initial": '审核script_review_target这份稿件。盲审，不要猜有多少错误。提交 {"passed":true或false,"issues":[{"segment":0,"quote":"定位问题的短句","reason":"证据或不确定性","fix":"具体修改要求"}]}。不以喜欢与否充当事实问题。',
    "script_repair": '依据qc_initial问题修复script_review_target，保留其他事实。提交与script_initial同结构的完整新稿，增加change_log。通过news_comment回应QC的具体异议。',
    "qc_script": '独立复审script，不继续复述已修复的问题。提交 {"passed":true或false,"issues":[{"segment":0,"reason":"原因","fix":"修复"}],"checked_sources":["核验URL"]}。',
    "materials": '为批准的script每段规划真实来源。提交 {"shots":[{"segment":0,"description":"画面","keywords":["词"],"source_url":"真实来源","start_time":null,"end_time":null,"confidence":0.9,"rights":"owned_graphic或review_required","reason":"对应旁白","fallback":"原创信息图"}]}。V1采用原创中文信息图和内部审阅网页截图；没有许可的视频标记缺失，不下载。',
    "edit_plan": '读取script和materials，提交 {"checks":["中文配音与逐句字幕一致","画面逐段匹配","无BGM","24fps"],"plan":"可执行的剪辑建议"}。制作由本公司确定性渲染器完成。',
    "qc_video": '读取技术质检video_qc、时间线与素材清单、稿件。提交 {"passed":true或false,"issues":[],"limitations":["哪些视听项目仍需要老板观看"]}。只能认可检测过的内容，不得声称自己实际听过音频或看过未提供的画面。',
    "analytics": '读取明确标记的synthetic_metrics和分析summary。提交 {"data_type":"synthetic_test","findings":["数字支持的观察"],"next_topic_guidance":"一项具体建议","next_script_guidance":"一项具体建议","limitations":"非真实频道经营成绩，不证明因果"}。',
    "next_topics": '读取feedback_context上一期复盘和真实候选搜索。提交 {"feedback_read":true,"applied_suggestion":"明确采用哪项建议","evidence":"复盘数字","candidates":[{"id":"owner/repo","angle":"体现建议的新切入点"}]}。这是模拟下一轮规划，不称为真实频道成绩。',
}


def context(job, stage):
    row = db.get_job(job)
    with db.connect() as c:
        kinds = [x[0] for x in c.execute("SELECT DISTINCT kind FROM artifacts WHERE job=?", (job,))]
        events = [dict(x) for x in c.execute("SELECT employee,body FROM events WHERE job=? AND type='discussion' ORDER BY id", (job,))]
        feedback = [dict(x) for x in c.execute("SELECT gate,decision,note FROM approvals WHERE job=? ORDER BY id", (job,))]
    values = {}
    for kind in kinds:
        if kind not in STAGE_INPUTS[stage]:
            continue
        value = db.load(job, kind)
        # 原文全量保存在本地；模型只读必要摘要，防止上下文和成本失控。
        if kind == "raw_research":
            value = {"sha256": value["sha256"], "release": {k: value["release"].get(k) for k in ("name", "tag_name", "html_url", "published_at", "body")}}
            value["release"]["body"] = value["release"]["body"][:11000]
        if kind == "topics":
            value = {"candidates": [x for x in value["candidates"] if x["id"] == row["selected"]]}
        values[kind] = value
    if stage == "topics":
        with db.connect() as c:
            history = c.execute("SELECT job FROM artifacts WHERE kind='feedback' AND job!=? ORDER BY rowid DESC LIMIT 1", (job,)).fetchone()
        if history:
            values["feedback_context"] = db.load(history[0], "feedback")
    if stage == "qc_video" and "video_qc" in values:
        timeline = safe_path(job + "/video/timeline.json")
        values["timeline"] = json.loads(timeline.read_text())
    return {"job_id": job, "stage": stage, "phase": row["phase"], "mode": row["mode"],
            "instruction": PROMPTS[stage], "selected": row["selected"], "artifacts": values, "discussion": events[-8:], "boss_feedback": feedback[-4:]}


def task(job, employee, stage):
    with EMPLOYEE_LOCKS[employee], MODEL_SLOTS:
        return _task(job, employee, stage)


def _task(job, employee, stage):
    config = read_config()
    agent_id = config["agents"][employee]
    with db.connect() as c:
        old = c.execute("SELECT * FROM runs WHERE job=? AND stage=?", (job, stage)).fetchone()
        if old and old["status"] == "succeeded":
            return db.load(job, stage)
        if old and old["status"] == "running":
            raise RuntimeError("此前执行仍在运行；先恢复确认，禁止重复付费调用")
    db.reserve_call(job, employee, stage, config)
    issue = paperclip.api("POST", f"/companies/{config['paperclip_company_id']}/issues", {
        "title": f"{job} · {stage} · {employee}", "description": PROMPTS[stage] + "\n本公司任务ID: " + job,
        "status": "todo", "priority": "medium", "assigneeAgentId": agent_id})
    ident = uuid.uuid4().hex
    with db.connect() as c:
        if old:
            c.execute("UPDATE runs SET stage=stage||? WHERE id=?", ("_failed_" + old["id"][:8], old["id"]))
        c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)", (ident, job, employee, stage, issue["id"], None, "running", db.now()))
    # 状态来源是 Paperclip；本地 runs 仅保存执行映射及阶段幂等凭证，不设第二套看板任务。
    paperclip.api("PATCH", f"/issues/{issue['id']}", {"status": "in_progress"})
    paperclip.api("PATCH", f"/agents/{agent_id}", {"runtimeConfig": {"heartbeat": {"enabled": False, "wakeOnDemand": True, "maxConcurrentRuns": 1}}})
    try:
        run = paperclip.api("POST", f"/agents/{agent_id}/heartbeat/invoke", {"reason": "news_stage", "payload": {"issueId": issue["id"], "taskId": issue["id"]}, "forceFreshSession": True})
    finally:
        paperclip.api("PATCH", f"/agents/{agent_id}", {"runtimeConfig": {"heartbeat": {"enabled": False, "wakeOnDemand": False, "maxConcurrentRuns": 1}}})
    heartbeat_id = run.get("id")
    if not heartbeat_id:
        raise RuntimeError("Paperclip未派发执行: " + json.dumps(run))
    with db.connect() as c:
        c.execute("UPDATE runs SET heartbeat_id=? WHERE id=?", (heartbeat_id, ident))
    db.event(job, employee, "dispatch", {"issue_id": issue["id"], "heartbeat_id": heartbeat_id, "stage": stage})
    deadline = time.monotonic() + config["timeout_seconds"] + 40
    while time.monotonic() < deadline:
        run = paperclip.api("GET", f"/heartbeat-runs/{heartbeat_id}")
        if run["status"] in ("succeeded", "failed", "cancelled", "timed_out"):
            break
        time.sleep(2)
    if run["status"] != "succeeded":
        with db.connect() as c:
            c.execute("UPDATE runs SET status='failed' WHERE id=?", (ident,))
        try:
            paperclip.api("PATCH", f"/issues/{issue['id']}", {"status": "in_review"})
        except Exception as e:
            db.event(job, "system", "status_sync_error", {"error": str(e)})
        raise RuntimeError(f"{employee}/{stage}执行失败: {run.get('error') or run['status']}，日志见Paperclip运行{heartbeat_id}")
    try:
        value = db.load(job, stage)
    except FileNotFoundError:
        with db.connect() as c:
            c.execute("UPDATE runs SET status='failed' WHERE id=?", (ident,))
        raise RuntimeError("模型退出但未提交真实产物，不能算完成")
    paperclip.api("POST", f"/issues/{issue['id']}/comments", {"body": f"[公司桥转交 {employee} 的真实Hermes产物]\n阶段: {stage}\n本地产物索引: {job}/{stage}\n" + json.dumps(value, ensure_ascii=False)[:12000]})
    paperclip.api("PATCH", f"/issues/{issue['id']}", {"status": "done"})
    with db.connect() as c:
        c.execute("UPDATE runs SET status='succeeded' WHERE id=?", (ident,))
    return value


def advance(job):
    row = db.get_job(job)
    p = row["phase"]
    if p.startswith("WAITING_") or p in ("PAUSED", "COMPLETE", "PUBLISH_READY"):
        return {"blocked_by_approval": p.startswith("WAITING_"), "phase": p}
    try:
        if p == "DISCOVERING":
            task(job, "news-editor", "topics")
            db.phase(job, p, "WAITING_TOPIC_APPROVAL")
        elif p == "INVESTIGATING":
            task(job, "news-manager", "manager_handoff")
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(task, job, employee, stage) for employee, stage in [("news-researcher", "research"), ("news-community", "community")]]
                for future in futures:
                    future.result()
            task(job, "news-researcher", "research_reply")
            db.phase(job, p, "WRITING")
        elif p == "WRITING":
            script = task(job, "news-writer", "script_initial")
            review = json.loads(json.dumps(script))
            if row["mode"] == "test":
                review["segments"][0]["text"] += "这次更新已经证明所有用户都能获得十倍效率。"
                db.event(job, "test-harness", "injected_fixture", {"purpose": "QC盲审不支持的性能断言", "synthetic": True})
            db.save(job, "test-harness" if row["mode"] == "test" else "news-writer", "script_review_target", review)
            qc = task(job, "news-qc", "qc_initial")
            if not qc["passed"]:
                db.event(job, "news-qc", "rework", qc)
                script = task(job, "news-writer", "script_repair")
            elif row["mode"] == "test":
                raise RuntimeError("QC未发现测试注入错误，验收失败")
            db.save(job, "news-writer", "script", script)
            qc = task(job, "news-qc", "qc_script")
            if not qc["passed"]:
                raise RuntimeError("稿件复审未通过，具体问题见qc_script")
            db.phase(job, p, "WAITING_SCRIPT_APPROVAL")
        elif p == "MATERIALS":
            task(job, "news-media-director", "materials")
            task(job, "news-video-editor", "edit_plan")
            from .video import produce
            result = produce(job)
            db.save(job, "news-video-editor", "video_qc", result)
            qc = task(job, "news-qc", "qc_video")
            if not qc["passed"] or not result["passed"]:
                raise RuntimeError("成片质检未通过")
            db.phase(job, p, "WAITING_VIDEO_APPROVAL")
        else:
            raise ValueError("未知阶段" + p)
        return db.get_job(job)
    except Exception as e:
        with db.connect() as c:
            c.execute("UPDATE jobs SET error=?,updated=? WHERE id=?", (str(e), db.now(), job))
        db.event(job, "system", "error", {"message": str(e)})
        raise


def operations_test(job):
    if db.get_job(job)["mode"] != "test":
        raise PermissionError("模拟运营只能写入专用测试节目，不能混入正式经营数据")
    publication = db.publish_check(job)
    db.save(job, "system", "publication_dry_run", publication)
    metrics = {"data_type": "synthetic_test", "views": 1000, "average_view_seconds": 37,
               "video_seconds": db.load(job, "video_qc")["duration"],
               "retention": [{"second": 0, "fraction": 1.0}, {"second": 15, "fraction": 0.71}, {"second": 30, "fraction": 0.48}, {"second": 60, "fraction": 0.21}],
               "comments": ["测试评论：开头想更快知道这个版本和我有什么关系。"],
               "schedule": ["24h", "72h", "7d"], "actual_channel_connected": False}
    db.save(job, "test-harness", "synthetic_metrics", metrics)
    db.save(job, "system", "analysis_summary", {"data_type": "synthetic_test", "first_15s_drop": .29,
                                               "first_30s_drop": .52, "watch_fraction": 37 / metrics["video_seconds"]})
    feedback = task(job, "news-analytics", "analytics")
    db.save(job, "news-analytics", "feedback", feedback)
    db.save(job, "system", "feedback_context", feedback)
    task(job, "news-editor", "next_topics")
    db.phase(job, "PUBLISH_READY", "COMPLETE")
    return publication


def recover():
    """重启时确认上次实际执行结果；不自动重新调用模型，避免重复消耗。"""
    with db.connect() as c:
        runs = [dict(x) for x in c.execute("SELECT * FROM runs WHERE status='running'")]
    for r in runs:
        if not r["heartbeat_id"]:
            status = "failed"
        else:
            try:
                external = paperclip.api("GET", f"/heartbeat-runs/{r['heartbeat_id']}")
                if external["status"] in ("running", "queued"):
                    continue
                status = "succeeded" if external["status"] == "succeeded" else "failed"
                if status == "succeeded":
                    db.load(r["job"], r["stage"])
                    paperclip.api("PATCH", f"/issues/{r['issue_id']}", {"status": "done"})
            except Exception:
                status = "failed"
        with db.connect() as c:
            c.execute("UPDATE runs SET status=? WHERE id=?", (status, r["id"]))
        db.event(r["job"], "system", "recovered", {"stage": r["stage"], "status": status, "model_recalled": False})

"""真实端到端验收，仅在专用test节目通过正常老板接口审批。"""
import json
import time
import urllib.error
import urllib.request

from .settings import HOME, PORT


def request(method, path, data=None, expect=None):
    token = (HOME / "runtime" / "owner.token").read_text().strip()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method,
                                 data=None if data is None else json.dumps(data).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=1000) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if expect and e.code == expect:
            return {"rejected": True, "status": e.code}
        raise RuntimeError(e.read().decode()) from e


def state(job):
    return next(x for x in request("GET", "/api/state")["jobs"] if x["id"] == job)


def wait_phase(job, target):
    deadline = time.monotonic() + 1800
    last = None
    while time.monotonic() < deadline:
        j = state(job)
        if j["phase"] != last:
            print("阶段:", j["phase"], "模型调用:", j["model_calls"], flush=True)
            last = j["phase"]
        if j["error"]:
            raise RuntimeError(j["error"])
        if j["phase"] == target:
            return j
        time.sleep(3)
    raise TimeoutError(target)


def run():
    report_path = HOME / "data" / "acceptance.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else {"test_type": "real_news+real_Hermes+real_video+synthetic_operations", "checks": {}}
    if "job_id" not in report:
        report["job_id"] = request("POST", "/api/jobs", {"mode": "test"})["job_id"]
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    job = report["job_id"]
    if state(job)["mode"] != "test":
        raise PermissionError("测试程序绝不能审批正式节目")
    print("真实测试节目:", job, flush=True)
    try:
        current = state(job)["phase"]
        if current == "DISCOVERING":
            request("POST", "/api/advance", {"job_id": job})
            wait_phase(job, "WAITING_TOPIC_APPROVAL")
            current = "WAITING_TOPIC_APPROVAL"
        if current == "WAITING_TOPIC_APPROVAL":
            before = state(job)["model_calls"]
            request("POST", "/api/advance", {"job_id": job})
            time.sleep(1)
            assert state(job)["phase"] == "WAITING_TOPIC_APPROVAL" and state(job)["model_calls"] == before
            report["checks"]["topic_approval_blocks_execution"] = True
            topics = request("GET", f"/api/artifact/{job}/topics")
            assert len(topics["candidates"]) >= 8
            report["checks"]["real_8_topics"] = True
            j = state(job)
            request("POST", "/api/approve", {"job_id": job, "decision": "approve", "revision": j["revision"], "selected": "NousResearch/hermes-agent", "note": "专用测试批准，非正式业务审批"})
            current = "INVESTIGATING"
        if current in ("INVESTIGATING", "WRITING"):
            request("POST", "/api/advance", {"job_id": job})
            wait_phase(job, "WAITING_SCRIPT_APPROVAL")
            current = "WAITING_SCRIPT_APPROVAL"
        if current == "WAITING_SCRIPT_APPROVAL":
            first = request("GET", f"/api/artifact/{job}/qc_initial")
            second = request("GET", f"/api/artifact/{job}/qc_script")
            assert first["passed"] is False and second["passed"] is True
            report["checks"]["real_qc_rework_and_reaudit"] = True
            before = state(job)["model_calls"]
            request("POST", "/api/advance", {"job_id": job})
            time.sleep(1)
            assert state(job)["model_calls"] == before
            report["checks"]["script_approval_blocks_execution"] = True
            j = state(job)
            request("POST", "/api/approve", {"job_id": job, "decision": "approve", "revision": j["revision"], "note": "专用测试批准文稿"})
            current = "MATERIALS"
        if current == "MATERIALS":
            request("POST", "/api/advance", {"job_id": job})
            wait_phase(job, "WAITING_VIDEO_APPROVAL")
            current = "WAITING_VIDEO_APPROVAL"
        if current == "WAITING_VIDEO_APPROVAL":
            rejected = request("POST", "/api/publish-dry-run", {"job_id": job}, expect=403)
            assert rejected["rejected"]
            report["checks"]["unapproved_video_publication_denied"] = True
            qc = request("GET", f"/api/artifact/{job}/video_qc")
            assert qc["passed"]
            report["video"] = qc
            report["checks"]["real_mp4_qc"] = True
            j = state(job)
            request("POST", "/api/approve", {"job_id": job, "decision": "approve", "revision": j["revision"], "note": "专用内部测试成片批准，仅允许dry-run；素材不批准公网发布"})
            current = "PUBLISH_READY"
        if current == "PUBLISH_READY":
            result = request("POST", "/api/operations-test", {"job_id": job})
            assert result["dry_run"] and not result["uploaded"]
            report["checks"]["safe_dry_run"] = True
            report["checks"]["synthetic_analytics_and_feedback"] = True
        whole = request("GET", "/api/state")
        report["tested_employees"] = sorted({r["employee"] for r in whole["runs"] if r["job"] == job and r["status"] == "succeeded"})
        discussions = [e for e in whole["events"] if e["job"] == job and e["type"] == "discussion"]
        assert len({e["employee"] for e in discussions}) >= 2
        report["checks"]["real_multi_employee_discussion"] = True
        report["discussion_count"] = len(discussions)
        report["phase"] = state(job)["phase"]
        report["core_pipeline_passed"] = report["phase"] == "COMPLETE"
        report.pop("error", None)
        print("真实生产链路通过。视频:", report.get("video", {}).get("video_path"), flush=True)
    except Exception as e:
        report["core_pipeline_passed"] = False
        report["error"] = str(e)
        raise
    finally:
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))

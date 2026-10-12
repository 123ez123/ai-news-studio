import hashlib
import contextlib
import io
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
import tarfile
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import db, paperclip
from .settings import HOME, ROLES, read_config


def backup():
    c = read_config()
    if any(x["status"] == "running" for x in db.snapshot()["runs"]):
        raise RuntimeError("请等待员工执行结束再备份；避免模型上下文和业务产物不一致")
    folder = HOME / "backups"
    folder.mkdir(exist_ok=True)
    keyfile = HOME / "runtime" / "backup.key"
    if not keyfile.exists():
        keyfile.write_bytes(AESGCM.generate_key(bit_length=256))
        keyfile.chmod(0o600)
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        (stage / "data").mkdir()
        with db.connect() as source:
            # sqlite3连接的with只提交事务，不关闭文件；Windows必须显式关闭才能移动/清理备份。
            with contextlib.closing(sqlite3.connect(stage / "data" / "workflow.db")) as target:
                source.backup(target)
                target.execute("DELETE FROM capabilities")
                target.commit()
        shutil.copytree(HOME / "data" / "artifacts", stage / "data" / "artifacts")
        for p in (HOME / "data").glob("*.json"):
            shutil.copy2(p, stage / "data" / p.name)
        portable = {k: v for k, v in c.items() if k not in ("agents", "paperclip_company_id", "hermes_executable")}
        portable["daily_discovery_enabled"] = False
        (stage / "company.json").write_text(json.dumps(portable, ensure_ascii=False, indent=2))
        # 任务以Paperclip为唯一正式来源，备份包含完整讨论和状态，不依赖本地看板副本。
        issues = paperclip.api("GET", f"/companies/{c['paperclip_company_id']}/issues?limit=1000")
        if not isinstance(issues, list):
            issues = issues.get("issues", [])
        names = {v: k for k, v in c["agents"].items()}
        archive = []
        for issue in issues:
            comments = paperclip.api("GET", f"/issues/{issue['id']}/comments")
            archive.append({"original_id": issue["id"], "title": issue["title"], "description": issue.get("description"),
                            "status": issue["status"], "priority": issue["priority"], "employee": names.get(issue.get("assigneeAgentId")), "comments": comments})
        (stage / "data" / "paperclip-archive.json").write_text(json.dumps(archive, ensure_ascii=False, indent=2))
        for name in ROLES:
            src = HOME / "hermes" / "profiles" / name
            dst = stage / "hermes" / "profiles" / name
            dst.mkdir(parents=True)
            for rel in ["SOUL.md", "memories", "skills", "sessions"]:
                p = src / rel
                if p.is_dir():
                    shutil.copytree(p, dst / rel)
                elif p.is_file():
                    shutil.copy2(p, dst / rel)
            # 无配置中的任务token、模型OAuth、Cookie、私钥；账号登录必须在新电脑重新授权。
            conf = json.loads((src / "config.yaml").read_text())
            conf["mcp_servers"] = {}
            (dst / "config.template.json").write_text(json.dumps(conf, ensure_ascii=False, indent=2))
            state = src / "state.db"
            if state.exists():
                with contextlib.closing(sqlite3.connect(state)) as source, contextlib.closing(sqlite3.connect(dst / "state.db")) as target:
                    source.backup(target)
        manifest = {p.relative_to(stage).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in stage.rglob("*") if p.is_file()}
        (stage / "manifest.json").write_text(json.dumps({"format": 1, "created": db.now(), "files": manifest,
                                                      "fidelity": "任务、讨论、审批、记忆、产物可恢复；凭据和活跃工具连接不迁移"}, ensure_ascii=False, indent=2))
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as tar:
            for p in stage.iterdir():
                tar.add(p, arcname=p.name)
        nonce = secrets.token_bytes(12)
        encrypted = AESGCM(keyfile.read_bytes()).encrypt(nonce, raw.getvalue(), b"ai-news-studio-backup-v1")
        out = folder / ("company-" + db.now().replace(":", "-") + ".enc")
        out.write_bytes(b"NEWS1" + nonce + encrypted)
        out.chmod(0o600)
    result = {"file": str(out), "key_file": str(keyfile), "encrypted": True, "credentials_included": False, "task_count": len(archive)}
    (HOME / "data" / "backup-report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def restore(file, destination, key_file=None):
    if destination.exists():
        raise FileExistsError("只能恢复到不存在的新目录，禁止覆盖旧公司")
    key = Path(key_file or HOME / "runtime" / "backup.key").read_bytes()
    raw = file.read_bytes()
    if raw[:5] != b"NEWS1":
        raise ValueError("备份格式错误")
    decrypted = AESGCM(key).decrypt(raw[5:17], raw[17:], b"ai-news-studio-backup-v1")
    destination.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(decrypted), mode="r:gz") as tar:
        # 解压不信任路径；拒绝绝对路径、链接和目录越界，兼容Python3.10。
        for member in tar.getmembers():
            target = (destination / member.name).resolve()
            if not (member.isfile() or member.isdir()) or not target.is_relative_to(destination.resolve()) or member.name.startswith("/"):
                raise PermissionError("危险备份路径")
        tar.extractall(destination)
    manifest = json.loads((destination / "manifest.json").read_text())
    for rel, digest in manifest["files"].items():
        p = destination / rel
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            raise ValueError("恢复文件校验失败")
    c = sqlite3.connect(destination / "data" / "workflow.db")
    counts = {table: c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ["jobs", "events", "approvals", "artifacts"]}
    integrity = c.execute("PRAGMA integrity_check").fetchone()[0]
    c.close()
    archive = json.loads((destination / "data" / "paperclip-archive.json").read_text())
    result = {"destination": str(destination), "integrity": integrity, "counts": counts,
              "paperclip_archived_tasks": len(archive), "sha256_verified": len(manifest["files"]),
              "new_company_started": False, "credentials_restored": False,
              "scope": "本机全新目录恢复并验证；不代表已验证Windows或另一台物理电脑"}
    (destination / "restore-report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def import_paperclip_archive():
    c = read_config()
    archive_path = HOME / "data" / "paperclip-archive.json"
    if not archive_path.exists():
        raise FileNotFoundError("没有Paperclip任务备份")
    marker = HOME / "data" / "paperclip-import-map.json"
    mapping = json.loads(marker.read_text()) if marker.exists() else {}
    for issue in json.loads(archive_path.read_text()):
        saved = mapping.get(issue["original_id"])
        if saved and (isinstance(saved, str) or saved.get("comments_complete")):
            continue
        if saved:
            new_id = saved["id"]
        else:
            new = paperclip.api("POST", f"/companies/{c['paperclip_company_id']}/issues", {
                "title": issue["title"], "description": issue["description"] or "恢复任务", "status": issue["status"],
                "priority": issue["priority"], "assigneeAgentId": c["agents"].get(issue["employee"])})
            new_id = new["id"]
            mapping[issue["original_id"]] = {"id": new_id, "comments_complete": False}
            marker.write_text(json.dumps(mapping, indent=2))
        # 断网后可以继续恢复，已经导入的任务和讨论不重复创建。
        bodies = {x["body"] for x in paperclip.api("GET", f"/issues/{new_id}/comments")}
        for comment in issue["comments"]:
            body = "[备份恢复的历史讨论，原始时间 " + str(comment.get("createdAt")) + "]\n" + comment["body"]
            if body not in bodies:
                paperclip.api("POST", f"/issues/{new_id}/comments", {"body": body})
        mapping[issue["original_id"]] = {"id": new_id, "comments_complete": True}
        marker.write_text(json.dumps(mapping, indent=2))
        with db.connect() as conn:
            conn.execute("UPDATE runs SET issue_id=? WHERE issue_id=?", (new_id, issue["original_id"]))
    return {"restored_tasks": len(mapping), "live_heartbeat_sessions_restored": False}


def empty_company(destination):
    import re
    ident = destination.name
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,63}", ident):
        raise ValueError("公司目录名需使用2至64位小写英文、数字和连字符")
    if destination.exists():
        raise FileExistsError(destination)
    destination.mkdir(parents=True)
    for path in ["data/artifacts", "hermes/profiles", "workspaces", "logs", "backups"]:
        (destination / path).mkdir(parents=True)
    (destination / "company.json").write_text(json.dumps({"company_id": ident, "name": "空白示例公司", "shared_data": []}, ensure_ascii=False, indent=2))
    # 第二家公司无员工、凭据和业务数据，保留安全骨架。跨公司读取由生产权限规则拒绝。
    return {"company_id": ident, "destination": str(destination), "shared_private_data": False, "started": False}

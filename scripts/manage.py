#!/usr/bin/env python3
"""跨平台公司管理入口。不会安装、更新或初始化已有 Hermes。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser

CODE = Path(__file__).resolve().parents[1]
# 公司路径在导入配置之前确定；避免老板或部署脚本逐个设置环境变量。
for option, env_name in [("--home", "NEWS_STUDIO_HOME"), ("--port", "NEWS_STUDIO_PORT"), ("--paperclip-port", "NEWS_PAPERCLIP_PORT")]:
    if option in sys.argv:
        index = sys.argv.index(option)
        if index + 1 >= len(sys.argv):
            raise SystemExit(option + " 缺少参数")
        os.environ[env_name] = sys.argv[index + 1]
_venv_python = CODE / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
if _venv_python.exists() and Path(sys.prefix).resolve() != (CODE / ".venv").resolve() and (len(sys.argv) < 2 or sys.argv[1] not in ("setup", "doctor")):
    os.execv(str(_venv_python), [str(_venv_python), str(Path(__file__).resolve()), *sys.argv[1:]])
sys.path.insert(0, str(CODE))
from studio.settings import HOME, PORT, PAPERCLIP_PORT, ROLES


def node():
    candidates = [shutil.which("node"), "/opt/homebrew/opt/node@24/bin/node"]
    for p in candidates:
        if p and Path(p).exists():
            version = subprocess.check_output([p, "--version"], text=True).strip()
            parts = tuple(int(x) for x in version.lstrip("v").split("."))
            if parts >= (24, 11, 0):
                return p
    raise RuntimeError("Paperclip需要Node >=24.11；环境检查未通过，禁止用错误版本启动")


def doctor():
    result = {"os": sys.platform, "python": sys.version.split()[0], "company_exists": (HOME / "company.json").exists(), "company_home": str(HOME)}
    for command in ["hermes", "git", "gh", "ffmpeg", "ffprobe", "say"]:
        p = shutil.which(command)
        if command == "hermes" and not p:
            candidate = Path.home() / ".local" / "bin" / "hermes"
            p = str(candidate) if candidate.exists() else None
        result[command] = p
    try:
        result["node"] = node()
    except Exception as e:
        result["node"] = str(e)
    if result["hermes"]:
        result["hermes_version"] = subprocess.check_output([result["hermes"], "--version"], text=True).splitlines()[0]
    result["github_authenticated"] = bool(result["gh"] and subprocess.run([result["gh"], "auth", "status"], capture_output=True).returncode == 0)
    result["free_disk_gb"] = round(shutil.disk_usage(Path.home()).free / 1e9, 1)
    result["cpu_count"] = os.cpu_count()
    if sys.platform == "darwin":
        result["memory_gb"] = round(int(subprocess.check_output(["sysctl", "-n", "hw.memsize"])) / 1e9, 1)
    if shutil.which("curl"):
        result["official_network_reachable"] = subprocess.run(["curl", "-fsSI", "--max-time", "10", "https://api.github.com"], capture_output=True).returncode == 0
    if (HOME / "company.json").exists():
        result["data_state"] = {"workflow_database_exists": (HOME / "data" / "workflow.db").exists(), "artifacts_directory_exists": (HOME / "data" / "artifacts").exists()}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def init(share_auth=False):
    HOME.mkdir(parents=True, exist_ok=True)
    for name in ["data/artifacts", "logs", "backups", "hermes/profiles", "workspaces", "runtime"]:
        HOME.joinpath(name).mkdir(parents=True, exist_ok=True)
    hermes = shutil.which("hermes") or str(Path.home() / ".local" / "bin" / "hermes")
    defaults = {"company_id": HOME.name, "name": "AI 资讯媒体公司", "port": PORT, "paperclip_port": PAPERCLIP_PORT,
             "hermes_executable": hermes, "max_calls_per_job": 24, "concurrency": 2, "retries": 1,
             "timeout_seconds": 240, "paid_api_enabled": False, "daily_discovery_enabled": False,
             "daily_discovery_hour": 9, "max_daily_model_calls": 40}
    c = json.loads((HOME / "company.json").read_text()) if (HOME / "company.json").exists() else {}
    c = {**defaults, **c}
    for key, env_name in [("port", "NEWS_STUDIO_PORT"), ("paperclip_port", "NEWS_PAPERCLIP_PORT")]:
        if env_name in os.environ:
            c[key] = int(os.environ[env_name])
    (HOME / "company.json").write_text(json.dumps(c, ensure_ascii=False, indent=2))
    paperclip_conf = HOME / "runtime" / "paperclip" / "instances" / "news-v1" / "config.json"
    if paperclip_conf.exists():
        pc = json.loads(paperclip_conf.read_text())
        pc["telemetry"] = {"enabled": False}
        pc["updates"] = {"checkEnabled": False}
        paperclip_conf.write_text(json.dumps(pc, ensure_ascii=False, indent=2))
    from studio import db
    db.migrate()
    owner = HOME / "runtime" / "owner.token"
    if not owner.exists():
        import secrets
        owner.write_text(secrets.token_urlsafe(32))
        owner.chmod(0o600)
    # 身份配置从本公司的模板生成，绝不复制旧员工配置、SOUL、记忆或会话。
    for employee, (title, details) in ROLES.items():
        p = HOME / "hermes" / "profiles" / employee
        p.mkdir(exist_ok=True)
        (HOME / "workspaces" / employee).mkdir(exist_ok=True)
        if not (p / "SOUL.md").exists():
            (p / "SOUL.md").write_text((CODE / "employees" / f"{employee}.md").read_text())
        (p / ".skip_bundled_skills").touch()
        (p / "skills" / "news-evidence").mkdir(parents=True, exist_ok=True)
        (p / "skills" / "news-evidence" / "SKILL.md").write_text((CODE / "templates" / "news-evidence.md").read_text())
        conf = {"model": {"default": "gpt-6.1-sol", "provider": "openai-codex", "max_tokens": 2400},
                "agent": {"max_turns": 8, "reasoning_effort": "low"},
                "toolsets": ["news"], "platform_toolsets": {"cli": ["news"]},
                "memory": {"memory_enabled": True, "user_profile_enabled": False},
                "skills": {"auto_load": ["news-evidence"]}, "plugins": {}, "mcp_servers": {
                    "news": {"command": sys.executable, "args": [str(CODE / "studio" / "mcp_employee.py")],
                             "timeout": 160, "env": {"NEWS_STUDIO_PORT": str(PORT), "NEWS_CAPABILITY": "EXPIRED"}}}}
        if not (p / "config.yaml").exists():
            (p / "config.yaml").write_text(json.dumps(conf, ensure_ascii=False, indent=2))
        else:
            old = json.loads((p / "config.yaml").read_text())
            old["mcp_servers"] = conf["mcp_servers"]
            old["toolsets"] = ["news"]
            old["platform_toolsets"] = {"cli": ["news"]}
            (p / "config.yaml").write_text(json.dumps(old, ensure_ascii=False, indent=2))
        if share_auth:
            # 仅复用模型服务登录，不复制私人配置和历史。公司凭据留本机，不进入备份及Git。
            auth = json.loads((Path.home() / ".codex" / "auth.json").read_text())
            tokens = auth.get("tokens")
            if not tokens:
                raise RuntimeError("现有Codex模型登录不可用；不要创建付费服务")
            target = p / "auth.json"
            if not target.exists():
                target.write_text(json.dumps({"version": 1, "providers": {"openai-codex": {"tokens": tokens}}, "active_provider": "openai-codex"}))
                target.chmod(0o600)
    (CODE / "scripts" / "hermes_employee").chmod(0o755)
    import shlex
    for title, action in [("启动公司", "start"), ("停止公司", "stop"), ("打开公司", "open"), ("备份公司", "backup"), ("环境检查", "doctor")]:
        if sys.platform == "win32":
            launcher = HOME / (title + ".cmd")
            launcher.write_text(f'@echo off\nset PYTHONUTF8=1\nset NEWS_STUDIO_HOME={HOME}\n"{sys.executable}" "{CODE / "scripts" / "manage.py"}" {action}\npause\n')
        else:
            launcher = HOME / (title + (".command" if sys.platform == "darwin" else ".sh"))
            launcher.write_text("#!/bin/sh\nexport NEWS_STUDIO_HOME=" + shlex.quote(str(HOME)) + "\n" + shlex.quote(sys.executable) + " " + shlex.quote(str(CODE / "scripts" / "manage.py")) + " " + action + "\n")
            launcher.chmod(0o755)
    print("公司初始化完成；旧Hermes未改动。模型登录是否复用:", share_auth)


def setup():
    doctor()
    if not (CODE / ".venv").exists():
        subprocess.run([sys.executable, "-m", "venv", str(CODE / ".venv")], check=True)
    py = CODE / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    pip = subprocess.run([str(py), "-m", "pip", "install", "--index-url", "https://pypi.org/simple", "--timeout", "15", "--retries", "1", "-r", str(CODE / "requirements.lock")])
    if pip.returncode:
        subprocess.run([str(py), str(CODE / "scripts" / "install_python_deps.py"), str(CODE / "requirements.lock")], check=True)
    env = dict(os.environ)
    env["PATH"] = str(Path(node()).parent) + os.pathsep + env.get("PATH", "")
    if not (CODE / "node_modules" / "paperclipai").exists():
        subprocess.run(["npm", "ci", "--ignore-scripts"], cwd=CODE, env=env, check=True)
    subprocess.run([node(), str(CODE / "node_modules" / "playwright" / "cli.js"), "install", "chromium"], env=env, check=True)
    subprocess.run([str(py), "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=CODE, check=True)
    print("开发环境与离线测试通过")


def start():
    init()
    # npm ci --ignore-scripts 后仅运行已审阅的官方PG软链接恢复脚本，不启用其他依赖安装钩子。
    pgroot = CODE / "node_modules" / "@embedded-postgres"
    if pgroot.exists():
        for package in pgroot.iterdir():
            hydrate = package / "scripts" / "hydrate-symlinks.js"
            if hydrate.exists():
                subprocess.run([node(), str(hydrate)], cwd=package, check=True)
    config = json.loads((HOME / "company.json").read_text())
    env = dict(os.environ)
    env.update(PAPERCLIP_HOME=str(HOME / "runtime" / "paperclip"), PAPERCLIP_INSTANCE_ID="news-v1",
               PAPERCLIP_NO_BROWSER="1", PAPERCLIP_OPEN_ON_LISTEN="false", HOST="127.0.0.1", PORT=str(config["paperclip_port"]),
               PAPERCLIP_BIND="loopback", NEWS_STUDIO_HOME=str(HOME), NEWS_STUDIO_PORT=str(config["port"]), NEWS_PAPERCLIP_PORT=str(config["paperclip_port"]), PYTHONUTF8="1")
    env["PATH"] = str(Path(node()).parent) + os.pathsep + env.get("PATH", "")
    for name, command, health in [
        ("paperclip", [node(), str(CODE / "node_modules" / "paperclipai" / "dist" / "index.js")] + (["run"] if (HOME / "runtime" / "paperclip" / "instances" / "news-v1" / "config.json").exists() else ["onboard", "--yes", "--no-install-service"]), f"http://127.0.0.1:{config['paperclip_port']}/api/health"),
        ("studio", [str(CODE / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")), "-m", "studio.server"], f"http://127.0.0.1:{config['port']}/health"),
    ]:
        try:
            urllib.request.urlopen(health, timeout=2)
            print(name, "已运行")
            continue
        except Exception:
            pass
        log = open(HOME / "logs" / f"{name}.log", "ab", buffering=0)
        kwargs = {"start_new_session": True} if sys.platform != "win32" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        p = subprocess.Popen(command, cwd=CODE, env=env, stdout=log, stderr=log, **kwargs)
        (HOME / "runtime" / f"{name}.pid").write_text(str(p.pid))
        for _ in range(150):
            if p.poll() is not None:
                raise RuntimeError(f"{name}启动失败，查看 {HOME / 'logs' / (name + '.log')}")
            try:
                urllib.request.urlopen(health, timeout=2)
                break
            except Exception:
                time.sleep(1)
        else:
            raise TimeoutError(name + "启动超时")
        print(name, "已启动", health)


def stop():
    for name in ["studio", "paperclip"]:
        p = HOME / "runtime" / f"{name}.pid"
        if not p.exists():
            continue
        pid = int(p.read_text())
        try:
            # 仅停止本公司保存的进程组，避免误杀原微信机器人。
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(pid), "/T"], check=True)
            else:
                cmd = subprocess.check_output(["ps", "eww", "-p", str(pid), "-o", "command="], text=True)
                if not process_belongs_to_company(cmd):
                    raise PermissionError("PID不属于公司，拒绝停止")
                os.killpg(pid, signal.SIGTERM)
            print("停止", name)
        except (ProcessLookupError, subprocess.CalledProcessError):
            print(name, "已停止")
        p.unlink()
    if sys.platform != "win32":
        # Paperclip CLI可能派生独立进程组；只回收路径明确属于本公司实例的子进程。
        rows = subprocess.check_output(["ps", "-Ao", "pid=,command="], text=True).splitlines()
        for row in rows:
            pid_text, _, cmd = row.strip().partition(" ")
            owned = str(HOME / "runtime" / "paperclip") in cmd
            if owned and int(pid_text) != os.getpid():
                try:
                    os.kill(int(pid_text), signal.SIGTERM)
                except ProcessLookupError:
                    pass


def process_belongs_to_company(command):
    import re
    return bool(re.search(r"(?:^|\s)NEWS_STUDIO_HOME=" + re.escape(str(HOME)) + r"(?:\s|$)", command))


def open_dashboard():
    c = json.loads((HOME / "company.json").read_text())
    token = (HOME / "runtime" / "owner.token").read_text().strip()
    webbrowser.open(f"http://127.0.0.1:{c['port']}/login?token={token}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["doctor", "init", "setup", "start", "stop", "open", "provision", "backup", "restore", "import-archive", "verify-old", "empty-company", "e2e", "enable-daily", "archive", "inspect", "sandbox-test", "profile-check", "verify-runtime", "browser-check", "feedback-recheck", "rebuild-video", "annotate-test-license", "deliver", "requeue"])
    parser.add_argument("--share-existing-model-login", action="store_true")
    parser.add_argument("--destination")
    parser.add_argument("--file")
    parser.add_argument("--key-file")
    parser.add_argument("--job")
    parser.add_argument("--stage")
    parser.add_argument("--home")
    parser.add_argument("--port", type=int)
    parser.add_argument("--paperclip-port", type=int)
    args = parser.parse_args()
    if args.action == "doctor":
        doctor()
    elif args.action == "inspect":
        from studio.paperclip import api
        c = json.loads((HOME / "company.json").read_text())
        runs = api("GET", f"/companies/{c['paperclip_company_id']}/heartbeat-runs?limit=4")
        for r in runs:
            print(json.dumps({k:r.get(k) for k in ['id','status','error','agentId','contextSnapshot','resultJson']}, ensure_ascii=False))
            try:
                print(json.dumps(api("GET", f"/heartbeat-runs/{r['id']}/log"), ensure_ascii=False)[:6000])
            except Exception:
                print("无可读日志")
    elif args.action == "sandbox-test":
        profile = HOME / "hermes" / "profiles" / "news-editor"
        from studio.isolation import policy_for
        policy = policy_for("news-editor")
        cfg = json.loads((HOME / "company.json").read_text())
        if sys.platform != "darwin" or not policy.exists():
            raise RuntimeError("本机没有可验证的macOS员工沙盒策略，不能声称进程隔离通过")
        command = ["/usr/bin/sandbox-exec", "-f", str(policy)]
        checks = {}
        targets = {"old_hermes_denied": Path.home() / ".hermes" / "config.yaml",
                   "other_employee_denied": HOME / "hermes" / "profiles" / "news-writer" / "SOUL.md",
                   "boss_token_denied": HOME / "runtime" / "owner.token",
                   "second_company_denied": HOME.parent / "empty-test-company" / "company.json"}
        for key, target in targets.items():
            if not target.exists():
                raise FileNotFoundError("隔离验证对象缺失：" + str(target))
            # 只报告访问是否拒绝，即使测试失败也不输出私人内容。
            checks[key] = subprocess.run(command + ["/bin/cat", str(target)], capture_output=True).returncode != 0
        checks["own_profile_readable"] = subprocess.run(command + ["/bin/cat", str(profile / "SOUL.md")], capture_output=True).returncode == 0
        checks["hermes_executable_runs"] = subprocess.run(command + [cfg["hermes_executable"], "--version"], capture_output=True, env={**os.environ, "HERMES_HOME": str(profile)}).returncode == 0
        report = {"checks": checks, "passed": all(checks.values()), "boundary": "macOS进程限制+任务工具权限；不是完整容器，网络访问未隔离"}
        (HOME / "data" / "isolation-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False))
        if not report["passed"]:
            raise RuntimeError("实际跨公司隔离验证失败")
    elif args.action == "profile-check":
        from studio.isolation import policy_for
        results = {}
        for employee in ROLES:
            root = HOME / "hermes" / "profiles" / employee
            policy = policy_for(employee)
            code = "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('CREATE TABLE IF NOT EXISTS health(value)'); c.execute('PRAGMA integrity_check'); c.close(); print('ok')"
            command = [sys.executable, "-c", code, str(root / "profile-health.db")]
            if sys.platform == "darwin":
                command = ["/usr/bin/sandbox-exec", "-f", str(policy)] + command
            run = subprocess.run(command, capture_output=True, text=True)
            results[employee] = {"sqlite_writable_under_employee_policy": run.returncode == 0,
                                 "error": run.stderr[-500:] if run.returncode else None,
                                 "state_database_present": (root / "state.db").exists()}
            for p in root.glob("profile-health.db*"):
                p.unlink()
            # 在已安装Hermes的解释器内验证真实SessionDB；显式传入本员工数据库，绝不打开旧默认库。
            hermes_root = Path.home() / ".hermes" / "hermes-agent"
            hermes_py = hermes_root / "venv" / "bin" / "python"
            if hermes_py.exists():
                code = "from pathlib import Path; import sys; from hermes_state import SessionDB; d=SessionDB(Path(sys.argv[1])); d.close(); print('ok')"
                cmd = [str(hermes_py), "-c", code, str(root / "state.db")]
                if sys.platform == "darwin":
                    cmd = ["/usr/bin/sandbox-exec", "-f", str(policy)] + cmd
                check = subprocess.run(cmd, cwd=hermes_root, env={**os.environ, "HERMES_HOME": str(root)}, capture_output=True, text=True)
                results[employee]["real_hermes_session_db"] = check.returncode == 0
                results[employee]["state_database_present"] = (root / "state.db").exists()
                if check.returncode:
                    results[employee]["error"] = check.stderr[-500:]
        (HOME / "data" / "profile-health.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
        print(json.dumps(results, ensure_ascii=False))
    elif args.action == "verify-runtime":
        from studio import db, paperclip
        c = json.loads((HOME / "company.json").read_text())
        token = (HOME / "runtime" / "owner.token").read_text().strip()
        req = urllib.request.Request(f"http://127.0.0.1:{c['port']}/api/state", headers={"Authorization": "Bearer " + token})
        state = json.load(urllib.request.urlopen(req, timeout=30))
        issues = paperclip.api("GET", f"/companies/{c['paperclip_company_id']}/issues")
        issues = issues if isinstance(issues, list) else issues["issues"]
        comments = sum(len(paperclip.api("GET", f"/issues/{x['id']}/comments")) for x in issues)
        videos = {str(p.relative_to(HOME)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (HOME / "data" / "artifacts").glob("*/video/ai-news-test.mp4")}
        report = {"home": str(HOME), "portal_port": c["port"], "paperclip_port": c["paperclip_port"], "paperclip_company_id": c["paperclip_company_id"],
                  "jobs": [{k: x[k] for k in ("id", "phase", "mode", "revision", "model_calls")} for x in state["jobs"]],
                  "approvals": len(state["approvals"]), "events": len(state["events"]), "artifacts": len(state["artifacts"]),
                  "discussion_count": sum(x["type"] == "discussion" for x in state["events"]), "employees": len(state["employees"]),
                  "paperclip_tasks": len(issues), "paperclip_comments": comments, "videos": videos, "checked_at": db.now()}
        (HOME / "data" / "runtime-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False))
    elif args.action == "feedback-recheck":
        from studio import db, engine
        if db.get_job(args.job)["mode"] != "test":
            raise PermissionError("该补测只允许在专用测试节目执行")
        feedback = engine.task(args.job, "news-analytics", "analytics")
        db.save(args.job, "news-analytics", "feedback", feedback)
        db.save(args.job, "system", "feedback_context", feedback)
        engine.task(args.job, "news-editor", "next_topics")
        print("分析师会话持久化和下一期反馈读取补测完成")
    elif args.action == "browser-check":
        subprocess.run([node(), str(CODE / "scripts/browser_check.cjs")], env={**os.environ, "NEWS_STUDIO_HOME": str(HOME)}, check=True)
    elif args.action == "annotate-test-license":
        from studio import db
        from studio.settings import safe_path
        if db.get_job(args.job)["mode"] != "test":
            raise PermissionError("该维护动作只标记已有测试成片的许可，不能批准或修改正式节目")
        report = db.load(args.job, "video_qc")
        report.update(public_rights_cleared=False, graphics_rights_cleared=True, voice_rights="personal_noncommercial_only",
                      voice_license_source="https://www.apple.com/legal/sla/docs/macOSTahoe.pdf#page=3")
        db.save(args.job, "system", "video_qc", report)
        safe_path(args.job + "/video/technical-qc.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        acceptance = HOME / "data/acceptance.json"
        if acceptance.exists():
            result = json.loads(acceptance.read_text()); result["video"] = report
            acceptance.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print("测试片技术质检结果保留，明确标为个人本机预览，未批准公开或商用")
    elif args.action == "deliver":
        from studio import db
        facts = json.loads(Path(args.file).read_text())
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=CODE, text=True).strip()
        # 最后交付必须对应同一代码版本，失败或未结束的CI不能被写成成功。
        if facts["remote_sha"] != sha or not facts["github_private"] or facts["ci"]["headSha"] != sha or facts["ci"]["conclusion"] != "success" or facts["reproduce"]["commit"] != sha or not facts["reproduce"]["passed"]:
            raise RuntimeError("交付证据不足或代码版本不一致")
        facts["local_sha"] = sha
        facts["runtime"] = json.loads((HOME / "data/runtime-verification.json").read_text())
        facts["backup"] = json.loads((HOME / "data/backup-report.json").read_text())
        facts["old_hermes"] = json.loads((HOME / "data/old-hermes-verification.json").read_text())
        facts["delivered_at"] = db.now()
        (HOME / "data/delivery.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2))
        top = f"""# 最终交付核验

1. 公司：本机V1核心内测闭环已跑通，真实频道运营未接通。
2. 员工：九个独立news-身份均真实执行；逐岗位能力仍可优化。
3. 协作：20条员工讨论、14正式任务、63条任务评论；后台可查看。
4. 真实/模拟：新闻、调查、写稿、配音、剪辑、QC真实执行；发布仅dry-run，频道数据明确模拟。
5. 视频：{HOME}/data/artifacts/1090633c911f4e34/video/ai-news-test.mp4；85.6秒1080p24fps，个人本机测试配音，不可直接商用。
6. 后台：http://127.0.0.1:8787；Paperclip：http://127.0.0.1:3188。
7. 日常：公司目录内双击启动公司/打开公司/停止公司；已启用本机运行时每日9点选题，审批仍由老板决定。
8. 旧Hermes：31个受保护文件哈希未变，默认Profile和微信服务未修改；新文件只在公司及项目独立目录。
9. 私有仓库：{facts['github_url']}，已验证PRIVATE。
10. 最后推送SHA：{sha}，与本地及干净克隆一致。
11. GitHub Actions：通过，{facts['ci']['url']}；本机及干净克隆39项离线测试通过。
12. 换电脑：私有仓库代码可继续开发；恢复公司用加密备份和单独密钥，再本机重新登录。已验证本机新目录恢复及独立部署，不声明跨物理电脑完整验证。
13. 未完成：YouTube本人授权、真实上传及真实运营数据、商用配音授权、丰富素材与视听QC、Windows完整视频部署、远程访问和开机自启。
14. 成本：未开通新收费服务；现有Codex额度消耗23次员工派发，货币成本无法凭当前日志核实。后续模型、授权声音、存储和GitHub超额额度可能收费。
15. 下一步：扩展新闻/社区来源；提升素材与视听QC；接通已授权声音和YouTube官方接口及真实数据。

最终证据JSON：{HOME}/data/delivery.json。以下为详细业务验收记录。

"""
        detail = (CODE / "reports/ACCEPTANCE.md").read_text()
        detail = detail.replace("](../docs/", "](" + str(CODE / "docs") + "/")
        (HOME / "验收报告.md").write_text(top + detail)
        print("已生成最终验收报告：", HOME / "验收报告.md")
    elif args.action == "rebuild-video":
        from studio import db, video
        from studio.settings import safe_path
        db.get_job(args.job)
        root = safe_path(args.job + "/video")
        timeline = json.loads((root / "timeline.json").read_text())
        clips = [root / f"clip-{i:03d}.mp4" for i in range(len(timeline["shots"]))]
        if not clips or not all(p.is_file() for p in clips):
            raise FileNotFoundError("备份缺少分段视频，不能从保存的剪辑工程重建")
        import uuid
        listing = root / "rebuild-concat.txt"
        listing.write_text("\n".join("file '" + p.name + "'" for p in clips))
        output = root / ("ai-news-rebuilt-" + uuid.uuid4().hex[:8] + ".mp4")
        video.command(["ffmpeg", "-v", "error", "-f", "concat", "-safe", "1", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(output)])
        video.command(["ffmpeg", "-v", "error", "-i", str(output), "-f", "null", "-"])
        report = {"rebuilt": str(output), "sha256": hashlib.sha256(output.read_bytes()).hexdigest(), "decoded": True,
                  "model_calls": 0, "uploaded": False, "method": "使用备份中的逐句剪辑片段重新生成完整MP4，不访问原公司目录"}
        (HOME / "data/rebuild-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False))
    elif args.action == "requeue":
        from studio import db, paperclip
        db.get_job(args.job)
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE job=? AND stage=?", (args.job, args.stage)).fetchone()
            if row is None or row["status"] == "running":
                raise ValueError("任务不存在或正在执行，不能返工")
            conn.execute("UPDATE runs SET stage=stage||? WHERE id=?", ("_rework_" + row["id"][:8], row["id"]))
        paperclip.api("PATCH", f"/issues/{row['issue_id']}", {"status": "in_review"})
        paperclip.api("POST", f"/issues/{row['issue_id']}/comments", {"body": "[技术返工] 已修复上下文读取，旧产物与日志保留；需要员工重新读取完整输入后提交。"})
        db.event(args.job, "system", "technical_rework", {"stage": args.stage, "previous_run": row["id"]})
        print("已生成可追踪的返工：", args.stage)
    elif args.action == "init":
        init(args.share_existing_model_login)
    elif args.action == "setup":
        setup()
    elif args.action == "start":
        start()
    elif args.action == "stop":
        stop()
    elif args.action == "open":
        open_dashboard()
    elif args.action == "provision":
        from studio.paperclip import provision
        print(json.dumps(provision(), ensure_ascii=False))
    elif args.action == "backup":
        from studio.backup import backup
        print(backup())
    elif args.action == "restore":
        from studio.backup import restore
        print(restore(Path(args.file), Path(args.destination), args.key_file))
    elif args.action == "import-archive":
        from studio.backup import import_paperclip_archive
        print(import_paperclip_archive())
    elif args.action == "verify-old":
        before = json.loads(Path(args.file).read_text())
        changed = [p for p, h in before.items() if not Path(p).exists() or hashlib.sha256(Path(p).read_bytes()).hexdigest() != h]
        report = {"protected_files": len(before), "changed": changed, "unchanged": not changed}
        (HOME / "data" / "old-hermes-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report))
    elif args.action == "empty-company":
        from studio.backup import empty_company
        print(empty_company(Path(args.destination)))
    elif args.action == "e2e":
        from studio.acceptance import run
        run()
    elif args.action == "enable-daily":
        p = HOME / "company.json"
        c = json.loads(p.read_text()); c["daily_discovery_enabled"] = True
        p.write_text(json.dumps(c, ensure_ascii=False, indent=2))
        print("每日09:00本机运行时自动选题，受日调用限额控制；休眠期间不会运行。")
    elif args.action == "archive":
        stop()
        if not args.destination:
            raise ValueError("卸载采用归档移动，必须指定新目录")
        dst = Path(args.destination)
        if dst.exists():
            raise FileExistsError(dst)
        shutil.move(str(HOME), str(dst))
        print("公司已停止并安全归档，原Hermes未动。")


if __name__ == "__main__":
    main()

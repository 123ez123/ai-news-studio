import json
import urllib.request
import urllib.error

from .settings import HOME, PAPERCLIP_PORT, ROLES, CODE, read_config


def api(method, path, data=None):
    port = read_config()["paperclip_port"]
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api{path}",
                                 data=None if data is None else json.dumps(data).encode(), method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Paperclip {method} {path}: {e.code} " + e.read().decode()[:1800]) from e


def provision():
    c = read_config()
    companies = api("GET", "/companies")
    company = next((x for x in companies if x["name"] == "AI 资讯媒体公司"), None)
    if company is None:
        company = api("POST", "/companies", {"name": "AI 资讯媒体公司", "description": "独立新闻生产 V1", "budgetMonthlyCents": 0})
    api("PATCH", f"/companies/{company['id']}", {"requireBoardApprovalForNewAgents": False})
    existing = api("GET", f"/companies/{company['id']}/agents")
    mapping = {}
    for name, (title, detail) in ROLES.items():
        found = next((a for a in existing if a["name"] == name), None)
        config = {
            "hermesCommand": str(CODE / "scripts" / "hermes_employee"),
            "model": "gpt-6.1-sol", "provider": "openai-codex", "quiet": True,
            "maxTurns": 8, "timeoutSec": 240, "persistSession": True,
            "toolsets": "news", "cwd": str(HOME / "workspaces" / name),
            "instructionsFilePath": str(HOME / "hermes" / "profiles" / name / "SOUL.md"),
            "env": {"NEWS_STUDIO_HOME": str(HOME), "NEWS_EMPLOYEE": name,
                    "NEWS_STUDIO_PORT": str(c["port"]),
                    "HERMES_HOME": str(HOME / "hermes" / "profiles" / name)},
        }
        body = {"name": name, "role": "ceo" if name == "news-manager" else "general", "title": title,
                "capabilities": detail, "adapterType": "hermes_local", "adapterConfig": config,
                "runtimeConfig": {"heartbeat": {"enabled": False, "wakeOnAssignment": False, "wakeOnDemand": False,
                                                "maxConcurrentRuns": 1}},
                "budgetMonthlyCents": 0, "permissions": {"canCreateAgents": False, "canCreateSkills": False}}
        if name != "news-manager":
            body["reportsTo"] = mapping["news-manager"]
        if found is not None:
            body.pop("permissions", None)
        a = api("POST", f"/companies/{company['id']}/agents", body) if found is None else api("PATCH", f"/agents/{found['id']}", body)
        mapping[name] = a["id"]
    c.update(paperclip_company_id=company["id"], agents=mapping)
    (HOME / "company.json").write_text(json.dumps(c, ensure_ascii=False, indent=2))
    return {"company_id": company["id"], "agents": mapping}

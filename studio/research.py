import hashlib
import json
import urllib.parse
import urllib.request
import subprocess
import shutil
from datetime import datetime, timezone

REPOS = ["NousResearch/hermes-agent", "huggingface/transformers", "microsoft/onnxruntime", "ggml-org/llama.cpp",
         "ollama/ollama", "vllm-project/vllm", "comfyanonymous/ComfyUI", "pytorch/pytorch"]


def fetch(url, _depth=0):
    """仅抓取固定公开信息服务；员工无法借新闻工具读取私有地址。"""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or u.hostname not in ("api.github.com", "hn.algolia.com") or u.username:
        raise PermissionError("新闻来源地址不在白名单")
    # macOS框架Python的默认CA可能未安装。系统curl保持TLS验证，不使用不安全的跳过验证。
    if shutil.which("curl"):
        result = subprocess.run(["curl", "-fsS", "--proto", "=https", "--max-time", "30", "--max-filesize", "2000000", "-A", "AI-News-Studio/0.1", url], capture_output=True, timeout=35)
        if result.returncode:
            raise RuntimeError(result.stderr.decode()[:300])
        raw = result.stdout
    else:
        req = urllib.request.Request(url, headers={"User-Agent": "AI-News-Studio/0.1 public-research"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if urllib.parse.urlparse(r.url).hostname != u.hostname:
                raise PermissionError("不允许跨域重定向")
            raw = r.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("来源过大")
    value = json.loads(raw)
    if isinstance(value, dict) and value.get("message") == "Moved Permanently" and value.get("url") and _depth < 2:
        if urllib.parse.urlparse(value["url"]).hostname != u.hostname:
            raise PermissionError("拒绝跨域重定向")
        return fetch(value["url"], _depth + 1)
    return value, hashlib.sha256(raw).hexdigest()


def discover():
    candidates = []
    errors = []
    for repo in REPOS:
        try:
            x, digest = fetch(f"https://api.github.com/repos/{repo}/releases/latest")
            candidates.append({"id": repo, "title": x["name"] or x["tag_name"], "url": x["html_url"],
                               "published_at": x["published_at"], "summary": (x["body"] or "")[:1700],
                               "sha256": digest, "community": "等待社区员工调查", "materials": "官方发布网页；原创信息图",
                               "value": "可核验的开源更新；需先判断是否适合观众"})
        except Exception as e:
            errors.append({"repo": repo, "error": str(e)[:300]})
    return {"candidates": candidates, "errors": errors, "searched_at": datetime.now(timezone.utc).isoformat(),
            "method": "GitHub官方公开发布API；有限开源候选池，不代表全球热点全覆盖"}


def investigate(repo):
    if repo not in REPOS:
        raise PermissionError("未授权的项目")
    release, digest = fetch(f"https://api.github.com/repos/{repo}/releases/latest")
    return {"repo": repo, "release": release, "sha256": digest,
            "verification_boundary": "独立读取官方公告，只查证发布与声明，不声称已验证软件全部功能"}


def community(repo):
    if repo not in REPOS:
        raise PermissionError("未授权的项目")
    result, digest = fetch("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode({"query": repo.split("/")[1], "tags": "comment", "hitsPerPage": 5}))
    comments = [{"author": x["author"], "text": x.get("comment_text", ""), "url": "https://news.ycombinator.com/item?id=" + x["objectID"],
                 "published_at": x["created_at"], "platform": "Hacker News"} for x in result.get("hits", [])]
    issues, issue_hash = fetch(f"https://api.github.com/repos/{repo}/issues?state=open&per_page=5")
    discussions = [{"author": x["user"]["login"], "text": (x.get("body") or "")[:2400], "title": x["title"],
                    "url": x["html_url"], "published_at": x["created_at"], "platform": "GitHub公开问题/PR"} for x in issues]
    return {"comments": comments, "discussions": discussions, "sha256": [digest, issue_hash],
            "limitations": "检索词相关不等于本次版本相关；GitHub issue/PR不是用户测评。未登录X、Reddit、YouTube，禁止虚构其评论或共识。"}

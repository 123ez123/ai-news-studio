"""最小 MCP stdio 桥：员工只获得本次任务的能力凭证。"""
import json
import os
import sys
import urllib.request
import urllib.error

TOOLS = [
    ("news_context", "读取本公司本任务证据、交接产物和复盘", {}),
    ("news_discover", "真实检索8个开源项目最新官方发布", {}),
    ("news_investigate", "真实核验老板选中的项目官方公告", {}),
    ("news_community", "查找真实HN评论与GitHub公开讨论，保留原始链接", {}),
    ("news_comment", "向本任务其他员工提出异议或交接，保存真实记录", {"body": {"type": "string"}}),
    ("news_submit", "提交本次任务JSON产物，随后简短汇报并结束", {"content": {"type": "object"}}),
]


def invoke(name, args):
    req = urllib.request.Request(f"http://127.0.0.1:{os.environ['NEWS_STUDIO_PORT']}/api/employee",
                                 data=json.dumps({"tool": name, "args": args}).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + os.environ["NEWS_CAPABILITY"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=160) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode()[:2000]) from e


def main():
    for line in sys.stdin:
        try:
            m = json.loads(line)
            if "id" not in m:
                continue
            method = m.get("method")
            if method == "initialize":
                result = {"protocolVersion": m["params"].get("protocolVersion", "2024-11-05"),
                          "capabilities": {"tools": {}}, "serverInfo": {"name": "news-company-scoped", "version": "0.1.0"}}
            elif method == "tools/list":
                result = {"tools": [{"name": n, "description": d,
                                      "inputSchema": {"type": "object", "properties": props,
                                                      "required": list(props), "additionalProperties": False}} for n, d, props in TOOLS]}
            elif method == "tools/call":
                p = m["params"]
                try:
                    value = invoke(p["name"], p.get("arguments", {}))
                    result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
                except Exception as e:
                    result = {"isError": True, "content": [{"type": "text", "text": str(e)}]}
            elif method == "ping":
                result = {}
            else:
                result = {}
            print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
        except Exception:
            print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": "invalid message"}}), flush=True)


if __name__ == "__main__":
    main()

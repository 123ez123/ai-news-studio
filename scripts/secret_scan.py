"""提交前补充检查：只扫Git跟踪文件，禁止把生产资料装进代码仓库。"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
bad = []
patterns = [r"gh[pousr]_[A-Za-z0-9]{25,}", r"sk-[A-Za-z0-9_-]{24,}", r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"]
for file in filter(None, files):
    path = ROOT / file
    if path.suffix.lower() in (".mp4", ".wav", ".db", ".sqlite", ".pem", ".key") or path.name in ("auth.json", ".env"):
        bad.append({"file": file, "reason": "禁止提交的生产或凭据文件"})
        continue
    try:
        text = path.read_text()
    except (UnicodeDecodeError, FileNotFoundError):
        continue
    if any(re.search(p, text) for p in patterns):
        bad.append({"file": file, "reason": "疑似密钥，只报告位置不报告内容"})
if bad:
    print(bad)
    raise SystemExit(1)
print(f"敏感文件补充检查通过：{len(list(filter(None, files)))}个跟踪文件")

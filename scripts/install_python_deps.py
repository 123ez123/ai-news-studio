"""从官方PyPI下载匹配当前Python的wheel，验证官方SHA256后离线安装。

部分macOS Python的TLS与本机网络不兼容，使用系统curl仍保持证书校验。
只接受锁文件的精确版本，不执行来源不明的安装脚本，也不回退到明文HTTP。
"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlparse


def install(lock):
    if not shutil.which("curl"):
        raise RuntimeError("官方pip连接失败且无系统curl；没有绕过TLS验证")
    from pip._vendor.packaging.tags import sys_tags
    from pip._vendor.packaging.utils import parse_wheel_filename
    tags = {tag: index for index, tag in enumerate(sys_tags())}
    root = Path(sys.prefix) / "verified-wheels"
    root.mkdir(exist_ok=True)
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)", line)
        if not match:
            raise ValueError("只支持经过检查的精确版本锁文件")
        name, version = match.groups()
        metadata = subprocess.check_output(["curl", "-fsS", "--proto", "=https", "--max-time", "40", "--retry", "2",
                                            f"https://pypi.org/pypi/{name}/{version}/json"], timeout=130)
        choices = []
        for item in json.loads(metadata)["urls"]:
            if item["packagetype"] != "bdist_wheel":
                continue
            compatible = parse_wheel_filename(item["filename"])[3] & tags.keys()
            if compatible:
                choices.append((min(tags[x] for x in compatible), item))
        if not choices:
            raise RuntimeError(name + "没有匹配本机的官方wheel，停止而不是执行未知编译")
        item = min(choices, key=lambda x: x[0])[1]
        parsed = urlparse(item["url"])
        if parsed.scheme != "https" or parsed.hostname != "files.pythonhosted.org":
            raise PermissionError("下载地址不是官方PyPI文件服务")
        target = root / item["filename"]
        if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != item["digests"]["sha256"]:
            subprocess.run(["curl", "-fsS", "--proto", "=https", "--max-time", "120", "--retry", "2", "-o", str(target), item["url"]], check=True, timeout=380)
        if hashlib.sha256(target.read_bytes()).hexdigest() != item["digests"]["sha256"]:
            raise ValueError("官方wheel SHA256不匹配，拒绝安装")
        print("官方校验通过：", item["filename"], flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", "--find-links", str(root), "-r", str(lock)], check=True)


if __name__ == "__main__":
    install(Path(sys.argv[1]))

"""换电脑从代码仓库进入开发的统一入口，不会重装Hermes。"""
from pathlib import Path
import os
import subprocess
import sys

root = Path(__file__).resolve().parent
os.environ["PYTHONUTF8"] = "1"
actions = sys.argv[1:] or ["setup"]
subprocess.run([sys.executable, str(root / "scripts" / "manage.py")] + actions, cwd=root, check=True)

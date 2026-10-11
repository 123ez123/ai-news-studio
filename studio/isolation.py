"""公司员工的macOS文件边界。不是完整容器，网络仍由工具白名单约束。"""
import json
from pathlib import Path

from .settings import HOME, CODE, ROLES


def policy_for(employee):
    if employee not in ROLES:
        raise PermissionError("未知员工")
    profile = HOME / "hermes" / "profiles" / employee
    policy = '(version 1)\n(allow default)\n'
    protected = [HOME / "data", HOME / "runtime"]
    protected += [HOME / "hermes" / "profiles" / name for name in ROLES if name != employee]
    protected += [Path.home() / name for name in (".codex", ".ssh", ".aws")]
    for path in protected:
        # SQLite需检查上层目录的元数据才能解析自己的数据库路径；拒绝内容读取即可。
        # 保留元数据查询不会允许cat、目录列表或读取另一个公司的业务文件。
        policy += f'(deny file-read-data file-write* (subpath {json.dumps(str(path))}))\n'
    # 使用父目录减去本公司，不依赖创建时的目录清单；将来新建公司也自动受保护。
    for root, allowed in [(HOME.parent, HOME), (Path.home() / ".hermes", Path.home() / ".hermes" / "hermes-agent")]:
        policy += f'(deny file-read-data file-write* (require-all (subpath {json.dumps(str(root))}) (require-not (subpath {json.dumps(str(allowed))}))))\n'
    policy += f'(deny file-write* (subpath {json.dumps(str(CODE))}))\n'
    target = profile / "employee.sb"
    target.write_text(policy)
    return target

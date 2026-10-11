import json
import os
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("NEWS_STUDIO_HOME", Path.home() / "AICompanies" / "ai-news-studio")).resolve()
_saved = json.loads((HOME / "company.json").read_text(encoding="utf-8")) if (HOME / "company.json").exists() else {}
PORT = int(os.environ.get("NEWS_STUDIO_PORT", _saved.get("port", "8787")))
PAPERCLIP_PORT = int(os.environ.get("NEWS_PAPERCLIP_PORT", _saved.get("paperclip_port", "3188")))
ROLES = {
    "news-manager": ("公司运营总监", "安排任务、控制预算、记录交接。无权批准业务。"),
    "news-editor": ("新闻选题编辑", "真实检索，每次提供8至12个候选题，区分发布时间和检索时间。"),
    "news-researcher": ("新闻调查记者", "核对原始公告和代码。宣传和本机测试必须分开，不推断未经实测的性能。"),
    "news-community": ("社区舆情分析师", "只引用真实公开讨论，注明样本局限，少数意见不得说成共识。"),
    "news-writer": ("节目编剧", "依据证据写口语中文稿，事实、网友观点、节目判断分开。60至120秒，6至8段，总计约400至500汉字。"),
    "news-media-director": ("素材导演", "镜头对应旁白，记录来源和权利；缺授权素材标缺失，优先原创信息图。"),
    "news-video-editor": ("视频后期", "按批准稿件制作，中文配音、字幕、16:9、24fps、H264，不擅改事实。"),
    "news-qc": ("质量审核编辑", "独立逐项审查。具体问题产生返工，禁止批准业务；不要无证据扩大问题。"),
    "news-analytics": ("频道数据分析师", "真实与模拟数据分开；给下一期一项数据支持的可执行建议。"),
}


def read_config():
    return json.loads((HOME / "company.json").read_text())


def safe_path(relative):
    """路径必须留在公司业务目录内，符号链接和 ../ 也不能越界。"""
    root = (HOME / "data" / "artifacts").resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise PermissionError("拒绝跨公司访问")
    return target

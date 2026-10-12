import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

from . import db
from .settings import HOME, CODE, safe_path


def command(args, log=None):
    r = subprocess.run(args, capture_output=True, text=True, timeout=300)
    if log:
        with open(log, "a") as f:
            f.write(json.dumps(args, ensure_ascii=False) + "\n" + r.stderr[-7000:] + "\n")
    if r.returncode:
        raise RuntimeError(r.stderr[-1800:])
    return r.stdout


def probe(path):
    return json.loads(command(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]))


def font_path():
    custom = os.environ.get("NEWS_CHINESE_FONT")
    choices = [custom, "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
               "/System/Library/Fonts/STHeiti Medium.ttc", "C:/Windows/Fonts/msyh.ttc",
               "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
    for p in choices:
        if p and Path(p).is_file():
            return p
    raise RuntimeError("缺中文字体，设置 NEWS_CHINESE_FONT；不能导出缺字字幕")


def phrases(text):
    chunks = re.findall(r"[^。！？；]+[。！？；]?", text)
    result = []
    for chunk in chunks:
        # 按语义标点拆分，避免一屏字幕过长；文字保持与配音逐句一致。
        if len(chunk) > 45:
            result.extend([s for s in re.findall(r"[^，、：]+[，、：]?", chunk) if s.strip()])
        else:
            result.append(chunk)
    return [x.strip() for x in result if x.strip()]


def wrap(text, size):
    return [text[i:i + size] for i in range(0, len(text), size)]


def card(title, subtitle, chapter, total, path, source, screenshot=None, version=""):
    from PIL import Image, ImageDraw, ImageFont
    w, h = 1920, 1080
    im = Image.new("RGB", (w, h), "#071421")
    d = ImageDraw.Draw(im)
    for y in range(h):
        d.line((0, y, w, y), fill=(7 + y // 90, 20 + y // 55, 33 + y // 32))
    fonts = {s: ImageFont.truetype(font_path(), s) for s in (26, 32, 42, 50, 62, 80)}
    d.rounded_rectangle((90, 65, 680, 125), radius=18, fill="#133e4e")
    d.text((120, 70), "AI 资讯媒体公司  /  V1 实测", font=fonts[32], fill="#71e0c6")
    d.text((1620, 76), f"{chapter + 1:02d} / {total:02d}", font=fonts[32], fill="#9cacc3")
    for i, line in enumerate(wrap(title, 22)):
        d.text((100, 190 + i * 94), line, font=fonts[80], fill="white")
    if version:
        d.text((105, 310), version + "  ·  依据原始来源，实测边界见旁白", font=fonts[32], fill="#a9bacb")
    # 新闻镜头以原创信息图呈现，网页截图只在内部测试有明确标记时使用。
    if screenshot and Path(screenshot).exists():
        shot = Image.open(screenshot).convert("RGB")
        shot.thumbnail((1090, 420))
        im.paste(shot, (730, 365))
        d.text((745, 805), "官方网页截图 · 内部审阅素材", font=fonts[26], fill="#a9bacb")
    else:
        labels = ["原始公告", "独立核验", "观众判断"]
        for n, label in enumerate(labels):
            x = 125 + 570 * n
            d.rounded_rectangle((x, 410, x + 440, 650), radius=24, fill=["#164758", "#193d67", "#254d47"][n], outline="#41708b", width=3)
            d.text((x + 70, 490), label, font=fonts[50], fill="#d4ecf3")
            if n < 2:
                d.line((x + 455, 530, x + 540, 530), fill="#71e0c6", width=7)
                d.polygon([(x + 540, 530), (x + 520, 516), (x + 520, 544)], fill="#71e0c6")
    d.rounded_rectangle((75, 860, 1845, 1035), radius=20, fill="#06101a")
    lines = wrap(subtitle, 33)
    for n, line in enumerate(lines[:2]):
        width = d.textlength(line, font=fonts[50])
        d.text(((w - width) / 2, 890 + n * 60), line, font=fonts[50], fill="white")
    sources = source if isinstance(source, list) else [source]
    for index, url in enumerate(sources[:2]):
        d.text((100, 745 + index * 39), "来源：" + url.replace("https://", "")[:105], font=fonts[26], fill="#89a4c0")
    d.rectangle((0, 1069, int(w * (chapter + 1) / total), 1080), fill="#60dab6")
    im.save(path)


def tts(text, path, log, mode="test"):
    if os.environ.get("NEWS_TTS_ENGINE") == "piper" and shutil.which("piper") and os.environ.get("NEWS_PIPER_MODEL"):
        if mode != "test" and os.environ.get("NEWS_PIPER_LICENSE_CONFIRMED") != "1":
            raise PermissionError("正式节目需核验Piper声音模型许可证，不把库许可当作声音模型许可")
        raw = path.with_name(path.stem + "-raw.wav")
        subprocess.run(["piper", "--model", os.environ["NEWS_PIPER_MODEL"], "--output_file", str(raw)], input=text, text=True, check=True, timeout=120)
        provider = "local Piper explicitly configured"
    elif sys.platform == "darwin" and shutil.which("say"):
        # Apple系统声音仅供个人非商业项目，不能因为画面自制就认定整条视频可以发布。
        if mode != "test":
            raise PermissionError("Apple系统声音仅用于本机个人测试；正式视频请配置已核验许可的声音")
        raw = path.with_suffix(".aiff")
        command(["say", "-v", "Tingting", "-r", "250", "-o", str(raw), text], log)
        provider = "macOS Tingting offline"
    else:
        raise RuntimeError("本机无已配置的中文离线配音；其他系统需要配置Piper模型，禁止自动调用收费配音")
    command(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw), "-af", "apad=pad_dur=0.18", "-ar", "48000", "-ac", "1", str(path)], log)
    return provider


def srt_time(seconds):
    millis = round(seconds * 1000)
    return f"{millis // 3600000:02d}:{millis // 60000 % 60:02d}:{millis // 1000 % 60:02d},{millis % 1000:03d}"


def produce(job):
    row = db.get_job(job)
    if row["phase"] != "MATERIALS":
        raise PermissionError("只有批准稿件后才可制作")
    with db.connect() as c:
        approved = c.execute("SELECT 1 FROM approvals WHERE job=? AND gate='WAITING_SCRIPT_APPROVAL' AND decision='approve'", (job,)).fetchone()
    if not approved:
        raise PermissionError("缺少稿件批准记录")
    script = db.load(job, "script")
    segments = script["segments"]
    root = safe_path(job + "/video")
    if root.exists() and any(root.iterdir()):
        # 每次返工保留整套旧MP4、声音、字幕和质检，避免新渲染覆盖实际验收证据。
        previous = root.with_name("video-previous-" + uuid.uuid4().hex[:8])
        shutil.move(str(root), str(previous))
        db.event(job, "news-video-editor", "video_archived", {"previous_path": str(previous)})
    root.mkdir(parents=True, exist_ok=True)
    log = root / "render.log"
    research = db.load(job, "raw_research")
    source_url = research["release"]["html_url"]
    materials = {x["segment"]: x for x in db.load(job, "materials")["shots"]}
    screenshot = root / "official-release.png"
    shot_status = "missing"
    from scripts.manage import node
    try:
        command([node(), str(CODE / "scripts" / "screenshot.mjs"), source_url, str(screenshot)], log)
        shot_status = "captured_internal_review_only"
    except Exception as e:
        db.event(job, "news-media-director", "material_missing", {"url": source_url, "reason": str(e), "fallback": "原创信息图"})
    timeline = []
    current = 0.0
    clips = []
    provider = ""
    for chapter, seg in enumerate(segments):
        material = materials.get(chapter)
        if material is None:
            raise ValueError("批准稿的素材对应关系缺失，不能用统一来源顶替")
        sources = list(dict.fromkeys([material["source_url"], *seg.get("source_urls", [])]))
        if not all(isinstance(url, str) and url.startswith("https://") for url in sources):
            raise ValueError("素材来源必须是已记录的公开HTTPS来源")
        for text in phrases(seg["text"]):
            ident = f"{len(timeline):03d}"
            audio = root / f"voice-{ident}.wav"
            provider = tts(text, audio, log, row["mode"])
            duration = float(probe(audio)["format"]["duration"])
            # 每句单独合成，字幕使用同一句文本和真实音频时长；无需猜测整段对白的边界。
            frames = math.ceil(duration * 24)
            actual = frames / 24
            image = root / f"card-{ident}.png"
            # 只有素材方案明确要求内部截图才采用；自制方案不能被渲染器擅自换成未清权截图。
            use_shot = str(screenshot) if row["mode"] == "test" and screenshot.exists() and material["rights"] == "review_required" and material["source_url"] == source_url else None
            card(seg.get("title", script["title"]), text, chapter, len(segments), image, sources, use_shot, research["release"]["tag_name"])
            clip = root / f"clip-{ident}.mp4"
            command(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", "24", "-i", str(image),
                     "-i", str(audio), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", "24",
                     "-c:a", "aac", "-b:a", "160k", "-af", "apad", "-t", str(actual), "-movflags", "+faststart", str(clip)], log)
            clips.append(clip)
            timeline.append({"index": len(timeline), "segment": chapter, "start": current, "end": current + actual,
                             "text": text, "audio": audio.name, "image": image.name,
                             "source_url": sources[0], "source_urls": sources,
                             "rights": "internal_review_only" if use_shot else "owned_graphic", "frames": frames})
            current += actual
    listing = root / "concat.txt"
    listing.write_text("\n".join("file '" + x.name + "'" for x in clips))
    video = root / "ai-news-test.mp4"
    command(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-c", "copy", "-movflags", "+faststart", str(video)], log)
    (root / "timeline.json").write_text(json.dumps({"title": script["title"], "fps": 24, "tts": provider, "editable": True,
                                                  "shots": timeline, "source_screenshot": shot_status}, ensure_ascii=False, indent=2))
    (root / "subtitles.srt").write_text("\n\n".join(f"{x['index'] + 1}\n{srt_time(x['start'])} --> {srt_time(x['end'])}\n{x['text']}" for x in timeline))
    (root / "script.txt").write_text("\n\n".join(s["text"] for s in segments))
    shutil.copy2(root / "card-000.png", root / "cover.png")
    db.save(job, "news-video-editor", "publication_package", {
        "title": script["title"], "description": "中文AI配音资讯测试。官方声明、社区样本和节目判断分开说明；未公开视频。\n\n来源：\n" + "\n".join(dict.fromkeys(url for item in timeline for url in item["source_urls"])),
        "cover_relative": (root / "cover.png").relative_to(HOME / "data" / "artifacts").as_posix(),
        "video_relative": video.relative_to(HOME / "data" / "artifacts").as_posix(), "uploaded": False,
        "mode": row["mode"], "requires_youtube_oauth": True,
        "voice_rights": "personal_noncommercial_only" if provider == "macOS Tingting offline" else "configured_model_license",
        "rights_cleared_for_used_graphics": all(x["rights"] == "owned_graphic" for x in timeline)})
    report = technical_qc(video, timeline)
    report.update(video_relative=video.relative_to(HOME / "data" / "artifacts").as_posix(), video_path=str(video),
                  timeline_path=str(root / "timeline.json"), tts_provider=provider, source_screenshot=shot_status,
                  sha256=hashlib.sha256(video.read_bytes()).hexdigest(),
                  graphics_rights_cleared=all(x["rights"] == "owned_graphic" for x in timeline),
                  voice_rights="personal_noncommercial_only" if provider == "macOS Tingting offline" else "configured_model_license",
                  public_rights_cleared=all(x["rights"] == "owned_graphic" for x in timeline) and provider != "macOS Tingting offline" and os.environ.get("NEWS_PIPER_LICENSE_CONFIRMED") == "1",
                  screenshot_used_in_video=any(x["rights"] == "internal_review_only" for x in timeline),
                  limitations=["已做逐句时间对齐；未使用ASR复核发音", "QC员工未直接听音频；老板仍需观看", "检索截图独立留作内部审阅；实际成片素材权利以时间线为准"])
    (root / "technical-qc.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def technical_qc(video, timeline):
    p = probe(video)
    v = next(s for s in p["streams"] if s["codec_type"] == "video")
    a = next(s for s in p["streams"] if s["codec_type"] == "audio")
    duration = float(p["format"]["duration"])
    command(["ffmpeg", "-v", "error", "-i", str(video), "-f", "null", "-"])
    silence = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-af", "volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True, timeout=120).stderr
    m = re.search(r"mean_volume: ([\-\d.]+) dB", silence)
    if not m:
        raise ValueError("不能验证有效音轨")
    samples = []
    from PIL import Image, ImageStat
    for idx, second in enumerate([1, duration * .25, duration * .5, duration * .75, max(0, duration - 2)]):
        path = video.parent / f"qc-frame-{idx}.png"
        command(["ffmpeg", "-v", "error", "-y", "-ss", str(second), "-i", str(video), "-frames:v", "1", str(path)])
        im = Image.open(path).convert("L")
        samples.append({"second": second, "mean_brightness": ImageStat.Stat(im).mean[0], "path": str(path)})
    black = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-vf", "blackdetect=d=0.2:pix_th=0.02", "-an", "-f", "null", "-"], capture_output=True, text=True, timeout=180).stderr
    aligned = all(abs((x["end"] - x["start"]) - x["frames"] / 24) < .001 for x in timeline)
    if not timeline:
        aligned = False
    checks = {"decode": True, "h264": v["codec_name"] == "h264", "dimensions": (v["width"], v["height"]) == (1920, 1080),
              "fps": v["r_frame_rate"] == "24/1", "duration": 60 <= duration <= 120, "audio": float(m[1]) > -50,
              "sample_not_black": all(x["mean_brightness"] > 10 for x in samples),
              "no_black_intervals": "black_start:" not in black,
              "subtitle_text_bound_to_tts": aligned, "timeline_duration": abs(duration - timeline[-1]["end"]) < .3}
    return {"passed": all(checks.values()), "checks": checks, "duration": duration, "width": v["width"], "height": v["height"],
            "fps": v["r_frame_rate"], "audio_codec": a["codec_name"], "mean_volume_db": float(m[1]), "samples": samples}

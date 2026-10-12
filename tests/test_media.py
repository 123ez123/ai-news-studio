import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from studio.video import phrases, srt_time, probe, command
from unittest.mock import patch
from studio import video
from studio.research import fetch


class MediaTests(unittest.TestCase):
    def test_system_voice_cannot_enter_production_video(self):
        with patch.object(video.sys, "platform", "darwin"), patch.object(video.shutil, "which", return_value="say"), patch.dict(video.os.environ, {"NEWS_TTS_ENGINE": "system"}), patch.object(video, "command") as command_mock:
            with self.assertRaises(PermissionError):
                video.tts("正式节目", Path("unused.wav"), None, "production")
            command_mock.assert_not_called()
    def test_subtitle_chunks_preserve_narration(self):
        text = "官方发布了更新。这是官方声明，不能当成全部功能都经过实测。我们保留原始来源！"
        self.assertEqual("".join(phrases(text)), text)

    def test_srt_boundary(self):
        self.assertEqual(srt_time(61.235), "00:01:01,235")

    def test_private_urls_are_denied_before_network(self):
        for url in ["http://127.0.0.1:3188", "file:///etc/passwd", "https://192.168.1.1", "https://example.com", "https://user@api.github.com"]:
            with self.assertRaises(PermissionError):
                fetch(url)

    def test_mcp_handshake_has_only_company_tools(self):
        root = Path(__file__).resolve().parents[1]
        message = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
        r = subprocess.run([sys.executable, str(root / "studio" / "mcp_employee.py")], input=message, capture_output=True, text=True, check=True)
        names = {x["name"] for x in json.loads(r.stdout)["result"]["tools"]}
        self.assertEqual(len(names), 6)
        self.assertNotIn("terminal", names)
        self.assertNotIn("publish", names)

    def test_real_ffmpeg_component_without_paid_api(self):
        import shutil
        if not shutil.which("ffmpeg"):
            self.skipTest("FFmpeg未安装")
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "sample.mp4"
            command(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=24:d=2",
                     "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(file)])
            p = probe(file)
            self.assertEqual(p["streams"][0]["codec_name"], "h264")
            self.assertEqual(p["streams"][1]["codec_type"], "audio")
            self.assertAlmostEqual(float(p["format"]["duration"]), 2, delta=.1)
            command(["ffmpeg", "-v", "error", "-i", str(file), "-f", "null", "-"])

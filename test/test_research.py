# SPDX-License-Identifier: MIT
"""Offline tests. All inputs are synthetic and temporary."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import research


class Research(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.library = self.base / "library"
        self.notes = self.base / "test vault"
        self.movie = self.base / "clip 01.mp4"

    def make_movie(self):
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
                        "-i", "testsrc2=size=160x90:rate=10:duration=3",
                        "-c:v", "libx264", str(self.movie)], check=True)

    def cli(self, items, *options):
        proc = subprocess.run([sys.executable, "-I", str(ROOT/"scripts"/"research.py"),
                               "--out", str(self.library), "--notes", str(self.notes),
                               "--stdin", *options], input=json.dumps(items)+"\n",
                              text=True, capture_output=True, timeout=40)
        return proc.returncode, [json.loads(line) for line in proc.stdout.splitlines()
                                 if json.loads(line)["state"] != "busy"]

    def test_batch_reuse_and_personal_notes(self):
        self.make_movie()
        other = self.base / "different name.mp4"
        shutil.copyfile(self.movie, other)
        code, events = self.cli(["https://example.org/not-a-post", str(self.movie), str(other)], "--asr")
        self.assertEqual(code, 1)
        self.assertEqual([e["state"] for e in events], ["failed", "ready", "reused"])
        folder = Path(events[1]["folder"])
        self.assertEqual(events[2]["folder"], str(folder))
        self.assertEqual(len(list(self.library.glob("*/video.mp4"))), 1)
        record = json.loads((folder / "analysis.json").read_text())
        self.assertEqual(record["transcription"]["status"], "no_audio")
        self.assertEqual(record["sha256"], research.digest(folder / "video.mp4"))
        self.assertTrue(record["acquired"].endswith("+00:00"))
        self.assertEqual(len(record["frames"]), 2)
        for point in record["frames"]:
            self.assertTrue((folder / point["frame"]).is_file())
        card, = self.notes.glob("*.md")
        self.assertIn((folder / "video.mp4").as_uri(), card.read_text())
        (folder / "frame-01.jpg").unlink()
        card.write_text("Personal annotation")
        (folder / "research.md").write_text("Edited locally")
        self.assertEqual(self.cli([str(self.movie)])[0], 0)
        self.assertEqual(card.read_text(), "Personal annotation")
        self.assertEqual((folder / "research.md").read_text(), "Edited locally")
        self.assertTrue((folder / "frame-01.jpg").is_file())
        (folder / "video.mp4").write_bytes(b"broken")
        self.assertEqual(self.cli([str(self.movie)])[1][0]["state"], "ready")
        self.assertEqual(len(list(self.notes.glob("*.md"))), 2)
        self.assertEqual(card.read_text(), "Personal annotation")

    def test_disconnected_vault_does_not_prevent_download(self):
        self.make_movie()
        code, events = self.cli([str(self.movie)], "--existing-notes")
        self.assertEqual(code, 0)
        self.assertFalse(self.notes.exists())
        self.assertTrue((Path(events[0]["folder"])/"research.md").is_file())
        self.assertIn("Obsidian", events[0]["message"])

    def test_bad_media_and_batch_size(self):
        self.movie.write_bytes(b"not a movie")
        self.assertEqual(self.cli([str(self.movie)])[0], 1)
        self.assertEqual(self.cli(["invalid"]*11)[0], 2)
        self.assertFalse(list(self.library.glob("*/video.mp4")))
        self.assertFalse(list(self.library.glob(".incoming-*")))

    def test_caption_formats_and_title(self):
        research.write_captions(self.base, [{"start":59.9998,"end":62.12,"text":"hello"}])
        self.assertIn("00:01:00,000 --> 00:01:02,120", (self.base/"captions.srt").read_text())
        self.assertIn("WEBVTT\n\n00:01:00.000", (self.base/"captions.vtt").read_text())
        self.assertIn("hello", (self.base/"transcript.txt").read_text())
        self.assertNotRegex(research.plain("![[bad]]\n<img src='x'> #a"), r"[\[\]\n<>#]")

    def test_extractors_recognize_single_post_formats_offline(self):
        from yt_dlp.extractor import gen_extractor_classes
        examples = {
            "youtube":"www.youtube.com/watch?v=aB3dEfg_hI-",
            "instagram":"www.instagram.com/reel/aB3dE/",
            "facebook":"www.facebook.com/reel/123456789",
            "tiktok":"www.tiktok.com/@creator/video/1234567890123456789",
            "x":"x.com/user/status/123456789",
            "vimeo":"vimeo.com/123456",
            "bluesky":"bsky.app/profile/user.example/post/3abc345678912",
            "reddit":"www.reddit.com/r/test/comments/ab345/",
            "bilibili":"www.bilibili.com/video/BV1234567890/?p=3"
        }
        extractors = list(gen_extractor_classes())
        for platform, sample in examples.items():
            with self.subTest(platform=platform):
                choices = research.EXTRACTORS[platform].lower().split(",")
                self.assertTrue(any(cls.IE_NAME.lower() in choices and cls.suitable("https://"+sample)
                                    for cls in extractors))

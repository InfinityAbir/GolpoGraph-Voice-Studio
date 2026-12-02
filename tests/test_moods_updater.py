import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from golpograph import storyfolder, updater
from golpograph.mock_engine import start_mock_engine
from golpograph.moods import split_sentences, suggest_moods
from golpograph.server import create_server
from golpograph.text import strip_mood_tags
from tests.test_server import jreq


class MoodTests(unittest.TestCase):
    def test_tags_sad_and_leaves_neutral_sentences(self):
        text = "আমি আজ বাজারে গিয়েছিলাম। দোকানে অনেক ভিড় ছিল। বাবার মৃত্যুর খবর শুনে আমি কেঁদে ফেললাম।"
        result = suggest_moods(text)
        self.assertEqual(result["counts"], {"sad": 1})
        self.assertIn("[sad] বাবার মৃত্যুর", result["text"])
        self.assertTrue(result["text"].startswith("আমি আজ বাজারে"))

    def test_only_documented_tags_are_used(self):
        filler = "দিনটা সাধারণ ছিল। আমরা ঘরে বসে ছিলাম। বাইরে বৃষ্টি পড়ছিল। "
        cues = ["সে হেসে উঠল।", "অবশেষে আমরা জিতলাম, কী আনন্দ!", "মা ফিসফিস করে বললেন, চুপ করো।",
                "বাবা দীর্ঘশ্বাস ফেললেন।", "সবাই কাঁদছিল, শোকে পাথর।"]
        text = " ".join(filler + c for c in cues)
        result = suggest_moods(text)
        self.assertTrue(set(result["counts"]) <= {"sad", "excited", "whispers", "laughs", "sighs"})
        self.assertEqual(set(result["counts"]), {"laughs", "excited", "whispers", "sighs", "sad"})

    def test_headings_and_existing_tags_are_untouched(self):
        text = "গল্প ১: মাঝরাতে কান্নার শব্দ\nপর্ব ২: দুঃখের দিন\n\n[excited] সে কাঁদছে আর দুঃখে ভেঙে পড়ছে।"
        result = suggest_moods(text)
        self.assertEqual(result["added"], 0)
        self.assertIn("গল্প ১: মাঝরাতে কান্নার শব্দ\n", result["text"])

    def test_hand_tagged_script_is_skipped(self):
        text = "[sad] এক। [sad] দুই। [excited] তিন। বাবা মারা গেলেন, সবাই কাঁদল।"
        result = suggest_moods(text)
        self.assertEqual(result["skipped"], "already_tagged")
        self.assertEqual(result["text"], text)

    def test_density_and_spacing_limits(self):
        text = " ".join(["সে কাঁদল।"] * 30)
        result = suggest_moods(text)
        self.assertLessEqual(result["added"], 10)
        self.assertNotIn("[sad] [sad]", result["text"])

    def test_dialogue_is_not_cut_inside_quotes(self):
        line = '"বড় ভাই, মা একা! আমরা কী করব?"—বাবার দাফনের পর সবাই কাঁদল। পরদিন সকাল হলো।'
        parts = split_sentences(line)
        self.assertEqual(parts[0], '"বড় ভাই, মা একা! আমরা কী করব?"—বাবার দাফনের পর সবাই কাঁদল।')
        self.assertEqual("".join(parts), line)
        self.assertIn('[sad] "বড় ভাই', suggest_moods(line)["text"])

    def test_text_is_preserved_when_tags_are_removed(self):
        original = "প্রথম লাইন আছে।\n\n\"মা কাঁদছেন\"—বাবা মারা যাওয়ার পর।\nশেষ।"
        tagged = suggest_moods(original)["text"]
        self.assertEqual(strip_mood_tags(tagged).strip(), original.strip())

    def test_strip_mood_tags(self):
        self.assertEqual(strip_mood_tags("[sad] আমি দুঃখিত। [whispers] চুপ।"), "আমি দুঃখিত। চুপ।")
        self.assertEqual(strip_mood_tags("কোনো ট্যাগ নেই [ref]"), "কোনো ট্যাগ নেই [ref]")


class StoryFolderTests(unittest.TestCase):
    def test_scan_orders_parts_and_flags_existing_mp3(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "voice.txt").write_text("এক", encoding="utf-8")
            (d / "voice3.txt").write_text("তিন", encoding="utf-8")
            (d / "voice2.txt").write_text("দুই", encoding="utf-8")
            (d / "voice2.mp3").write_bytes(b"x")
            (d / "notes.txt").write_text("ignored", encoding="utf-8")
            out = storyfolder.scan(str(d))
            self.assertEqual([p["part"] for p in out["parts"]], [1, 2, 3])
            self.assertEqual([p["has_mp3"] for p in out["parts"]], [False, True, False])

    def test_scan_rejects_relative_and_missing_folders(self):
        with self.assertRaises(ValueError):
            storyfolder.scan("relative/path")
        with self.assertRaises(ValueError):
            storyfolder.scan(str(Path(tempfile.gettempdir()) / "definitely-not-here-xyz"))

    def test_save_never_overwrites_without_permission_and_strips_tags(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as src:
            d = Path(tmp)
            mp3 = Path(src) / "a.mp3"
            mp3.write_bytes(b"NEW")
            (d / "voice.mp3").write_bytes(b"OLD")
            res = storyfolder.save_voices(str(d), [{"index": 1, "mp3": mp3, "text": "[sad] আমি দুঃখিত।"},
                                                   {"index": 2, "mp3": mp3, "text": "[whispers] দ্বিতীয়।"}])
            self.assertEqual((d / "voice.mp3").read_bytes(), b"OLD")
            self.assertEqual((d / "voice2.mp3").read_bytes(), b"NEW")
            self.assertEqual((d / "voice.txt").read_text(encoding="utf-8"), "আমি দুঃখিত।\n")
            self.assertEqual([f["mp3_status"] for f in res["files"]], ["kept_existing", "written"])
            storyfolder.save_voices(str(d), [{"index": 1, "mp3": mp3, "text": "x"}], overwrite=True)
            self.assertEqual((d / "voice.mp3").read_bytes(), b"NEW")

    def test_existing_scripts_txt_is_not_duplicated(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as src:
            d = Path(tmp)
            mp3 = Path(src) / "a.mp3"
            mp3.write_bytes(b"N")
            (d / "scripts.txt").write_text("মূল লেখা", encoding="utf-8")
            storyfolder.save_voices(str(d), [{"index": 1, "mp3": mp3, "text": "অন্য"}])
            self.assertFalse((d / "voice.txt").exists())
            self.assertEqual((d / "scripts.txt").read_text(encoding="utf-8"), "মূল লেখা")


def make_repo_zip(files: dict[str, str], prefix="GolpoGraph-Voice-Studio-main/") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, content in files.items():
            z.writestr(prefix + name, content)
    return buf.getvalue()


class UpdaterTests(unittest.TestCase):
    def test_version_parsing(self):
        self.assertGreater(updater.parse_version("1.10.0"), updater.parse_version("1.9.9"))
        self.assertEqual(updater.version_from_source('__version__ = "2.3.4"\n'), "2.3.4")

    def test_zip_check_reports_available_only_when_newer(self):
        with tempfile.TemporaryDirectory() as tmp:
            for latest, expected in (("99.0.0", True), ("0.0.1", False)):
                fetch = lambda url, limit, v=latest: f'__version__ = "{v}"\n'.encode()
                info = updater.check(Path(tmp), fetch)
                self.assertEqual(info["method"], "zip")
                self.assertIs(info["available"], expected)

    def test_check_never_raises_when_offline(self):
        def boom(url, limit):
            raise updater.UpdateError("offline")
        with tempfile.TemporaryDirectory() as tmp:
            info = updater.check(Path(tmp), boom)
        self.assertEqual(info["error"], "offline")
        self.assertFalse(info["available"])

    def test_apply_zip_replaces_program_files_and_keeps_user_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "outputs").mkdir()
            (root / "outputs" / "keep.wav").write_bytes(b"audio")
            (root / "voice.txt").write_text("my script", encoding="utf-8")
            data = make_repo_zip({
                "golpograph/__init__.py": '__version__ = "9.9.9"\n',
                "README.md": "new readme",
                "outputs/evil.wav": "x",          # not whitelisted
                "voice.txt": "overwritten?",      # not whitelisted
                "../escape.txt": "x",
            })
            written = updater.apply_zip(root, data)
            self.assertEqual(written, 2)
            self.assertIn("9.9.9", (root / "golpograph" / "__init__.py").read_text())
            self.assertEqual((root / "outputs" / "keep.wav").read_bytes(), b"audio")
            self.assertFalse((root / "outputs" / "evil.wav").exists())
            self.assertEqual((root / "voice.txt").read_text(encoding="utf-8"), "my script")
            self.assertFalse((root.parent / "escape.txt").exists())

    def test_apply_zip_rejects_foreign_or_broken_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(updater.UpdateError):
                updater.apply_zip(Path(tmp), b"not a zip")
            with self.assertRaises(updater.UpdateError):
                updater.apply_zip(Path(tmp), make_repo_zip({"README.md": "x"}))  # no golpograph/__init__.py

    def test_downloads_only_from_github_over_https(self):
        for url in ("http://raw.githubusercontent.com/x/y", "https://evil.example.com/x", "file:///etc/passwd"):
            with self.assertRaises(updater.UpdateError):
                updater._http_get(url, 10)


class FolderAndUpdateEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.engine = start_mock_engine()
        cls.server = create_server("127.0.0.1", 0, Path(cls.tmp.name), demo_url=cls.engine.url)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.engine.shutdown()
        cls.tmp.cleanup()

    def test_auto_mood_endpoint(self):
        text = "বাবার মৃত্যুর পর মা কাঁদলেন।"
        status, data = jreq(self.port, "POST", "/api/auto-mood", {"text": text})
        self.assertEqual(status, 200)
        self.assertEqual(data["added"], 0)  # [sad] is off unless asked for (it slows the voice)
        status, data = jreq(self.port, "POST", "/api/auto-mood", {"text": text, "include_sad": True})
        self.assertEqual(data["added"], 1)
        self.assertIn("[sad]", data["text"])

    def test_folder_scan_endpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(jreq(self.port, "POST", "/api/folder/scan", {"folder": folder})[0], 400)
            (Path(folder) / "voice.txt").write_text("প্রথম পর্ব", encoding="utf-8")
            status, data = jreq(self.port, "POST", "/api/folder/scan", {"folder": folder})
            self.assertEqual(status, 200)
            self.assertEqual(data["parts"][0]["text"], "প্রথম পর্ব")

    def test_update_endpoints_and_restart_guard(self):
        status, info = jreq(self.port, "GET", "/api/update")
        self.assertEqual(status, 200)
        self.assertIn("current", info)
        self.assertFalse(info["can_restart"])
        self.assertEqual(jreq(self.port, "POST", "/api/restart", {})[0], 400)  # no argv in tests: must not exit the test run

    def test_update_apply_reports_errors_without_crashing(self):
        with mock.patch("golpograph.updater.apply", side_effect=updater.UpdateError("nope")):
            status, data = jreq(self.port, "POST", "/api/update/apply", {})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"], "nope")


if __name__ == "__main__":
    unittest.main()


class SadTagOptionTests(unittest.TestCase):
    TEXT = "\n".join(
        ["সে খুব ভয় পেয়ে কাঁদতে লাগল, কান্নায় তার বুক ভেঙে যাচ্ছিল।"]
        + ["আজ আবহাওয়া ভালো ছিল এবং সবাই কাজে গেল।"] * 4
        + ["সে খুব দুঃখ পেল এবং চোখের জল ফেলল।"]
        + ["আজ আবহাওয়া ভালো ছিল এবং সবাই কাজে গেল।"] * 4
    )

    def test_sad_can_be_excluded(self):
        allowed = suggest_moods(self.TEXT, allow=("excited", "whispers", "laughs", "sighs"))
        self.assertNotIn("[sad]", allowed["text"])

    def test_sad_still_available_by_default(self):
        self.assertIn("[sad]", suggest_moods(self.TEXT)["text"])

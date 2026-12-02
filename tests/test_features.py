import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from golpograph.export import mp3_available
from golpograph.mock_engine import start_mock_engine
from golpograph.server import create_server
from golpograph.subtitles import build_cues, to_srt, to_vtt
from golpograph.text import apply_pronunciations, clean_pronunciations
from tests.test_server import jreq, request


class PronunciationTests(unittest.TestCase):
    def test_whole_word_case_insensitive_and_bengali(self):
        entries = clean_pronunciations([{"from": "AI", "to": "এ আই"}, {"from": "YouTube", "to": "ইউটিউব"}])
        out = apply_pronunciations("Today AI and ai help youtube, but MAIN stays. টেক AI।", entries)
        self.assertIn("এ আই and এ আই help ইউটিউব", out)
        self.assertIn("MAIN", out)
        self.assertIn("টেক এ আই।", out)

    def test_longest_phrase_wins_and_no_rescan(self):
        entries = clean_pronunciations([{"from": "AI", "to": "A I"}, {"from": "AI tools", "to": "এআই টুল"}])
        self.assertEqual(apply_pronunciations("AI tools and AI", entries), "এআই টুল and A I")

    def test_does_not_cut_inside_bengali_words(self):
        entries = clean_pronunciations([{"from": "গল্প", "to": "X"}])
        self.assertEqual(apply_pronunciations("গল্পগ্রাফ গল্প", entries), "গল্পগ্রাফ X")

    def test_validation(self):
        with self.assertRaises(ValueError):
            clean_pronunciations("nope")
        self.assertEqual(clean_pronunciations([{"from": "a", "to": "b"}, {"from": "A", "to": "c"}, {"from": "", "to": "x"}]),
                         [{"from": "a", "to": "b"}])
        with self.assertRaises(ValueError):
            clean_pronunciations([{"from": "x" * 200, "to": "y"}])


class SubtitleTests(unittest.TestCase):
    SEGMENTS = [{"text": "[excited] হ্যালো বন্ধুরা! আজকের গল্পটা ছোট।", "start": 0.0, "end": 4.0},
                {"text": "Second chunk here.", "start": 4.5, "end": 6.0}]

    def test_cues_cover_segments_in_order_and_strip_tags(self):
        cues = build_cues(self.SEGMENTS)
        self.assertEqual(len(cues), 3)
        self.assertNotIn("excited", cues[0]["text"])
        self.assertAlmostEqual(cues[0]["start"], 0.0)
        self.assertAlmostEqual(cues[1]["end"], 4.0)
        self.assertEqual(cues[2]["start"], 4.5)
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a["end"], b["start"] + 1e-6)

    def test_srt_and_vtt_format(self):
        srt = to_srt(self.SEGMENTS)
        self.assertTrue(srt.startswith("1\n00:00:00,000 --> "))
        self.assertIn("00:00:06,000", srt)
        vtt = to_vtt(self.SEGMENTS)
        self.assertTrue(vtt.startswith("WEBVTT"))
        self.assertIn("00:00:04.500", vtt)

    def test_long_sentence_is_split(self):
        text = " ".join(["শব্দ"] * 60)
        cues = build_cues([{"text": text, "start": 0, "end": 30}])
        self.assertGreater(len(cues), 1)
        self.assertTrue(all(len(c["text"]) <= 90 for c in cues))


class FeatureServerTests(unittest.TestCase):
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

    def generate(self, text, **extra):
        status, data = jreq(self.port, "POST", "/api/generate",
                            {"url": self.engine.url, "text": text, "voice": "Ahana", "lang": "bn", "pause_ms": 100,
                             "max_chars": 300, **extra})
        self.assertEqual(status, 202, data)
        deadline = time.time() + 30
        while time.time() < deadline:
            job = jreq(self.port, "GET", f"/api/jobs/{data['job_id']}")[1]
            if job["status"] != "running":
                self.assertEqual(job["status"], "done", job)
                return job
            time.sleep(0.1)
        self.fail("job timeout")

    def test_take_has_segments_and_serves_subtitles(self):
        job = self.generate("প্রথম অনুচ্ছেদ।\n\nদ্বিতীয় অনুচ্ছেদ।", title="Scene A")
        takes = jreq(self.port, "GET", "/api/takes")[1]["takes"]
        take = next(t for t in takes if t["filename"] == job["filename"])
        self.assertTrue(take["has_subtitles"])
        self.assertEqual(take["title"], "Scene A")
        status, headers, srt = request(self.port, "GET", f"/api/subtitles/{job['filename']}")
        self.assertEqual(status, 200)
        self.assertIn("-->", srt.decode("utf-8"))
        self.assertIn("attachment", dict((k.lower(), v) for k, v in headers)["content-disposition"])
        self.assertEqual(request(self.port, "GET", f"/api/subtitles/{job['filename']}?format=vtt")[2][:6], b"WEBVTT")
        self.assertEqual(request(self.port, "GET", "/api/subtitles/nope.wav")[0], 404)
        self.assertEqual(request(self.port, "GET", "/api/subtitles/..%2f..%2fx.wav")[0], 404)

    def test_dictionary_roundtrip_and_validation(self):
        self.assertEqual(jreq(self.port, "GET", "/api/pronunciations")[1]["entries"], [])
        status, data = jreq(self.port, "POST", "/api/pronunciations", {"entries": [{"from": "AI", "to": "এ আই"}]})
        self.assertEqual(status, 200)
        self.assertEqual(jreq(self.port, "GET", "/api/pronunciations")[1]["entries"], [{"from": "AI", "to": "এ আই"}])
        self.assertEqual(jreq(self.port, "POST", "/api/pronunciations", {"entries": "bad"})[0], 400)
        jreq(self.port, "POST", "/api/pronunciations", {"entries": []})

    def test_dictionary_changes_spoken_text_but_not_subtitles(self):
        jreq(self.port, "POST", "/api/pronunciations", {"entries": [{"from": "AI", "to": "এ আই"}]})
        try:
            job = self.generate("আজ AI নিয়ে কথা।")
            meta = json.loads((Path(self.tmp.name) / job["filename"]).with_suffix(".json").read_text(encoding="utf-8"))
            self.assertIn("AI", meta["segments"][0]["text"])
        finally:
            jreq(self.port, "POST", "/api/pronunciations", {"entries": []})

    def test_project_lifecycle_and_story_export(self):
        status, project = jreq(self.port, "POST", "/api/projects", {"name": "মমতাদি"})
        self.assertEqual(status, 201)
        pid = project["id"]
        a = self.generate("প্রথম দৃশ্য।")
        b = self.generate("দ্বিতীয় দৃশ্য।")
        scenes = [
            {"id": "s1", "title": "One", "text": "প্রথম দৃশ্য।", "take": a["filename"]},
            {"id": "s2", "title": "Two", "text": "দ্বিতীয় দৃশ্য।", "take": b["filename"]},
        ]
        status, saved = jreq(self.port, "POST", f"/api/projects/{pid}", {"name": "মমতাদি", "scenes": scenes})
        self.assertEqual(status, 200, saved)
        self.assertEqual(len(jreq(self.port, "GET", f"/api/projects/{pid}")[1]["scenes"]), 2)
        listed = jreq(self.port, "GET", "/api/projects")[1]["projects"]
        self.assertTrue(any(p["id"] == pid and p["recorded"] == 2 for p in listed))

        status, exported = jreq(self.port, "POST", f"/api/projects/{pid}/export", {"gap_ms": 500})
        self.assertEqual(status, 200, exported)
        take = exported["take"]
        self.assertEqual(take["kind"], "story")
        self.assertTrue(take["has_subtitles"])
        da, db = a["duration_s"], b["duration_s"]
        self.assertAlmostEqual(take["duration_s"], da + db + 0.5, delta=0.05)
        srt = request(self.port, "GET", f"/api/subtitles/{take['filename']}")[2].decode("utf-8")
        self.assertEqual(srt.count("-->"), 2)

        # a scene without audio blocks the export with a clear message
        scenes.append({"id": "s3", "title": "Three", "text": "তৃতীয়।", "take": None})
        jreq(self.port, "POST", f"/api/projects/{pid}", {"scenes": scenes})
        status, err = jreq(self.port, "POST", f"/api/projects/{pid}/export", {})
        self.assertEqual(status, 400)
        self.assertIn("3", err["error"])

        self.assertEqual(jreq(self.port, "DELETE", f"/api/projects/{pid}")[0], 200)
        self.assertEqual(jreq(self.port, "GET", f"/api/projects/{pid}")[0], 404)

    def test_project_validation_and_bad_ids(self):
        self.assertEqual(jreq(self.port, "GET", "/api/projects/..%2f..%2fetc")[0], 404)
        self.assertEqual(jreq(self.port, "POST", "/api/projects/deadbeefdeadbeef", {"scenes": [{}]})[0], 404)
        pid = jreq(self.port, "POST", "/api/projects", {"name": "x"})[1]["id"]
        self.assertEqual(jreq(self.port, "POST", f"/api/projects/{pid}", {"scenes": []})[0], 400)
        # a take path can never escape the output folder
        status, doc = jreq(self.port, "POST", f"/api/projects/{pid}", {"scenes": [{"text": "x", "take": "../../evil.wav"}]})
        self.assertIsNone(doc["scenes"][0]["take"])

    @unittest.skipUnless(mp3_available(), "ffmpeg not installed")
    def test_mp3_export(self):
        job = self.generate("এমপিথ্রি পরীক্ষা।")
        status, headers, body = request(self.port, "GET", job["audio_url"] + "?format=mp3&download=1")
        self.assertEqual(status, 200)
        self.assertEqual(dict((k.lower(), v) for k, v in headers)["content-type"], "audio/mpeg")
        self.assertTrue(body[:3] == b"ID3" or body[:2] == b"\xff\xfb" or body[0] == 0xFF)
        self.assertEqual(jreq(self.port, "DELETE", f"/api/takes/{job['filename']}")[0], 200)

    def test_info_reports_mp3_capability(self):
        self.assertIn("mp3", jreq(self.port, "GET", "/api/info")[1])


if __name__ == "__main__":
    unittest.main()

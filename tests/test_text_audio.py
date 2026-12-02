import array
import math
import unittest

from golpograph.audio import SAMPLE_RATE, clean_pcm_chunk, pcm_duration, pcm_to_wav_bytes, silence, wav_duration
from golpograph.client import normalize_base_url, validate_base_url
from golpograph.text import split_script_into_chunks


def tone(seconds: float, amp: int = 8000, hz: float = 220.0) -> array.array:
    n = int(SAMPLE_RATE * seconds)
    return array.array("h", (int(amp * math.sin(2 * math.pi * hz * i / SAMPLE_RATE)) for i in range(n)))


class SplitScriptTests(unittest.TestCase):
    def test_empty_text_gives_no_chunks(self):
        self.assertEqual(split_script_into_chunks("  \n\n "), [])

    def test_short_paragraphs_stay_whole_and_flag_paragraph_end(self):
        chunks = split_script_into_chunks("Hello there.\n\nSecond paragraph here.")
        self.assertEqual(chunks, [("Hello there.", True), ("Second paragraph here.", True)])

    def test_long_paragraph_splits_on_sentences_bengali_danda(self):
        text = "আমি ভাত খাই। " * 30
        chunks = split_script_into_chunks(text, max_chars=100)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 100 for c, _ in chunks))
        self.assertEqual([flag for _, flag in chunks], [False] * (len(chunks) - 1) + [True])

    def test_single_oversized_sentence_is_split_on_words(self):
        text = " ".join(["word"] * 100)
        chunks = split_script_into_chunks(text, max_chars=50)
        self.assertTrue(all(len(c) <= 50 for c, _ in chunks))
        self.assertEqual(" ".join(c for c, _ in chunks), text)

    def test_max_chars_is_capped_to_server_limit(self):
        text = "a " * 3000
        chunks = split_script_into_chunks(text, max_chars=10_000)
        self.assertTrue(all(len(c) <= 4000 for c, _ in chunks))

    def test_tags_survive_chunking(self):
        chunks = split_script_into_chunks("[excited] হ্যালো বন্ধুরা!")
        self.assertEqual(chunks[0][0], "[excited] হ্যালো বন্ধুরা!")


class AudioTests(unittest.TestCase):
    def test_duration_and_silence(self):
        self.assertAlmostEqual(pcm_duration(len(silence(500))), 0.5, places=3)

    def test_wav_roundtrip(self):
        wav = pcm_to_wav_bytes(tone(0.5).tobytes())
        self.assertTrue(wav.startswith(b"RIFF"))
        import io, wave
        with wave.open(io.BytesIO(wav)) as wf:
            self.assertEqual((wf.getnchannels(), wf.getsampwidth(), wf.getframerate()), (1, 2, SAMPLE_RATE))
            self.assertAlmostEqual(wf.getnframes() / SAMPLE_RATE, 0.5, places=2)

    def test_clean_applies_fades_and_keeps_length(self):
        pcm = tone(1.0).tobytes()
        out = array.array("h")
        out.frombytes(clean_pcm_chunk(pcm, trim_trailing=False, suppress_mid=False))
        self.assertEqual(len(out) * 2, len(pcm))
        self.assertEqual(out[0], 0)
        self.assertLess(abs(out[-1]), 200)

    def test_trailing_burst_after_silence_is_removed(self):
        speech = tone(1.0)
        burst = tone(0.05, amp=9000)
        pcm = (speech + array.array("h", [0] * int(SAMPLE_RATE * 0.3)) + burst).tobytes()
        cleaned = clean_pcm_chunk(pcm)
        self.assertLess(len(cleaned), len(pcm) - int(SAMPLE_RATE * 0.04) * 2)

    def test_mid_pause_pop_is_removed(self):
        pop = tone(0.02, amp=9000)
        quiet = array.array("h", [0] * int(SAMPLE_RATE * 0.3))
        pcm = (tone(0.4) + quiet + pop + quiet + tone(0.4)).tobytes()
        out = array.array("h")
        out.frombytes(clean_pcm_chunk(pcm))
        start = int(SAMPLE_RATE * (0.4 + 0.3))
        self.assertEqual(max(abs(v) for v in out[start : start + int(SAMPLE_RATE * 0.02)]), 0)

    def test_tiny_input_is_returned_safely(self):
        self.assertEqual(clean_pcm_chunk(b"\x01"), b"")

    def test_wav_duration_of_missing_file(self):
        from pathlib import Path
        self.assertIsNone(wav_duration(Path("definitely-missing.wav")))


class UrlTests(unittest.TestCase):
    def test_normalize_adds_scheme_and_strips_slash(self):
        self.assertEqual(normalize_base_url(" abc.trycloudflare.com/ "), "https://abc.trycloudflare.com")

    def test_validate_rejects_credentials_and_link_local(self):
        for bad in ("https://user:pw@example.com", "http://169.254.169.254/latest", "ftp://example.com"):
            with self.assertRaises(ValueError, msg=bad):
                validate_base_url(bad)

    def test_validate_accepts_localhost_and_tunnel(self):
        self.assertEqual(validate_base_url("http://127.0.0.1:8080/"), "http://127.0.0.1:8080")
        self.assertEqual(validate_base_url("https://x.trycloudflare.com"), "https://x.trycloudflare.com")

    def test_empty_url_rejected(self):
        with self.assertRaises(ValueError):
            normalize_base_url("   ")


if __name__ == "__main__":
    unittest.main()

import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from ghost.stt import FasterWhisperSTT


class FakeWhisperModel:
    def __init__(self, *args, **kwargs):
        self.options = (args, kwargs)

    def transcribe(self, _audio, **kwargs):
        self.transcription_options = kwargs
        segments = [SimpleNamespace(text=" Halo "), SimpleNamespace(text=" Ghost! ")]
        return segments, SimpleNamespace(language="id")


class STTTests(unittest.TestCase):
    def test_uses_cpu_int8_and_returns_language_and_text(self):
        module = ModuleType("faster_whisper")
        module.WhisperModel = FakeWhisperModel
        with patch.dict(sys.modules, {"faster_whisper": module}):
            provider = FasterWhisperSTT("tiny", cpu_threads=2)
            result = provider._transcribe([0.0, 0.1])
        self.assertEqual((result.text, result.language), ("Halo Ghost!", "id"))
        self.assertEqual(provider._model.options[1]["device"], "cpu")
        self.assertEqual(provider._model.options[1]["compute_type"], "int8")
        self.assertEqual(provider._model.transcription_options["beam_size"], 2)
        self.assertFalse(provider._model.transcription_options["vad_filter"])
        self.assertIn("Indonesian or English", provider._model.transcription_options["initial_prompt"])


if __name__ == "__main__":
    unittest.main()

import io
import tempfile
import unittest
import wave
from pathlib import Path

from ghost.tts import PiperTTS, PiperVoice, _decode_wav


class TTSTests(unittest.TestCase):
    def test_decodes_mono_16_bit_pcm(self):
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(22050)
            wav.writeframes(b"\x01\x00" * 100)
        clip = _decode_wav(output.getvalue())
        self.assertEqual((clip.sample_rate, clip.channels, clip.sample_width), (22050, 1, 2))
        self.assertEqual(len(clip.pcm), 200)

    def test_rejects_noncommercial_voice_without_explicit_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "voice.onnx"
            model.write_bytes(b"placeholder")
            voices = {"id": PiperVoice(model, "CC BY-NC 4.0")}
            with self.assertRaisesRegex(ValueError, "non-commercial"):
                PiperTTS(voices)
            self.assertIsInstance(PiperTTS(voices, allow_noncommercial=True), PiperTTS)

    def test_requires_existing_model_and_license(self):
        with self.assertRaises(FileNotFoundError):
            PiperTTS({"id": PiperVoice(Path("/missing/voice.onnx"), "MIT")})
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "voice.onnx"
            model.write_bytes(b"placeholder")
            with self.assertRaisesRegex(ValueError, "license identifier"):
                PiperTTS({"id": PiperVoice(model, " ")})


if __name__ == "__main__":
    unittest.main()

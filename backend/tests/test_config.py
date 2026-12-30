import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ghost.config import Settings, load_local_env


class ConfigTests(unittest.TestCase):
    def test_selects_groq_defaults_without_exposing_a_key(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.voice_backend, "xiaozhi")
        self.assertEqual(
            settings.xiaozhi_ota_url,
            "https://api.tenclass.net/xiaozhi/ota/",
        )
        self.assertIsNone(settings.xiaozhi_device_id)
        self.assertEqual(settings.llm_provider, "groq")
        self.assertEqual(settings.llm_model, "openai/gpt-oss-20b")
        self.assertIsNone(settings.groq_api_key)
        self.assertEqual(settings.groq_url, "https://api.groq.com/openai/v1")
        self.assertTrue(settings.wake_word_enabled)

    def test_can_disable_local_wake_word(self):
        with patch.dict(os.environ, {"GHOST_WAKE_WORD_ENABLED": "false"}, clear=True):
            self.assertFalse(Settings.from_env().wake_word_enabled)

    def test_rejects_unsupported_provider(self):
        with patch.dict(os.environ, {"GHOST_LLM_PROVIDER": "unknown"}, clear=True):
            with self.assertRaisesRegex(ValueError, "GHOST_LLM_PROVIDER"):
                Settings.from_env()

    def test_rejects_unsupported_voice_backend(self):
        with patch.dict(os.environ, {"GHOST_VOICE_BACKEND": "unknown"}, clear=True):
            with self.assertRaisesRegex(ValueError, "GHOST_VOICE_BACKEND"):
                Settings.from_env()

    def test_loads_dotenv_without_overriding_shell_values(self):
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, ".env"), "w", encoding="utf-8") as env_file:
                env_file.write(
                    "GHOST_TEST_DOTENV=from-file\nGHOST_TEST_DOTENV_ONLY=file-value\n"
                )
            with patch.dict(os.environ, {"GHOST_TEST_DOTENV": "from-shell"}, clear=True):
                with patch.object(Path, "cwd", return_value=Path(directory)):
                    load_local_env()
                self.assertEqual(os.environ["GHOST_TEST_DOTENV"], "from-shell")
                self.assertEqual(os.environ["GHOST_TEST_DOTENV_ONLY"], "file-value")


if __name__ == "__main__":
    unittest.main()

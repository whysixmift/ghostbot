import unittest

from ghost.audio import _adaptive_voice_thresholds, _echo_aware_threshold, pcm16_rms


class AudioTests(unittest.TestCase):
    def test_pcm_rms_is_normalized_to_device_amplitude_range(self):
        self.assertAlmostEqual(pcm16_rms(b"\x00\x40" * 4), 0.5)
        self.assertEqual(pcm16_rms(b"\x00\x80"), 1.0)
        self.assertEqual(pcm16_rms(b""), 0.0)

    def test_rejects_misaligned_pcm(self):
        with self.assertRaises(ValueError):
            pcm16_rms(b"\x00")

    def test_interrupt_gate_rises_above_calibrated_speaker_echo(self):
        self.assertEqual(_echo_aware_threshold([0.04, 0.05, 0.06], 0.035), 0.10)
        self.assertEqual(_echo_aware_threshold([0.01, 0.015, 0.02], 0.035), 0.035)

    def test_voice_gate_adapts_to_background_noise_with_hysteresis(self):
        start, end = _adaptive_voice_thresholds(0.01, 0.015)
        self.assertAlmostEqual(start, 0.025)
        self.assertAlmostEqual(end, 0.018)
        self.assertLess(end, start)


if __name__ == "__main__":
    unittest.main()

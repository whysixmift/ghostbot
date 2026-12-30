import unittest

from ghost.protocol import ProtocolError, decode_message, encode_message


class ProtocolTests(unittest.TestCase):
    def test_device_motion_and_heartbeat_messages_are_accepted(self):
        motion = decode_message(
            '{"type":"motion","event":"tilt","direction":"left",'
            '"orientation":"sideways","roll":12.5,"pitch":-4.0}',
            incoming_from_device=True,
        )
        self.assertEqual(motion["event"], "tilt")
        self.assertEqual(
            decode_message('{"type":"ping","seq":4294967295}', incoming_from_device=True)["seq"],
            4294967295,
        )

    def test_rejects_oversized_and_unauthorized_messages(self):
        with self.assertRaises(ProtocolError):
            decode_message(" " * 257, incoming_from_device=True)
        with self.assertRaises(ProtocolError):
            decode_message('{"type":"command","command":"reboot"}', incoming_from_device=True)
        with self.assertRaises(ProtocolError):
            decode_message('{"type":"state","state":"idle","mood":"curious"}', incoming_from_device=True)
        with self.assertRaises(ProtocolError):
            decode_message(
                '{"type":"motion","event":[],"direction":"none",'
                '"orientation":"unknown","roll":0,"pitch":0}',
                incoming_from_device=True,
            )

    def test_rejects_nonfinite_values_and_unknown_expressions(self):
        with self.assertRaises(ProtocolError):
            decode_message(
                '{"type":"motion","event":"tilt","direction":"left",'
                '"orientation":"unknown","roll":NaN,"pitch":0}',
                incoming_from_device=True,
            )
        with self.assertRaises(ProtocolError):
            encode_message({"type": "expression", "expression": "run_arbitrary_code"})

    def test_firmware_payload_is_compact_and_bounded(self):
        encoded = encode_message({"type": "speech_frame", "amplitude": 0.42, "mood": "happy"})
        self.assertLessEqual(len(encoded.encode("utf-8")), 256)
        self.assertIn('"type":"speech_frame"', encoded)


if __name__ == "__main__":
    unittest.main()

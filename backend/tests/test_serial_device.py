import asyncio
import json
import queue
import unittest
from unittest.mock import patch

from ghost.serial_device import SerialDeviceLink


class FakeSerial:
    def __init__(self):
        self.incoming = queue.Queue()
        self.writes = []
        self.is_open = True

    def readline(self, _size):
        try:
            return self.incoming.get(timeout=0.05)
        except queue.Empty:
            return b""

    def write(self, data):
        self.writes.append(data)
        message = json.loads(data)
        if message["type"] == "hello":
            self.incoming.put(b'{"type":"hello_ack","version":1}\n')
        return len(data)

    def flush(self):
        pass

    def close(self):
        self.is_open = False


class SerialDeviceTests(unittest.IsolatedAsyncioTestCase):
    async def test_usb_handshake_state_and_motion(self):
        device = SerialDeviceLink("/dev/fake-esp", 115200)
        fake_serial = FakeSerial()
        with patch("ghost.serial_device.serial.Serial", return_value=fake_serial):
            await device.start()
            self.assertIn("ghost-c3", device.connections)
            self.assertEqual(json.loads(fake_serial.writes[-1]), {
                "type": "state",
                "state": "idle",
                "mood": "neutral",
            })

            await device.set_state("thinking", "curious")
            self.assertEqual(json.loads(fake_serial.writes[-1])["state"], "thinking")

            fake_serial.incoming.put(
                b'{"type":"motion","event":"shake","direction":"none",'
                b'"orientation":"face_up","roll":0,"pitch":1}\n'
            )
            device_id, event = await asyncio.wait_for(device.motion_events.get(), timeout=1)
            device.motion_events.task_done()
            self.assertEqual(device_id, "ghost-c3")
            self.assertEqual(event["event"], "shake")
            await device.close()


if __name__ == "__main__":
    unittest.main()

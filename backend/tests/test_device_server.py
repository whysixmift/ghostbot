import asyncio
import json
import unittest

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from ghost.device_server import DeviceServer


class DeviceServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = DeviceServer("127.0.0.1", 0, "/ghost/ws")
        await self.server.start()
        socket = self.server._server.sockets[0]
        self.uri = f"ws://127.0.0.1:{socket.getsockname()[1]}/ghost/ws"

    async def asyncTearDown(self):
        await self.server.close()

    async def test_handshake_heartbeat_motion_and_server_state(self):
        async with connect(self.uri, max_size=256) as websocket:
            await websocket.send(
                json.dumps(
                    {
                        "type": "hello",
                        "version": 1,
                        "device_id": "ghost-c3",
                        "state": "idle",
                    }
                )
            )
            self.assertEqual(json.loads(await websocket.recv())["type"], "hello_ack")
            initial_state = json.loads(await websocket.recv())
            self.assertEqual(initial_state, {"type": "state", "state": "idle", "mood": "neutral"})

            await websocket.send('{"type":"ping","seq":7}')
            self.assertEqual(json.loads(await websocket.recv()), {"type": "pong", "seq": 7})

            await websocket.send(
                '{"type":"motion","event":"shake","direction":"none",'
                '"orientation":"face_up","roll":0,"pitch":1}'
            )
            device_id, event = await asyncio.wait_for(self.server.motion_events.get(), timeout=1)
            self.server.motion_events.task_done()
            self.assertEqual(device_id, "ghost-c3")
            self.assertEqual(event["event"], "shake")

            self.assertEqual(await self.server.set_state("thinking", "curious"), 1)
            self.assertEqual(
                json.loads(await websocket.recv()),
                {"type": "state", "state": "thinking", "mood": "curious"},
            )
            self.assertEqual(await self.server.speech_frame(0.65, "happy"), 1)
            self.assertEqual(json.loads(await websocket.recv())["amplitude"], 0.65)

    async def test_wrong_path_and_invalid_packet_are_closed(self):
        async with connect(self.uri.replace("/ghost/ws", "/not-ghost")) as websocket:
            with self.assertRaises(ConnectionClosed):
                await websocket.recv()

        async with connect(self.uri) as websocket:
            await websocket.send('{"type":"hello","version":1,"device_id":"ghost-c3"}')
            await websocket.recv()
            await websocket.recv()
            await websocket.send('{"type":"command","command":"reboot"}')
            with self.assertRaises(ConnectionClosed):
                await websocket.recv()


if __name__ == "__main__":
    unittest.main()

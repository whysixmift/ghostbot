# Architecture

GHOST.exe separates the laptop's speech/AI work from the ESP32's physical
interaction. The laptop owns microphone capture, the selected voice provider,
and speaker playback. The ESP32 owns the face, movement sensing, and real-time
animation.

<p align="center">
  <img src="assets/architecture.svg" alt="Laptop voice pipeline connected to ESP32-C3 display and motion engine over USB serial" width="760">
</p>

## Conversation flow

1. The laptop captures short microphone utterances and uses local
   faster-whisper to detect the initial “Ghost” wake phrase.
2. The voice backend handles each captured request:
   - **XiaoZhi** is the default and sends Opus audio to the cloud service.
   - **Local** mode runs local STT, a selectable Ollama/Groq chat provider, and
     selectable eSpeak/Piper speech output.
3. Playback is rendered on the laptop speaker. Actual PCM playback amplitude
   is forwarded to the ESP32 as bounded speech-frame events.
4. The ESP32 maps validated state, expression, and speech events onto its
   animation engine; the MPU6050 independently generates tilt/shake reactions.

The initial wake detection is separate from XiaoZhi's server-side transcription.
After the wake phrase, the active session keeps listening until the backend exits.
See [voice backend details](../backend/README.md#install-and-run) for cloud,
offline, language, and wake detector behavior.

## Device boundary

USB serial is the default device transport: newline-delimited JSON at 115200
baud. Wi-Fi/WebSocket support is optional. Application events use allow-listed
state and expression names, so a provider cannot send arbitrary commands to
the firmware. Motion events travel in the opposite direction from the ESP32 to
the laptop.

Firmware runs a non-blocking main loop with independent device-link, motion,
state-machine, and display updates. The OLED is refreshed at approximately
30 frames per second, with changed display tiles sent where supported.

## Repository map

| Path | Responsibility |
|---|---|
| `backend/src/ghost/app.py` | Backend wiring, CLI, wake session, provider selection |
| `backend/src/ghost/audio.py` | Microphone capture, playback, speech amplitude |
| `backend/src/ghost/xiaozhi.py` | XiaoZhi activation, Opus/WebSocket client |
| `backend/src/ghost/stt.py`, `llm.py`, `tts.py` | Replaceable local speech/model providers |
| `backend/src/ghost/protocol.py` | Validation and allow-listed device events |
| `backend/src/ghost/serial_device.py` | USB serial transport |
| `firmware/src/ghost/` | Animation, rendering, state machine, MPU6050, links |
| `firmware/test/native/` | Native C++ tests for animation and motion logic |

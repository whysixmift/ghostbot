# GHOST.exe laptop backend

This guide covers the laptop-side voice service. For the project overview see
the [root README](../README.md); for sensor/display connections see
[the wiring guide](../docs/WIRING.md).

The default voice backend connects the laptop to xiaozhi.me: the laptop uses its
own microphone and speaker, while the ESP32-C3 remains the OLED/IMU body over
USB CDC serial. Audio, speech recognition, the model, and generated speech are
handled by the Xiaozhi cloud service. The previous local faster-whisper +
Groq/Ollama + eSpeak/Piper pipeline remains available with
`GHOST_VOICE_BACKEND=local`. Optional WebSocket transport is available for the
ESP32 link; device JSON uses fixed allowlists, so the cloud cannot send
arbitrary firmware commands.

## Install and run

From the project root, use Python 3.10+ (Python 3.11 is recommended):

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[speech]'
```

XiaoZhi audio transport uses the system `libopus` runtime (Debian/Ubuntu package
`libopus0`).

```sh
cp .env.example .env
.venv/bin/ghost-backend
```

The app loads `.env` itself, so this launch command works in fish, Bash, and
other shells without sourcing the file. On first launch, it prints a XiaoZhi
activation code. Open <https://xiaozhi.me>, add a device, enter that code, and
leave the backend running while it completes binding. No API key needs to be
pasted into the project or chat. The client UUID is stored in
`~/.config/ghost/xiaozhi-client-id`; the laptop network MAC is used as the
device identity unless `GHOST_XIAOZHI_DEVICE_ID` is set.

XiaoZhi mode requires internet access and sends microphone audio to the cloud
service for recognition and response. For the prior Groq setup, select
`GHOST_VOICE_BACKEND=local`, set `GHOST_LLM_PROVIDER=groq`, and configure
`GROQ_API_KEY` in the ignored `.env`. The local backend can instead use Ollama.

To keep the LLM fully local instead, set `GHOST_LLM_PROVIDER=ollama` and
`GHOST_LLM_MODEL=qwen3:1.7b` in `.env`, install Ollama, then run
`ollama pull qwen3:1.7b`. The backend still works independently with either
provider.

The first STT use downloads the configured Whisper model (`tiny` by default)
from Hugging Face. To pre-cache it while online, run:

```sh
python -c 'from faster_whisper import WhisperModel; WhisperModel("tiny", device="cpu", compute_type="int8", cpu_threads=2)'
```

For local Ollama, inference and device communication do not require cloud
services once the model and dependencies are cached. Ollama uses a 2048-token
context, 128-token reply cap, two CPU threads, and a short model keep-alive.
The default Whisper model is `tiny` with CPU int8 and beam size 2, with a short
English/Indonesian context prompt. Utterance capture ends on a 450 ms silence
window. The microphone gate adapts to the estimated background level, requires
two short voiced blocks to start capture, and keeps a short pre-roll so quiet
word onsets are less likely to be clipped. Utterances can run up to 15 seconds.
Increase the model size only after measuring latency and memory on the target
laptop.

The laptop listens locally for “Ghost” (also accepts “Hello Ghost” / “Halo
Ghost”) using faster-whisper. After the first trigger, conversation listening
stays active until the backend exits: each completed reply returns to listening
without another wake phrase. In XiaoZhi mode, captured utterances are sent as
Opus audio; in local mode, they go to the configured LLM. This is not a dedicated
wake-word model, so initial trigger accuracy depends on Whisper and the
microphone. The default `GHOST_VAD_THRESHOLD` is `0.015`; an existing `.env` value overrides
that default. Lower it a little if quiet speech is missed, or raise it if noise
starts unwanted captures. `GHOST_WAKE_WORD_ENABLED=false` disables this
hands-free listener.

The microphone remains open locally during the active conversation; captured
utterances are transmitted to XiaoZhi only in XiaoZhi mode. The CLI accepts
`listen`, `status`, and `quit`. `listen` temporarily pauses hands-free listening
and starts a keyboard push-to-talk recording; press Enter again to stop, or it
stops after 20 seconds. The listener then waits for “Ghost” again.
The WebSocket server binds to all interfaces so the ESP32 can connect over the
LAN. Keep it on a trusted network and do not forward port 8765 to the Internet:
the protocol is intentionally constrained but currently has no authentication
or transport encryption.

## Device connection

With the ESP32 plugged into the laptop, USB serial is selected by the ignored
`.env` (`GHOST_DEVICE_TRANSPORT=serial`, `/dev/ttyACM0`, 115200 baud). Find the
actual port with `pio device list` if it differs. The backend handshakes with
the firmware over that same USB CDC port; Wi-Fi credentials are not needed.

To switch to WebSocket later, set `GHOST_DEVICE_TRANSPORT=websocket` in `.env`,
copy `firmware/include/ghost/private_config.hpp.example` to the ignored
`firmware/include/ghost/private_config.hpp`, and configure 2.4 GHz Wi-Fi plus
the laptop's LAN IPv4 address (not `127.0.0.1`) there. The server defaults to
port `8765` and path `/ghost/ws`. Never commit the private config.

## Speech providers and Indonesian voice licensing

No voice model is bundled or silently selected. `GHOST_TTS_PROVIDER` defaults
to `disabled`; text replies and facial expressions still work until a provider
is configured.
This workspace's ignored `.env` explicitly opts into eSpeak NG, so it can speak
now without downloading a neural TTS model. eSpeak is a rule-based synthesizer,
not a Piper voice model, and its sound is robotic.

* **eSpeak NG** is a local, GPL-3.0-or-later fallback with Indonesian (`id`) and
  US English (`en-us`) voices. It is intelligible but notably robotic, so enable
  it only after accepting that limitation:

  ```sh
  GHOST_TTS_PROVIDER=espeak GHOST_ALLOW_ESPEAK_ROBOTIC=1 ghost-backend
  ```

* **Piper** is supported through its CLI, with a separate user-supplied model
  path and license identifier for each language. Configure
  `GHOST_PIPER_ID_MODEL`, `GHOST_PIPER_ID_LICENSE`,
  `GHOST_PIPER_EN_MODEL`, `GHOST_PIPER_EN_LICENSE`, then set
  `GHOST_TTS_PROVIDER=piper`. Piper voice models are independently licensed;
  inspect the exact model card and terms before use. Known Indonesian options
  include [AiGrow 2.0](https://huggingface.co/aigrow-labs-24/aigrow-tts-2.0),
  which declares CC BY-NC 4.0 and therefore isn't suitable for unrestricted
  commercial redistribution. The
  [quantized Indonesian news voice](https://huggingface.co/okasi/piper-indonesian-news-tts-onnx-q8)
  declares MIT for its published conversion, but its linked upstream voice card
  says the training-data license is "See URL"; review that dataset license
  before relying on the MIT declaration for redistribution. Neither model is
  selected or bundled. If you explicitly accept a non-commercial voice's
  terms, set `GHOST_ALLOW_NONCOMMERCIAL_VOICE=1`.

For natural Indonesian speech with a permissive license, use a separately
verified, appropriately licensed voice model and configure its path/license;
otherwise eSpeak NG is the available open-source fallback. Piper CLI itself
must be installed separately from any unrelated desktop application named
`piper`.

## Protocol and audio behavior

The device sends `hello`, `ping`, `pong`, and validated `motion` events.
The laptop sends `hello_ack`, `state`, `expression`, `speech_start`,
`speech_frame`, `speech_stop`, and heartbeat responses. On serial, these same
messages are newline-delimited JSON and ordinary serial log lines are ignored.
Speech amplitude frames
are calculated from each actual PCM playback block; generation latency does
not animate the mouth. While audio plays, microphone RMS is monitored; sustained
voice activity stops playback and sends `speech_stop` with `interrupted`.

Interruption currently stops speech and returns to the CLI; it does not
automatically transcribe the interrupted utterance. Use `listen` to start the
next push-to-talk turn. STT language detection chooses an `id` or `en` voice;
code-switching is accepted but Whisper may identify only the dominant language.
The interruption detector calibrates the microphone's speaker-echo level at
playback start and requires speech energy above that baseline. It is not full
acoustic echo cancellation; if loud speaker echo still causes interruptions,
use a headset, lower speaker volume, or tune `GHOST_VAD_THRESHOLD` upward.

## Tests and firmware build

```sh
PYTHONPATH=backend/src python -m unittest discover -s backend/tests -v
pio run -d firmware
```

The standalone native firmware animation/motion test can be built with:

```sh
g++ -std=c++17 -Ifirmware/include \
  firmware/test/native/test_animation.cpp \
  firmware/src/ghost/animation.cpp firmware/src/ghost/sprite_atlas.cpp \
  firmware/src/ghost/renderer.cpp firmware/src/ghost/motion.cpp \
  firmware/src/ghost/state_machine.cpp \
  -o /tmp/ghost_animation_test && /tmp/ghost_animation_test
```

The Python tests exercise message validation, real local WebSocket handshakes,
USB serial protocol, and mock provider/conversation paths. They do not measure
cloud quota, live model quality, or local audio-device behavior.

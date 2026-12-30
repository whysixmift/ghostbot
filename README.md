<div align="center">
  <img src="docs/assets/ghost-hero.svg" alt="GHOST.exe pixel ghost illustration" width="640">
  <h1>GHOST.exe</h1>
  <p><strong>A little ghost with a laptop-sized brain and an ESP32 body.</strong></p>
  <p>
    Indonesian + English voice · OLED expressions · motion reactions · USB serial
  </p>
</div>

---

GHOST.exe is an experimental, open-source AIoT companion. Your Linux laptop
handles the microphone, speaker, and conversation; an ESP32-C3 animates a
128×64 OLED ghost and reacts to an MPU6050. The boards share I²C wiring, and
the laptop talks to the ESP32 over USB serial by default—no Wi-Fi setup needed.

> **Current voice mode:** XiaoZhi (`xiaozhi.me`) is the default and requires
> internet access. It sends captured speech to that service for recognition,
> response generation, and speech synthesis. A local Whisper + Ollama/Groq +
> eSpeak/Piper route is also available; see
> [voice and privacy notes](backend/README.md#speech-providers-and-indonesian-voice-licensing).

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Architecture: laptop voice stack linked over USB serial to the ESP32 ghost device" width="760">
</p>

## What it does

- **Listens on the laptop.** Say “Ghost” once to start a conversation. It keeps
  listening after each response until you quit the backend.
- **Speaks through the laptop.** XiaoZhi provides cloud speech recognition,
  conversation, and speech audio; the backend streams playback amplitude to
  animate the ghost's mouth in sync.
- **Lives on the device.** The ESP32-C3 runs non-blocking OLED animations,
  expressions, and MPU6050 motion detection. It does not run AI, STT, or TTS.
- **Works in two languages.** Indonesian and English are supported by the
  selectable providers; recognition quality depends on the selected service.
- **Keeps hardware simple.** The OLED and MPU6050 share the same SDA/SCL pins.

## Hardware

| Part | Role | Connection |
|---|---|---|
| ESP32-C3 SuperMini (RV1601 board confirmed) | Display, sensor, animation, USB link | USB to laptop |
| SSD1306 OLED, 128×64, I²C | Ghost face | SDA GPIO4, SCL GPIO5 |
| MPU6050 | Tilt, shake, movement | Shares SDA GPIO4 and SCL GPIO5 |

Power both I²C modules from **3V3** and connect all grounds together. Typical
addresses are OLED `0x3C` and MPU6050 `0x68` (AD0 low); firmware scans the bus
and also accepts the compatible MPU6515 identity used by some boards. See the
[wiring guide](docs/WIRING.md) before powering the circuit.

## Quick start

### 1. Install laptop dependencies

On Debian/Ubuntu, install the audio and serial build prerequisites:

```sh
sudo apt update
sudo apt install python3 python3-venv python3-dev build-essential \
  libportaudio2 portaudio19-dev libopus0
```

Create the Python environment and install GHOST.exe:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[speech]'
cp .env.example .env
```

The backend reads `.env` automatically. Do not source it in fish or Bash.

### 2. Flash the ESP32

Install [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html),
then connect the ESP32 over USB:

```sh
pio run -d firmware -t upload
```

If PlatformIO cannot find the board, list serial devices with `pio device list`
and pass the matching port with `--upload-port /dev/ttyACM0`. More firmware and
serial troubleshooting details are in [backend setup](backend/README.md).

### 3. Bind XiaoZhi and start Ghost

```sh
.venv/bin/ghost-backend
```

On first run, open <https://xiaozhi.me>, add a device, and enter the activation
code printed in the terminal. Keep the backend running while it binds. Then say
**“Ghost!”** and speak naturally; you do not need to repeat the wake word after
each answer. Type `status` to check the device/listener or `quit` to exit.

## Documentation

- [Laptop install, providers, environment settings, and troubleshooting](backend/README.md)
- [Hardware wiring and I²C checks](docs/WIRING.md)
- [Architecture, audio flow, and protocol](docs/ARCHITECTURE.md)
- [Contributing and validation](CONTRIBUTING.md)

## Build and test

```sh
.venv/bin/python -m unittest discover -s backend/tests -v
pio run -d firmware
```

The firmware also includes a small native animation/motion test; its exact
compiler command is documented in [backend README](backend/README.md#tests-and-firmware-build).

## Privacy and limitations

- In default XiaoZhi mode, voice audio leaves the laptop and is processed by the
  cloud service. Use local mode if you do not want that; local mode needs a
  local model or a separately configured provider.
- The initial wake phrase is recognized by Whisper Tiny, not a dedicated
  always-on wake-word model. Microphone and room acoustics affect accuracy.
- A headset or lower speaker volume can reduce feedback into the laptop mic.
- This is a hobby project, not a safety-critical or privacy-certified device.

## License

The project is released under the [MIT License](LICENSE). Third-party libraries,
models, and voice data keep their own licenses; check each model card before
redistribution or commercial use.

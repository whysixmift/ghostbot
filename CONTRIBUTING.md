# Contributing

Thanks for helping GHOST.exe become a better tiny companion. Keep changes
focused, preserve the laptop/ESP32 responsibility boundary, and avoid adding
hardware or paid cloud dependencies without documenting them.

## Before opening a change

1. Create a virtual environment and install the optional speech dependencies:

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -e '.[speech]'
   ```

2. Run the backend tests and firmware build:

   ```sh
   .venv/bin/python -m unittest discover -s backend/tests -v
   pio run -d firmware
   ```

3. For firmware-only changes, run the native test as well:

   ```sh
   g++ -std=c++17 -Ifirmware/include \
     firmware/test/native/test_animation.cpp \
     firmware/src/ghost/animation.cpp firmware/src/ghost/sprite_atlas.cpp \
     firmware/src/ghost/renderer.cpp firmware/src/ghost/motion.cpp \
     firmware/src/ghost/state_machine.cpp \
     -o /tmp/ghost_animation_test && /tmp/ghost_animation_test
   ```

## Project conventions

- Keep blocking work out of the firmware loop; use the existing state machine
  and elapsed-time animation updates.
- Validate backend-to-device events against the allow-listed protocol.
- Keep cloud providers replaceable and explain what data leaves the laptop.
- Do not commit `.env`, credentials, recordings, `firmware/include/ghost/private_config.hpp`,
  virtual environments, or PlatformIO build output.
- Do not bundle voice models unless their exact redistribution license permits it.
- Include a focused regression test when changing behavior.

## Reporting issues

Include your operating system, Python version, ESP32 serial port name, and the
relevant redacted log lines. Never include API keys, XiaoZhi tokens, Wi-Fi
passwords, or private recordings.

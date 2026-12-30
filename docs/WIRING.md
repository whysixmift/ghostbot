# Hardware wiring

GHOST.exe uses only the ESP32-C3 SuperMini, SSD1306 OLED, and MPU6050 already
listed in the project README. No speaker or microphone is attached to the
microcontroller; use the laptop's built-in audio devices.

## Shared I²C bus

Both modules connect to the same two signal wires. Connect power only after
checking the board labels and voltage requirements.

| ESP32-C3 SuperMini | SSD1306 OLED | MPU6050 |
|---|---|---|
| 3V3 | VCC | VCC |
| GND | GND | GND |
| GPIO4 (SDA) | SDA | SDA |
| GPIO5 (SCL) | SCL | SCL |

<p align="center">
  <img src="assets/wiring.svg" alt="Wiring diagram showing OLED and MPU6050 sharing GPIO4 SDA and GPIO5 SCL on the ESP32-C3" width="760">
</p>

### I²C addresses

- SSD1306: usually `0x3C`.
- MPU6050: `0x68` with AD0 tied low, or `0x69` with AD0 high.
- Some modules sold as MPU6050 report the compatible MPU6515 identity. The
  current firmware accepts that six-axis variant.

The firmware scans the I²C bus on startup and prints detected addresses and
sensor identity in the serial log. Both sensors sharing SDA/SCL is expected;
they are distinguished by their I²C addresses.

## Flash and inspect

From the project root:

```sh
pio device list
pio run -d firmware -t upload
pio device monitor -d firmware -b 115200
```

If multiple serial ports are present, pass `--upload-port <device>` to upload.
Linux commonly exposes the board as `/dev/ttyACM0` or `/dev/ttyUSB0`; the exact
name depends on the USB bridge and system.

The laptop backend also uses this USB serial link by default. Close the serial
monitor before launching `.venv/bin/ghost-backend`, since only one process can
own the port at a time. Configure another port with `GHOST_SERIAL_PORT` in the
ignored `.env`.

## Troubleshooting

| Symptom | Check |
|---|---|
| `I2C devices: none` | Verify 3V3, ground, GPIO4 SDA, GPIO5 SCL, and breadboard contact. |
| OLED is blank | Confirm the display is SSD1306-compatible and check its address; default is `0x3C`. |
| MPU not detected | Check shared I²C wires, AD0/address, and that the module is powered from 3V3. |
| Upload permission denied | Check Linux serial-device permissions and that no serial monitor/backend owns the port. |
| Backend cannot connect | Run `pio device list`, then set the correct `GHOST_SERIAL_PORT` in `.env`. |

Do not connect a module's 5V pin to an ESP32 GPIO. If your breakout board has
different voltage requirements, follow its datasheet.

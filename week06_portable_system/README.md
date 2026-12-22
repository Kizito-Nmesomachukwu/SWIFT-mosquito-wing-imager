# Week 6: Portable System

The slide tray now runs from one USB socket and is controlled from a phone over Bluetooth.
The NEMA 17, the A4988 driver and the bench supply from Week 5 are replaced by a
28BYJ-48 5 V geared stepper on a ULN2003 board, and a real limit switch sets position zero.
All electronics go into one drawer under the slide feeder tower.

## Contents

```
drawer/
  drawer_top_view.png          concept, top view
  drawer_handle_view.png       concept, view from the handle side
  swift_drawer_views.svg       both views, one Inkscape page each
  drawer_views_svg.py          writes swift_drawer_views.svg
firmware/
  swift_esp32_v2/              28BYJ-48 + ULN2003, limit switch, USB serial
  swift_esp32_v3/              v2 + Bluetooth LE
  swift_esp32_v4/              v3 + SCAN, PAUSE/RESUME, switch stops both directions
bench_tests/
  stepper_test/                motor only: one turn forward, one back
  switch_test/                 switch only: prints PRESSED / RELEASED
```

## Wiring

| ESP32 pin           | Connected to               | Function                             |
|---------------------|----------------------------|--------------------------------------|
| G25, G26, G27, G14  | ULN2003 IN1, IN2, IN3, IN4 | motor coils                          |
| 5V (VIN), GND       | ULN2003 VCC, GND           | motor supply from USB 5 V            |
| G33, GND            | switch NO, COM (NC free)   | limit switch, pressed = LOW          |
| G32                 | LED MOSFET module          | LED brightness (PWM), not wired yet  |

The motor plugs into the white socket of the ULN2003.

## Upload

- Arduino IDE, board **ESP32 Dev Module**.
- Board package **esp32 by Espressif Systems 3.3.x** (3.3.13 used). Version 4.0 rewrote the
  Bluetooth library and v3/v4 do not compile with it (`BLEDevice.h: No such file or directory`).
- v3 and v4: Tools → Partition Scheme → **Huge APP (3MB No OTA)**. v4 uses 1 131 081 bytes (35 %).
- After the upload the laptop is not needed: power the ESP32 from a power bank or a phone charger.

## Commands (v4)

One command per line, over USB serial (115200 baud) or Bluetooth. Replies go to both.

| Command              | Reply                                                  |
|----------------------|--------------------------------------------------------|
| `HOME`               | `OK HOME`, then `DONE HOME pos=200`                    |
| `GOTO n` / `MOVE n`  | `OK ...`, then `DONE ... pos=n`                        |
| `NEXT`               | moves one pitch                                        |
| `SCAN [n]`           | homes if needed, `SLIDE k/n` at each slide, `DONE SCAN` |
| `DWELL ms`           | stop time at each slide (default 2000)                 |
| `PAUSE` / `RESUME`   | halt and continue a move or a scan                     |
| `STOP`               | ends a move or a scan at once                          |
| `PITCH n`, `SPEED n` | slide spacing in steps, speed 100–1000 steps/s         |
| `LED 0-255`, `LED ON`, `LED OFF` | LED brightness                             |
| `STATUS`             | `STATUS pos=.. homed=.. moving=.. paused=.. scan=.. switch=.. led=..` |
| `OFF`                | coils off, homing lost                                 |

Errors start with `ERR`, for example `ERR NOT_HOMED`, `ERR OUT_OF_RANGE` or `ERR LIMIT_HIT`
(switch pressed during a move; run `HOME` again).

Positions are in motor steps (4096 per output turn). Travel limit and slide pitch are
set once the rack and pinion are measured: `MOVE 4096`, measure the tray travel,
steps per mm = 4096 / travel. If `HOME` turns away from the switch, set `MOTOR_DIR = -1`.

## Phone control

The ESP32 appears as **SWIFT-ESP32** (Bluetooth LE, Nordic UART Service).

- Android: **Serial Bluetooth Terminal** → Devices → Bluetooth LE → SWIFT-ESP32.
- iPhone: **Bluefruit Connect** → SWIFT-ESP32 → UART.

Button layout used on every Android phone (long-press a macro button, set name and value):

| Button | Name / Value | Button | Name / Value |
|--------|--------------|--------|--------------|
| M1     | SCAN         | M5     | HOME         |
| M2     | PAUSE        | M6     | STATUS       |
| M3     | RESUME       | M7     | LED ON       |
| M4     | STOP         |        |              |

## Drawer

Outer size 320 × 240 × 70 mm, 5 mm walls: ESP32 in a screwed box with one middle clamp bar,
ULN2003, LED MOSFET module, Raspberry Pi bay, breadboard pocket, one cable exit in the right
wall towards the camera tower, no USB opening. Dimensions are our own and are rescaled before
printing.

Open `swift_drawer_views.svg` in Inkscape (File → Open; 1.2 or newer shows two pages).
To regenerate it (needs numpy):

```
python3 drawer_views_svg.py
```

## Bench results (21.12)

- `stepper_test`: about 60 forward/back cycles without error on the small breadboard.
- `switch_test`: 20 presses, 20 counts, no double triggers.
- `swift_esp32_v2`: `DONE HOME pos=200`, then `GOTO 4096`, `GOTO 200` and `GOTO 4400` all ended on target.

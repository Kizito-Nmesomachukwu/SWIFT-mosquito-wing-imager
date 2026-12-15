# Week 5: First Bench Test on Real Hardware

The Week 3 firmware (`../week03_automation/firmware/swift_esp32/swift_esp32.ino`) on a real ESP32,
A4988 driver and NEMA 17 motor, tested in the Lichtwerkstatt on 14.12.2026.

Videos: [SWIFT_week5_Bench_Test_Videos](https://cloud.uni-erfurt.de/s/d5QYWjqDzBxDNGz?dir=/Photonics/SWIFT_week5_Bench_Test_Videos)
(early runs without response: [Preliminary Automated-Rotation Assembly stage](https://cloud.uni-erfurt.de/s/d5QYWjqDzBxDNGz?dir=/Photonics/Preliminary%20Automated-Rotation%20Assembly%20stage))

## Setup

| Part | Used |
|---|---|
| Controller | ESP32-WROOM-32 DevKit (AZ-Delivery), chip ESP32-D0WDQ6 rev 1.0 |
| Driver | A4988 on a breadboard, full step (MS1–MS3 open, 200 steps per turn) |
| Motor | NEMA 17 lead-screw stepper 17HS4417B15-X3, 1.7 A, 1.8° per step |
| Supply | KORAD U202 bench supply, 9.5 V, current limit 0.7 A |
| Homing switch | two wires on G33 and GND, touched by hand |
| Software | Arduino IDE 2.3.11, ESP32 core 4.0.0, Serial Monitor 115200 baud |

## Wiring

| ESP32 pin (wire) | A4988 / other | Function |
|---|---|---|
| G25 (red) | STEP | one pulse = one step |
| G26 (orange) | DIR | direction |
| G27 (yellow) | EN | coils on (LOW) / off |
| 3V3 (black), GND (brown) | VDD, GND | logic supply 3.3 V |
| G33 (blue), GND (green) | free ends | homing switch, closed = LOW |
| – | SLP ↔ RST (white) | keeps the driver awake |
| – | 1B/1A, 2A/2B | motor coils red/blue, green/black |
| – | VMOT, GND | KORAD +/−, 9.5 V motor supply |

## Results

| Test | Result |
|---|---|
| Compile and flash | 304 551 bytes, 23 % of program memory; written data verified |
| Switch input | `switch=1` with the wires touching, `switch=0` open |
| Homing without a switch | stops after 5500 steps with `ERR HOME_TIMEOUT` |
| Homing | `DONE HOME pos=50` (touch, release, touch within about 1 s) |
| Motion | `MOVE 200` = one full turn; longer runs with `SPEED` and `GOTO` |
| Supply while turning | 9.50 V, about 0.38 A, 3.6 W (limit 0.70 A not reached) |

Serial log: `serial_log_20261214.txt`.

## Open points

- Positions in mm are not valid yet: the firmware assumes 8 microsteps and a belt pinion
  (`STEPS_PER_MM = 25`); the bench ran full step on a lead screw.
- No 100 µF capacitor on VMOT; A4988 current (Vref) not set.
- Move times could not be read from the hand-started videos.

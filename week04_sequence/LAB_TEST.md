# First test on real hardware

Two levels. Level A needs only the ESP32; level B adds driver, motor and supply.

## What to bring

| Part | Level A (ESP32 only) | Level B (with motor) |
|---|---|---|
| ESP32 DevKitC + USB data cable | yes | yes |
| Laptop with Arduino IDE 2 and Python 3 | yes | yes |
| Push button, or one jumper wire (as limit switch) | yes | yes |
| A4988 or TMC2208 driver, NEMA 17 motor | – | yes |
| 12 V supply (lab bench supply, current limit about 1 A) | – | yes |
| 100 µF capacitor across the driver's VMOT and GND | – | yes |

## 1. Flash the firmware (both levels)

1. Arduino IDE: Boards Manager → install **esp32 by Espressif** (3.x).
2. Open `week03_automation/firmware/swift_esp32/swift_esp32.ino`, board **ESP32 Dev Module**, choose the port.
3. Upload (hold BOOT if the upload does not start).
4. Serial Monitor at 115200 baud, line ending "Newline": the board prints `READY SWIFT-ESP32 v1`.
   Type `STATUS`: it answers `STATUS pos=0 homed=0 ...`. Close the Serial Monitor before step 3.

## 2. Wiring

| ESP32 | Level A | Level B |
|---|---|---|
| GPIO 33 | button (or wire) to GND | same |
| GPIO 32 | LED + 220 Ω to GND (optional) | same |
| GPIO 25 / 26 / 27 | – | driver STEP / DIR / EN |
| GND | – | driver GND (logic) |
| 3V3 | – | driver VDD (logic) |

Level B: motor coils to the driver (1A/1B, 2A/2B), 12 V to VMOT/GND with the capacitor,
on A4988 connect RESET to SLEEP. Set the driver current before connecting the motor.
Switch the 12 V on last and off first; never unplug the motor while powered.

## 3. Bench test (both levels)

```bash
pip install pyserial
cd week04_sequence/pi
python bench_test.py --port COM5          # Windows; /dev/ttyUSB0 on Linux
```

It checks: board answers, moves refused before homing, LED, homing (press the button twice
when asked: once, let go, again about half a second later), GOTO / MOVE / NEXT with times,
the 180 mm limit, STOP during a move, motor off. Log: `bench_<time>.log`.

Level A: no motor turns, but every command, the timing and the serial link are real.
Level B: the shaft turns; 1600 steps are one turn, so `MOVE 600` is 135°.

## 4. Sequence (both levels)

```bash
pip install numpy scipy pillow matplotlib
python sequence.py --port COM5 --slides 2
```

Press Enter when it asks for a slide (no slide needed), and press the button twice at homing.
The pictures are simulated; motor commands and times are real.
Then `python analyse_run.py ../run/<stamp>` for the timing table and plot.

## 5. Record

Film level B (shaft turning while the terminal shows the replies) for the planned motor video.
Keep `bench_*.log` and the run folder; they go into the next log.

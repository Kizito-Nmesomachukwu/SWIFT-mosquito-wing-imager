# Week 3: ESP32 firmware, Pi to ESP32 serial link, degradation study

Firmware for the slide tray (homing with a limit switch, moves by step count, LED),
the Raspberry Pi side of the serial link, a test of both without hardware, and the
set-up of the classifier-versus-image-quality study (`degradation/`, own README).

## Folders

| Folder | Content |
|---|---|
| `firmware/swift_esp32/` | Arduino sketch for the ESP32 (STEP/DIR driver, limit switch, LED PWM) |
| `firmware/wokwi/` | Same sketch with a Wokwi circuit (ESP32, A4988, NEMA 17, button as limit switch, LED) |
| `sim/` | Runs the unchanged firmware on a computer with a simulated tray and switch |
| `pi/` | Serial link, serial test, imaging run, run plot |
| `logs/` | Serial test log |
| `run/` | Example imaging run: serial log, image list, tray trace, plot |
| `degradation/` | Imager model, dataset preparation, study script, Colab notebook |
| `animation/` | Slide-loader animation (55 s, no text) and the scripts that make it |

## Serial commands (115200 baud, one command per line)

| Command | Reply | Meaning |
|---|---|---|
| `HOME` | `OK HOME`, then `DONE HOME pos=50` | find the switch, set zero, stop 2 mm off the switch |
| `MOVE n` | `OK MOVE n`, then `DONE MOVE pos=..` | move by n steps |
| `GOTO n` | `OK GOTO n`, then `DONE GOTO pos=..` | move to step n |
| `PITCH n` / `NEXT` | `DONE NEXT pos=..` | set the field pitch, move one pitch |
| `SPEED n` | `OK SPEED n` | top speed in steps/s (100 to 4000) |
| `LED 0-255`, `LED ON`, `LED OFF` | `OK LED ..` | LED brightness |
| `STATUS` | `STATUS pos=.. homed=.. moving=.. switch=.. led=..` | state of the board |
| `STOP` | `OK STOP` | stop at once |
| `OFF` | `OK OFF` | motor coils off (homing is lost) |

Moves are refused before homing (`ERR NOT_HOMED`), outside 0 to 180 mm (`ERR OUT_OF_RANGE`)
and while another move runs (`ERR BUSY`). Moves ramp up and down (2000 steps/s²).

## Wiring (ESP32 DevKitC)

| ESP32 | Connected to |
|---|---|
| GPIO 25 | driver STEP |
| GPIO 26 | driver DIR (HIGH = away from the switch) |
| GPIO 27 | driver EN (LOW = on) |
| GPIO 33 | limit switch to GND (internal pull-up) |
| GPIO 32 | LED driver PWM (5 kHz) |
| USB | Raspberry Pi (power and serial) |

Driver: TMC2208 (8 microsteps) or A4988, motor supply 12 V with 100 µF across VMOT and GND.
Rack and pinion: module 1, 20 teeth, so 1600 steps per 62.8 mm, 25 steps/mm.

## Run without hardware

```bash
pip install pyserial matplotlib
g++ -O2 -I sim -x c++ firmware/swift_esp32/swift_esp32.ino -x c++ sim/sim_board.cpp -o sim/swift_board_sim
cd pi
python serial_test.py --sim ../sim/swift_board_sim                       # 22 checks, log in ../logs
python swift_controller.py --sim ../sim/swift_board_sim --slides 3 --auto
python plot_run.py ../run/<stamp>
```

The simulation runs on Linux and macOS (it uses a pseudo serial port).

Wokwi: create an ESP32 project on wokwi.com, paste `firmware/wokwi/sketch.ino` and
`firmware/wokwi/diagram.json`, start, type `HOME` in the serial monitor and click the red
button twice (switch reached, then reached again at slow speed).

## Run on the setup

```bash
python serial_test.py --port /dev/ttyUSB0
python swift_controller.py --port /dev/ttyUSB0 --slides 3 --camera
```

The tray positions at the top of `swift_controller.py` (loading spot, first field, field pitch,
output tray) are placeholders until the feeder is built and measured.

## Results (simulation)

- Serial test: 22 of 22 checks passed. Homing from an unknown position ends at 50 steps every
  time (5 repeats from random positions), and the firmware position equals the simulated tray
  position after homing and after a stop.
- A 600-step move (23.6 mm; 24 mm in the Week 4 log, 26 mm in the Week 3 log) takes 0.94 s (0.91 s expected from the ramp).
- Imaging run: 3 slides, 4 fields each, plus dark and flat frames: 14 images in 38 s.

Correction (09.12.2026): the 38 s is the whole run (homing, dark and flat frames, 3 slides), not
one slide cycle; Week 4 gives 12.9 s of machine time per slide. Homing repeatability is shown in
simulation only, so it tests the firmware logic, not the mechanics. The dark and flat frames are
captured here; the flat-field correction itself is applied from Week 4 (`quality_check.py`).

![run](run/20261129_1053/run_plot.png)

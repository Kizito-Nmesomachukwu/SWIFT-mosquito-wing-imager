"""SWIFT imaging run on the Raspberry Pi.

Homes the tray, then for every slide: tray to the loading spot under the tower,
each camera field under the lens, one image per field, slide out to the output tray.
The camera runs with fixed settings so every image is taken the same way.

    python swift_controller.py --port /dev/ttyUSB0 --slides 3          # real setup
    python swift_controller.py --sim ../sim/swift_board_sim --slides 3 --auto   # no hardware
"""
import argparse
import csv
import datetime
import os
import time

from esp32_link import Esp32Link, start_simulated_board

STEPS_PER_MM = 25

# tray positions in mm from the home switch (to be measured on the built feeder)
LOAD_MM = 10.0           # slide drops from the tower onto the tray
FIRST_FIELD_MM = 60.0    # first camera field of a slide under the lens
FIELD_PITCH_MM = 15.0    # camera field width along the slide
FIELDS = 4               # 8 wings in 4 fields of 2
EJECT_MM = 170.0         # slide leaves the tray into the output tray

SETTLE_S = 0.3           # wait for vibrations to stop before an image
LED_DUTY = 255

# fixed camera settings (Raspberry Pi HQ camera)
EXPOSURE_US = 8000
ANALOGUE_GAIN = 1.0
COLOUR_GAINS = (1.6, 1.8)


def steps(mm):
    return int(round(mm * STEPS_PER_MM))


class Camera:
    """Pi HQ camera through picamera2, or a stand-in that only records file names."""

    def __init__(self, use_camera):
        self.cam = None
        if use_camera:
            from picamera2 import Picamera2
            self.cam = Picamera2()
            self.cam.configure(self.cam.create_still_configuration())
            self.cam.set_controls({"AeEnable": False, "AwbEnable": False,
                                   "ExposureTime": EXPOSURE_US, "AnalogueGain": ANALOGUE_GAIN,
                                   "ColourGains": COLOUR_GAINS})
            self.cam.start()
            time.sleep(1.0)                    # let the fixed settings take effect

    def capture(self, path):
        if self.cam:
            self.cam.capture_file(path)
            return "saved"
        return "simulated"

    def close(self):
        if self.cam:
            self.cam.stop()


def run(link, cam, n_slides, outdir, auto):
    rows = []

    def shoot(name, slide, field):
        time.sleep(SETTLE_S)
        path = os.path.join(outdir, name)
        state = cam.capture(path)
        pos = link.status()["pos"]
        link.note(f"capture {name} ({state}) at {pos / STEPS_PER_MM:.1f} mm")
        rows.append([f"{time.time() - link.t0:.3f}", slide, field, pos, f"{pos / STEPS_PER_MM:.2f}", name])

    link.command("HOME", timeout=60)
    link.command(f"PITCH {steps(FIELD_PITCH_MM)}")

    # calibration frames for flat-field correction: dark (LED off) and flat (LED on, empty field)
    link.command(f"GOTO {steps(FIRST_FIELD_MM)}")
    shoot("dark.png", 0, 0)
    link.command(f"LED {LED_DUTY}")
    shoot("flat.png", 0, 0)

    for s in range(1, n_slides + 1):
        link.command(f"GOTO {steps(LOAD_MM)}")
        if not auto:
            input(f"Drop slide {s} into the tower, then press Enter ")
        link.note(f"slide {s} loaded")
        link.command(f"GOTO {steps(FIRST_FIELD_MM)}")
        for f in range(1, FIELDS + 1):
            if f > 1:
                link.command("NEXT")
            shoot(f"slide{s}_field{f}.png", s, f)
        link.command(f"GOTO {steps(EJECT_MM)}")
        link.note(f"slide {s} to output tray")

    link.command("LED 0")
    link.command(f"GOTO {steps(LOAD_MM)}")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="serial port of the ESP32, e.g. /dev/ttyUSB0")
    ap.add_argument("--sim", help="path of the firmware simulation binary")
    ap.add_argument("--slides", type=int, default=3)
    ap.add_argument("--auto", action="store_true", help="do not wait for manual loading")
    ap.add_argument("--camera", action="store_true", help="use the Pi HQ camera")
    ap.add_argument("--out", default="../run")
    args = ap.parse_args()

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    outdir = os.path.join(args.out, stamp)
    os.makedirs(outdir, exist_ok=True)
    log_path = os.path.join(outdir, "serial.log")

    port, proc = args.port, None
    if args.sim:
        port, proc = start_simulated_board(args.sim, start_steps=3000,
                                           trace_csv=os.path.join(outdir, "tray_trace.csv"))
    link = Esp32Link(port, log_path=log_path)
    cam = Camera(args.camera)
    t_start = time.time()
    try:
        rows = run(link, cam, args.slides, outdir, args.auto)
    finally:
        cam.close()
        link.close()
        if proc:
            proc.terminate()

    with open(os.path.join(outdir, "images.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_s", "slide", "field", "pos_steps", "pos_mm", "file"])
        w.writerows(rows)
    print(f"{len(rows)} images, {time.time() - t_start:.1f} s, results in {outdir}")


if __name__ == "__main__":
    main()

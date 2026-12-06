"""SWIFT run sequence with automatic quality check and retake.

Slides are loaded by hand, one at a time (team decision 23.11.2026):

  start      home the tray, dark and flat frame, check the light
  per slide  tray to the tower -> operator drops one slide and presses Enter
             -> 4 fields: move, settle, capture, check (retake up to 2 times)
             -> slide pushed out to the spring platform -> operator takes it off

A failed check triggers a retake: first after a longer settle (shake, flash),
then with the exposure corrected (light too dark or too bright). A field that
still fails is flagged and the run goes on.

    python sequence.py --sim ../../week03_automation/sim/swift_board_sim --slides 6 --auto --faults
    python sequence.py --port /dev/ttyUSB0 --slides 2                  # real ESP32, simulated pictures
    python sequence.py --port /dev/ttyUSB0 --slides 2 --camera         # real ESP32 and Pi HQ camera

Times: moves, settles and checks are measured. Without the Pi camera the capture
time is the assumed CAPTURE_S; with --auto the operator time is left out and
added in the timing table.
"""
import argparse
import csv
import datetime
import os
import time

import numpy as np
from PIL import Image

import quality_check as qc
from esp32_link import Esp32Link, start_simulated_board

STEPS_PER_MM = 25
LOAD_MM, FIRST_FIELD_MM, FIELD_PITCH_MM, FIELDS, EJECT_MM = 10.0, 60.0, 15.0, 4, 170.0
SETTLE_S = 0.3            # wait after each move before the capture
EXTRA_SETTLE_S = 0.5      # added before a retake
MAX_RETAKES = 2
DROP_S = 0.5              # slide falls from the tower and comes to rest (assumed)
CAPTURE_S = 0.5           # HQ still capture incl. read-out (assumed until measured on the Pi)
LED_DUTY = 255


def steps(mm):
    return int(round(mm * STEPS_PER_MM))


class Faults:
    """Faults injected into simulated pictures (reproducible with the seed)."""

    def __init__(self, seed=3, enabled=True):
        self.rng = np.random.default_rng(seed)
        self.on = enabled
        self.tilted = {3}                  # slide not lying flat: 300 um out of focus
        self.led_weak_from = 5             # LED output drops to 72 % from this slide on

    def for_capture(self, slide, settle_s):
        if not self.on:
            return {}
        f = {}
        if slide in self.tilted:
            f["defocus_um"] = 300.0
        if self.rng.random() < np.exp(-settle_s / 0.13):         # vibration dies out with settle time
            f["shake_um"] = float(self.rng.uniform(30, 60))
        if self.rng.random() < 0.06:                              # room light / LED flicker
            f["exposure"] = 1.35
        if slide >= self.led_weak_from:
            f["exposure"] = f.get("exposure", 1.0) * 0.72
        return f


class PiCamera:
    """Pi HQ camera with the fixed Week 3 settings; pictures as grey 0..1 arrays."""

    def __init__(self):
        from picamera2 import Picamera2
        self.cam = Picamera2()
        self.cam.configure(self.cam.create_still_configuration())
        self.exposure_us = 8000
        self.cam.set_controls({"AeEnable": False, "AwbEnable": False, "ExposureTime": self.exposure_us,
                               "AnalogueGain": 1.0, "ColourGains": (1.6, 1.8)})
        self.cam.start(); time.sleep(1.0)

    def set_exposure(self, us):
        self.exposure_us = int(us)
        self.cam.set_controls({"ExposureTime": self.exposure_us}); time.sleep(0.2)

    def capture(self, empty=False, **_):
        a = self.cam.capture_array("main")[..., :3].astype(np.float32).mean(axis=2) / 255
        return a

    def dark(self):
        return self.capture()

    def load_field(self):
        pass

    def close(self):
        self.cam.stop()


class SimCam:
    """Simulated pictures (sim_camera.py) behind the same interface."""

    def __init__(self, seed):
        from sim_camera import SimCamera
        self.c = SimCamera(seed)

    @property
    def exposure_us(self):
        return self.c.exposure_us

    def set_exposure(self, us):
        self.c.exposure_us = float(us)

    def capture(self, empty=False, **faults):
        return self.c.capture(empty=empty, **faults)

    def dark(self):
        return self.c.dark()

    def load_field(self):
        self.c.load_field()

    def close(self):
        pass


class Recorder:
    """Phase log. Moves, settles and checks use measured time; capture time is measured on
    the Pi and assumed in the simulation (the picture rendering time is left out)."""

    def __init__(self, t0):
        self.t0, self.v, self.rows = t0, 0.0, []

    def add(self, slide, field, phase, wall_start, wall_end, dur=None):
        d = (wall_end - wall_start) if dur is None else dur
        self.rows.append(dict(slide=slide, field=field, phase=phase, t_start=round(self.v, 3),
                              duration=round(d, 3), wall_start=round(wall_start - self.t0, 3),
                              wall_end=round(wall_end - self.t0, 3)))
        self.v += d

    def timed(self, slide, field, phase, fn, *a, dur=None, **kw):
        w0 = time.time(); out = fn(*a, **kw); w1 = time.time()
        self.add(slide, field, phase, w0, w1, dur)
        return out


def crop_wing(img, size=(380, 260)):
    """Small crop around the upper wing for the example figure."""
    h, w = img.shape
    cy, cx = int(0.3 * h), w // 2
    return img[cy - size[1] // 2:cy + size[1] // 2, cx - size[0] // 2:cx + size[0] // 2]


def save_png(a, path):
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(path)


def run(link, cam, n_slides, outdir, auto, faults, real_camera, real_board=False):
    rec = Recorder(link.t0)
    attempts, flagged = [], []
    crops = os.path.join(outdir, "crops"); os.makedirs(crops, exist_ok=True)
    binning = 2 if real_camera else 1

    def move(slide, field, phase, cmd):
        rec.timed(slide, field, phase, link.command, cmd, timeout=60)

    def shoot(slide, field, settle, extra_faults=None):
        rec.timed(slide, field, "settle", time.sleep, settle)
        f = faults.for_capture(slide, settle)
        img = rec.timed(slide, field, "capture", cam.capture, dur=None if real_camera else CAPTURE_S, **f)
        ok, why, m = rec.timed(slide, field, "check", qc.check, img, dark, flat, binning)
        return img, ok, why, m, f

    # ---------------------------------------------------------------- start
    if real_board and not auto:
        input("Homing: press Enter, then press the limit switch twice (about half a second apart) ")
    move(0, 0, "home", "HOME")
    link.command(f"PITCH {steps(FIELD_PITCH_MM)}")
    move(0, 0, "calibration", f"GOTO {steps(FIRST_FIELD_MM)}")
    dark = rec.timed(0, 0, "calibration", cam.dark, dur=None if real_camera else CAPTURE_S)
    link.command(f"LED {LED_DUTY}")
    flat = rec.timed(0, 0, "calibration", cam.capture, empty=True, dur=None if real_camera else CAPTURE_S)
    ok, m = qc.check_flat(flat)
    link.note(f"flat frame: background {m['bg']:.2f}, evenness {m['even']:.2f} -> {'OK' if ok else 'NOT OK'}")
    if not ok:
        raise SystemExit("Light not good enough to start (check LED and lens), run stopped.")

    # ---------------------------------------------------------------- slides
    for s in range(1, n_slides + 1):
        move(s, 0, "to tower", f"GOTO {steps(LOAD_MM)}")
        if auto:
            rec.add(s, 0, "drop slide", time.time(), time.time(), dur=DROP_S)
        else:
            w0 = time.time()
            input(f"Drop slide {s} into the tower, then press Enter ")
            time.sleep(DROP_S)
            rec.add(s, 0, "drop slide", w0, time.time())
        cam.load_field()
        reseat = False
        link.note(f"slide {s} loaded")
        move(s, 1, "move", f"GOTO {steps(FIRST_FIELD_MM)}")
        for fld in range(1, FIELDS + 1):
            if fld > 1:
                cam.load_field()
                move(s, fld, "move", "NEXT")
            settle, action, prev = SETTLE_S, "first", []
            for attempt in range(MAX_RETAKES + 1):
                img, ok, why, m, f = shoot(s, fld, settle)
                name = f"s{s}_f{fld}_a{attempt}.png"
                save_png(crop_wing(img), os.path.join(crops, name))
                if real_camera:
                    save_png(img, os.path.join(outdir, name))
                attempts.append(dict(slide=s, field=fld, attempt=attempt, action=action, passed=int(ok),
                                     reasons="+".join(why), sharp=round(m["sharp"], 3), bg=round(m["bg"], 3),
                                     clip=round(m["clip"], 4), even=round(m["even"], 3),
                                     exposure_us=round(cam.exposure_us),
                                     injected=";".join(f"{k}={v:.0f}" if v > 2 else f"{k}={v:.2f}" for k, v in f.items()),
                                     file=name))
                link.note(f"slide {s} field {fld} try {attempt}: {'pass' if ok else 'FAIL ' + '+'.join(why)}"
                          f" (sharp {m['sharp']:.2f}, bg {m['bg']:.2f})")
                if ok or attempt == MAX_RETAKES:
                    break
                if reseat and why == ["blur"]:
                    break                     # slide already known to be out of focus: no retakes
                # retake strategy: wait longer first; correct the exposure only if the
                # same exposure fault came back (a drift, not a single flash)
                light = [r for r in why if r in ("dark", "bright")]
                if light and light == [r for r in prev if r in ("dark", "bright")]:
                    target = (qc.LIMITS["bg_min"] + qc.LIMITS["bg_max"]) / 2
                    cam.set_exposure(cam.exposure_us * target / m["bg"])
                    settle, action = SETTLE_S, "exposure corrected"
                else:
                    settle, action = SETTLE_S + EXTRA_SETTLE_S, "longer settle"
                prev = why
            if not ok:
                link.note(f"slide {s} field {fld} FLAGGED: {'+'.join(why)}")
                flagged.append((s, fld, "+".join(why)))
                if "blur" in why and not reseat:
                    reseat = True
                    link.note(f"slide {s}: out of focus, reseat it after the run (no more blur retakes)")
        move(s, 0, "push out", f"GOTO {steps(EJECT_MM)}")
        link.note(f"slide {s} on the platform")
    link.command("LED 0")
    move(0, 0, "to tower", f"GOTO {steps(LOAD_MM)}")
    return rec.rows, attempts


def write_csv(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def main():
    global SETTLE_S
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="serial port of the ESP32, e.g. /dev/ttyUSB0 or COM5")
    ap.add_argument("--sim", help="path of the firmware simulation binary")
    ap.add_argument("--slides", type=int, default=3)
    ap.add_argument("--auto", action="store_true", help="do not wait for the operator (simulation)")
    ap.add_argument("--camera", action="store_true", help="use the Pi HQ camera")
    ap.add_argument("--faults", action="store_true", help="inject faults into simulated pictures")
    ap.add_argument("--settle", type=float, default=0.3, help="settle time after a move (s)")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", default="../run")
    args = ap.parse_args()
    SETTLE_S = args.settle

    outdir = os.path.join(args.out, datetime.datetime.now().strftime("%Y%m%d_%H%M"))
    os.makedirs(outdir, exist_ok=True)
    port, proc = args.port, None
    if args.sim:
        port, proc = start_simulated_board(args.sim, start_steps=3000,
                                           trace_csv=os.path.join(outdir, "tray_trace.csv"))
    link = Esp32Link(port, log_path=os.path.join(outdir, "serial.log"))
    cam = PiCamera() if args.camera else SimCam(args.seed)
    faults = Faults(args.seed, enabled=args.faults and not args.camera)
    try:
        phases, attempts = run(link, cam, args.slides, outdir, args.auto, faults, args.camera,
                               real_board=args.port is not None)
    finally:
        cam.close(); link.close()
        if proc:
            proc.terminate()
    write_csv(os.path.join(outdir, "phases.csv"), phases)
    write_csv(os.path.join(outdir, "attempts.csv"), attempts)
    total = sum(p["duration"] for p in phases)
    print(f"{len(attempts)} pictures, {total:.1f} s machine time, results in {outdir}")


if __name__ == "__main__":
    main()

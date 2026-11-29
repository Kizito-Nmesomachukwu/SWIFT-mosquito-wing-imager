"""Serial test of the SWIFT ESP32 firmware.

Runs a fixed list of checks over the serial link and writes a timestamped log.
Works with the real board (--port /dev/ttyUSB0) or with the firmware simulation
(--sim ../sim/swift_board_sim), where the true tray position is also checked.

    python serial_test.py --sim ../sim/swift_board_sim
    python serial_test.py --port /dev/ttyUSB0
"""
import argparse
import csv
import datetime
import os
import random
import time

from esp32_link import BoardError, Esp32Link, start_simulated_board

STEPS_PER_MM = 25
HOME_CLEAR = 50          # firmware stops 2 mm off the switch after homing
MAX_TRAVEL = 4500        # firmware soft limit (180 mm)


class Tester:
    def __init__(self, link, trace_csv=None):
        self.link, self.trace_csv = link, trace_csv
        self.results = []

    def check(self, name, ok, detail=""):
        self.results.append((name, ok, detail))
        self.link.note(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")

    def expect_error(self, cmd, code):
        try:
            self.link.command(cmd)
            return False
        except BoardError as e:
            return code in str(e)

    def tray_position(self):
        """True tray position from the simulation trace (None on real hardware)."""
        if not self.trace_csv:
            return None
        time.sleep(0.6)                          # let the trace catch up
        with open(self.trace_csv) as f:
            rows = list(csv.reader(f))
        return int(rows[-1][1])


def pos_of(reply):
    return int(reply.split("pos=")[1])


def run(link, tester):
    t = tester
    st = link.status()
    t.check("status before homing", st["homed"] == 0, str(st))
    t.check("move refused before homing", t.expect_error("MOVE 100", "NOT_HOMED"))
    t.check("unknown command rejected", t.expect_error("JUMP", "UNKNOWN"))

    start = time.time()
    reply = link.command("HOME", timeout=60)
    t.check("homing from unknown position", pos_of(reply) == HOME_CLEAR,
            f"{reply}, {time.time() - start:.2f} s")
    true = t.tray_position()
    if true is not None:
        t.check("firmware position equals tray position", true == HOME_CLEAR, f"tray={true}")

    start = time.time()
    reply = link.command("GOTO 650")
    t.check("absolute move to 26 mm", pos_of(reply) == 650, f"{reply}, {time.time() - start:.2f} s")

    link.command("PITCH 375")                  # 15 mm: one camera field
    for k, want in enumerate((1025, 1400, 1775), 1):
        reply = link.command("NEXT")
        t.check(f"next field {k}", pos_of(reply) == want, reply)

    reply = link.command("MOVE -100")
    t.check("relative move back", pos_of(reply) == 1675, reply)
    t.check("travel limit enforced", t.expect_error(f"GOTO {MAX_TRAVEL + 500}", "OUT_OF_RANGE"))

    link.send("GOTO 4000")
    link.expect("OK", 2)
    time.sleep(0.4)
    busy = t.expect_error("GOTO 100", "BUSY")
    link.command("STOP")
    st = link.status()
    t.check("busy board rejects a new move", busy)
    t.check("stop during a move", st["moving"] == 0 and 1675 < st["pos"] < 4000, str(st))
    true = t.tray_position()
    if true is not None:
        t.check("position kept after stop", true == st["pos"], f"tray={true}")

    for duty in (255, 128, 0):
        link.command(f"LED {duty}")
        t.check(f"LED set to {duty}", link.status()["led"] == duty)

    random.seed(3)
    for k in range(1, 6):
        goal = random.randint(400, 4000)
        link.command(f"GOTO {goal}")
        reply = link.command("HOME", timeout=60)
        true = t.tray_position()
        detail = f"from {goal}: {reply}" + (f", tray={true}" if true is not None else "")
        t.check(f"homing repeat {k}", pos_of(reply) == HOME_CLEAR and true in (None, HOME_CLEAR), detail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="serial port of the ESP32, e.g. /dev/ttyUSB0")
    ap.add_argument("--sim", help="path of the firmware simulation binary")
    ap.add_argument("--logdir", default="../logs")
    args = ap.parse_args()

    os.makedirs(args.logdir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    mode = "sim" if args.sim else "board"
    log_path = os.path.join(args.logdir, f"serial_test_{mode}_{stamp}.log")
    trace = None
    proc = None
    port = args.port
    if args.sim:
        trace = os.path.join(args.logdir, f"tray_trace_{stamp}.csv")
        port, proc = start_simulated_board(args.sim, start_steps=2500, trace_csv=trace)

    with open(log_path, "w") as f:
        f.write(f"SWIFT serial test, {mode}, {datetime.datetime.now():%Y-%m-%d %H:%M}\n")
        f.write("time_s  dir  line\n")
    link = Esp32Link(port, log_path=log_path)
    tester = Tester(link, trace)
    try:
        run(link, tester)
    finally:
        passed = sum(ok for _, ok, _ in tester.results)
        link.note(f"RESULT {passed}/{len(tester.results)} checks passed")
        link.close()
        if proc:
            proc.terminate()
    print(f"log: {log_path}")


if __name__ == "__main__":
    main()

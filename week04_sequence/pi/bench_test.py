"""First test on the real ESP32 in the lab, with or without a motor (see LAB_TEST.md).

Guides through each step, waits for Enter where you have to do something, and
writes every command and reply to bench_<time>.log.

    python bench_test.py --port COM5            # Windows (Device Manager shows the port)
    python bench_test.py --port /dev/ttyUSB0    # Linux / Raspberry Pi
"""
import argparse
import datetime
import time

from esp32_link import BoardError, Esp32Link

results = []


def step(name, fn):
    try:
        out = fn()
        results.append((name, "PASS", out or ""))
        print(f"  PASS  {name}  {out or ''}")
    except (BoardError, TimeoutError) as e:
        results.append((name, "FAIL", str(e)))
        print(f"  FAIL  {name}  {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    args = ap.parse_args()
    log = f"bench_{datetime.datetime.now():%Y%m%d_%H%M}.log"
    link = Esp32Link(args.port, log_path=log)

    def expect_err(cmd, code):
        try:
            link.command(cmd)
        except BoardError as e:
            if code in str(e):
                return f"refused ({code})"
            raise
        raise BoardError(f"{cmd} was not refused")

    step("board answers", lambda: link.command("STATUS"))
    step("move refused before homing", lambda: expect_err("MOVE 100", "NOT_HOMED"))
    step("unknown command refused", lambda: expect_err("JUMP", "UNKNOWN"))
    input("\nLED test: watch the LED (or a multimeter on GPIO 32). Press Enter ")
    step("LED on", lambda: link.command("LED 255")); time.sleep(1)
    step("LED half", lambda: link.command("LED 64")); time.sleep(1)
    step("LED off", lambda: link.command("LED 0"))

    print("\nHOMING: after Enter you have 6 s. Press the switch (or touch GPIO 33 to GND) once,"
          "\nlet go, and press it again about half a second later (fast approach, then slow approach).")
    input("Press Enter, then the switch twice ")
    step("homing", lambda: link.command("HOME", timeout=20))

    t = {}

    def timed(cmd):
        t0 = time.time(); r = link.command(cmd, timeout=20); t[cmd] = time.time() - t0
        return f"{r}  ({t[cmd]:.2f} s)"
    step("GOTO 1500 (60 mm)", lambda: timed("GOTO 1500"))
    step("MOVE 600 (24 mm), 0.91 s expected", lambda: timed("MOVE 600"))
    step("PITCH 375 and NEXT (one 15 mm field)", lambda: (link.command("PITCH 375"), timed("NEXT"))[1])
    step("move beyond 180 mm refused", lambda: expect_err("GOTO 5000", "OUT_OF_RANGE"))

    def stop_test():
        link.send("GOTO 4000"); link.expect("OK", 2); time.sleep(0.4)
        link.send("STOP"); link.expect("OK STOP", 2)
        return link.command("STATUS")
    step("STOP during a move", stop_test)
    step("back to the field", lambda: timed("GOTO 1500"))
    step("motor off", lambda: link.command("OFF"))
    link.close()

    print(f"\n{sum(r[1] == 'PASS' for r in results)} of {len(results)} steps passed; log in {log}")
    with open(log, "a") as f:
        f.write("\nSUMMARY\n" + "\n".join(f"{a:40s} {b}  {c}" for a, b, c in results) + "\n")


if __name__ == "__main__":
    main()

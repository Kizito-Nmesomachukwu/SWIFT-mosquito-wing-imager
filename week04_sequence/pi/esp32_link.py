"""Serial link between the Raspberry Pi and the SWIFT ESP32 firmware.

One text command per line, the board answers with OK / DONE / STATUS / ERR lines.
The serial settings come from the IMiP motor scan (DTR/RTS untouched so the
ESP32 does not reset, replies read line by line with a deadline).
"""
import os
import subprocess
import time

import serial


class BoardError(RuntimeError):
    """The board answered with ERR."""


class Esp32Link:
    def __init__(self, port, baud=115200, log_path=None, boot_wait=3.0):
        self.ser = serial.Serial(port, baud, timeout=0.2, write_timeout=None,
                                 dsrdtr=False, rtscts=False)
        self.t0 = time.time()
        self.log = open(log_path, "a", encoding="utf-8") if log_path else None
        self._wait_ready(boot_wait)

    # ------------------------------------------------------------ logging
    def note(self, text):
        line = f"{time.time() - self.t0:9.3f}  --  {text}"
        print(line)
        if self.log:
            self.log.write(line + "\n"); self.log.flush()

    def _record(self, direction, text):
        line = f"{time.time() - self.t0:9.3f}  {direction}  {text}"
        print(line)
        if self.log:
            self.log.write(line + "\n"); self.log.flush()

    # ------------------------------------------------------------ raw I/O
    def send(self, cmd):
        self.ser.write((cmd + "\n").encode())
        self._record("TX", cmd)

    def read_line(self, timeout):
        deadline = time.time() + timeout
        buf = b""
        while time.time() < deadline:
            chunk = self.ser.readline()
            buf += chunk
            if buf.endswith(b"\n"):
                text = buf.decode(errors="ignore").strip()
                if text:
                    self._record("RX", text)
                    return text
                buf = b""
        return None

    def expect(self, prefix, timeout):
        """Read lines until one starts with prefix; ERR raises, silence times out."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            line = self.read_line(deadline - time.time())
            if line is None:
                break
            if line.startswith("ERR"):
                raise BoardError(line)
            if line.startswith(prefix):
                return line
        raise TimeoutError(f"no '{prefix}' within {timeout:.1f} s")

    def _wait_ready(self, boot_wait):
        try:
            self.expect("READY", boot_wait)
        except TimeoutError:
            # board was already running (no reset on connect): ask instead
            self.send("STATUS")
            self.expect("STATUS", 2.0)

    # ------------------------------------------------------------ commands
    def command(self, cmd, timeout=30.0):
        """Send a command and wait until it is finished. Returns the last reply."""
        name = cmd.split()[0].upper()
        self.send(cmd)
        if name == "STATUS":
            return self.expect("STATUS", 2.0)
        reply = self.expect("OK", 2.0)
        if name in ("HOME", "MOVE", "GOTO", "NEXT"):
            reply = self.expect(f"DONE {name}", timeout)
        return reply

    def status(self):
        line = self.command("STATUS")
        return {k: int(v) for k, v in (p.split("=") for p in line.split()[1:])}

    def close(self):
        self.ser.close()
        if self.log:
            self.log.close()


def start_simulated_board(sim_binary, start_steps=2500, trace_csv=None):
    """Run the firmware simulation on a pseudo serial port. Returns (port, process)."""
    import tty                   # Linux/macOS only; the real board needs no simulation
    master, slave = os.openpty()
    tty.setraw(slave)            # no echo, no line editing: behaves like a USB serial port
    env = dict(os.environ, SIM_START=str(start_steps))
    if trace_csv:
        env["SIM_TRACE"] = trace_csv
    proc = subprocess.Popen([sim_binary], stdin=master, stdout=master, env=env)
    return os.ttyname(slave), proc

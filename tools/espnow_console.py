#!/usr/bin/env python3
"""Send console commands to an espnow board without an interactive terminal.

    python3 tools/espnow_console.py --cmd "list" --cmd "status"
    python3 tools/espnow_console.py --host laptop --cmd "on"
    python3 tools/espnow_console.py --read 5          # just listen

Why this exists: `pio device monitor` refuses to run with piped input, so every
scripted exchange (a test, an agent switching a load, a bench script) needs a
plain serial path.  It also prints boot banners that a terminal session would
scroll past.

`--host` runs the same thing over ssh, for a board plugged into another machine
(the remote, in this setup).
"""
import argparse
import subprocess
import sys
import time

try:
    import serial
except ImportError:                       # pragma: no cover
    sys.exit("pyserial is required; on this machine run it with\n"
             "  ~/.local/venvs/platformio/bin/python tools/espnow_console.py …")


def run_local(port, baud, cmds, settle, read, reset):
    try:
        ser = serial.Serial(port, baud, timeout=0.2)
    except Exception as exc:
        sys.exit(f"cannot open {port}: {exc}")
    if reset:
        ser.setDTR(False)
        ser.setRTS(True)
        time.sleep(0.15)
        ser.setRTS(False)
        ser.close()
        time.sleep(0.7)
        ser = serial.Serial(port, baud, timeout=0.2)
    time.sleep(settle)
    ser.reset_input_buffer()
    for c in cmds:
        ser.write(c.encode() + b"\n")
        time.sleep(0.25)
    end = time.time() + read
    out = []
    while time.time() < end:
        chunk = ser.read(4096)
        if chunk:
            out.append(chunk.decode("utf-8", "replace"))
    ser.close()
    sys.stdout.write("".join(out))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--host", help="run over ssh on that host instead of locally")
    ap.add_argument("--cmd", action="append", default=[])
    ap.add_argument("--settle", type=float, default=0.5)
    ap.add_argument("--read", type=float, default=2.0)
    ap.add_argument("--reset", action="store_true", help="pulse DTR/RTS, then reopen")
    args = ap.parse_args()

    if args.host:
        # Ship this file over stdin: the far side needs nothing but python3 and
        # pyserial.  `python3 -` reads the program from stdin and still passes
        # the remaining words in sys.argv, so the same argparse runs there.
        argv = ["--port", args.port, "--baud", str(args.baud),
                "--settle", str(args.settle), "--read", str(args.read)]
        for c in args.cmd:
            argv += ["--cmd", c]
        if args.reset:
            argv.append("--reset")
        with open(__file__, "rb") as fh:
            r = subprocess.run(["ssh", args.host, "python3", "-"] + argv, stdin=fh)
        return r.returncode
    return run_local(args.port, args.baud, args.cmd, args.settle, args.read, args.reset)


if __name__ == "__main__":
    sys.exit(main())

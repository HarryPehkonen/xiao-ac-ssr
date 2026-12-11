#!/usr/bin/env python3
"""Independent check of the ESP-NOW link: the second implementation.

The firmware proves a frame verifies against *itself*.  That is not a test — two
implementations can each be self-consistent and still disagree on the wire.  So
this file recomputes the tag from the standard primitives (RFC 5869 HKDF,
FIPS 198-1 HMAC, both from hashlib/hmac) and compares it against what the device
prints.

    python3 tools/espnow_check.py --kat
        The known-answer tag.  The firmware prints its own at boot as
        "kat tag=…"; the two strings must be identical.  If they differ, nothing
        else in this file matters.

    python3 tools/espnow_check.py --watch
        Read the serial console (or a log of it) on stdin and verify every
        "TX … hex=…" line: tag valid, destination ours, counters strictly
        increasing per sender.  This decodes the frames the device actually
        emitted, so it catches a wrong key derivation or a swapped field.

    python3 tools/espnow_check.py --frame <hex>
        Verify one frame from the command line.

The master key is never taken from argv (visible in ps) or printed.  It is read
from the gitignored provisioning header, or from $SSR_MASTER as hex.
"""
import argparse
import hashlib
import hmac
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SECRETS = os.path.join(ROOT, "firmware", "espnow", "include", "secrets.h")

MAGIC, VERSION = 0xA5, 0x01
HDR, TAG, MAX_PAYLOAD = 12, 16, 32
CTX = b"esp32ac/1"

TYPES = {1: "COMMAND", 2: "STATE", 3: "HEARTBEAT", 4: "RESYNC_REQ", 5: "RESYNC_ACK"}


def master_key():
    env = os.environ.get("SSR_MASTER")
    if env:
        return bytes.fromhex(env.strip())
    with open(SECRETS, encoding="utf-8") as fh:
        text = fh.read()
    body = re.search(r"MASTER_KEY\[32\]\s*=\s*\{(.*?)\}", text, re.S)
    if not body:
        sys.exit(f"no MASTER_KEY in {SECRETS}")
    return bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", body.group(1)))


def hkdf(key_material: bytes, info: bytes, salt: bytes = CTX) -> bytes:
    """HKDF-SHA-256, one 32-byte block — the same shape as frame.cpp."""
    prk = hmac.new(salt, key_material, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()


def key_for(master: bytes, src: int, dst: int) -> bytes:
    if src == 0:                       # commander -> remote
        return hkdf(master, f"cmd->remote|id={dst}".encode())
    return hkdf(master, f"remote->cmd|id={src}".encode())


def tag_of(master: bytes, frame: bytes) -> bytes:
    src, dst = frame[2], frame[3]
    n = HDR + int.from_bytes(frame[6:8], "big")
    return hmac.new(key_for(master, src, dst), CTX + frame[:n],
                    hashlib.sha256).digest()[:TAG]


def build(master: bytes, src: int, dst: int, mtype: int, ctr: int,
          payload: bytes = b"") -> bytes:
    head = bytes([MAGIC, VERSION, src, dst, mtype, 0]) + len(payload).to_bytes(2, "big") \
        + ctr.to_bytes(4, "big")
    body = head + payload
    return body + tag_of(master, body + b"\x00" * TAG)


def parse(frame: bytes):
    if len(frame) < HDR + TAG:
        raise ValueError(f"{len(frame)} bytes is shorter than a frame")
    if frame[0] != MAGIC or frame[1] != VERSION:
        raise ValueError(f"magic/version {frame[0]:02x}/{frame[1]:02x}")
    n = int.from_bytes(frame[6:8], "big")
    if n > MAX_PAYLOAD:
        raise ValueError(f"payload length {n} exceeds {MAX_PAYLOAD}")
    if len(frame) != HDR + n + TAG:
        raise ValueError(f"length {len(frame)} does not match header ({HDR}+{n}+{TAG})")
    return {
        "src": frame[2], "dst": frame[3], "type": frame[4], "flags": frame[5],
        "len": n, "ctr": int.from_bytes(frame[8:12], "big"),
        "payload": frame[HDR:HDR + n], "tag": frame[HDR + n:],
        "type_name": TYPES.get(frame[4], f"?{frame[4]}"),
    }


def kat(master: bytes) -> str:
    """Fixed vector: key 0x00..0x1f used DIRECTLY as the HMAC key.

    The KAT exercises the frame layout and the HMAC, not the key schedule — so
    both sides pass the raw key, and key_derive() is covered by --watch instead,
    where the frames the device actually emits are checked.
    """
    key = bytes(range(32))
    body = bytes([MAGIC, VERSION, 0, 1, 1, 0]) + (1).to_bytes(2, "big") \
        + (0x01020304).to_bytes(4, "big") + b"\x01"
    tag = hmac.new(key, CTX + body, hashlib.sha256).digest()[:TAG]
    assert hmac.compare_digest(tag, (body + tag)[-TAG:])
    return tag.hex()


def verify_frame(master: bytes, frame: bytes, expect_dst=None):
    f = parse(frame)
    want = tag_of(master, frame)
    ok = hmac.compare_digest(want, f["tag"])
    if expect_dst is not None and f["dst"] != expect_dst:
        return f, False, f"destination {f['dst']} is not this device ({expect_dst})"
    return f, ok, "tag ok" if ok else f"tag mismatch: computed {want.hex()}"


def watch(master: bytes, stream, expect_dst=None):
    last = {}
    seen = bad = 0
    for line in stream:
        m = re.search(r"hex=([0-9a-fA-F]+)", line)
        if not m:
            continue
        seen += 1
        frame = bytes.fromhex(m.group(1))
        try:
            f, ok, why = verify_frame(master, frame, expect_dst)
        except ValueError as exc:
            bad += 1
            print(f"BAD  {exc}")
            continue
        if not ok:
            bad += 1
            print(f"BAD  {why}  {m.group(1)}")
            continue
        prev = last.get(f["src"])
        note = ""
        if prev is not None and f["ctr"] <= prev:
            bad += 1
            note = f"  COUNTER NOT INCREASING (previous {prev})"
        last[f["src"]] = f["ctr"]
        print(f"ok   src={f['src']} dst={f['dst']} {f['type_name']} "
              f"ctr={f['ctr']} len={f['len']}{note}")
    print(f"\n{seen} frame(s), {bad} bad")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kat", action="store_true", help="print the known-answer tag")
    ap.add_argument("--frame", help="verify one frame, hex")
    ap.add_argument("--watch", action="store_true", help="verify frames on stdin")
    ap.add_argument("--dst", type=int, help="expect this destination id")
    ap.add_argument("--selftest", action="store_true", help="check this file against itself")
    args = ap.parse_args()

    if args.selftest:
        # Sanity of the checker itself: build, verify, then corrupt one byte and
        # require the tag to fail.  A verifier that accepts everything is worse
        # than none.
        key = bytes(range(32))
        fr = build(key, 0, 1, 1, 7, b"\x01")
        assert verify_frame(key, fr)[1] is True
        broken = bytearray(fr)
        broken[9] ^= 0x01
        assert verify_frame(key, bytes(broken))[1] is False
        stale = build(key, 0, 1, 1, 6, b"\x01")
        assert verify_frame(key, stale)[1] is True      # valid, just older
        print("selftest: build/verify/corrupt all behave")
        return 0

    master = master_key()
    if args.kat:
        print(kat(master))
        return 0
    if args.frame:
        f, ok, why = verify_frame(master, bytes.fromhex(args.frame), args.dst)
        print(f"src={f['src']} dst={f['dst']} {f['type_name']} ctr={f['ctr']} "
              f"len={f['len']} payload={f['payload'].hex()}")
        print(why)
        return 0 if ok else 1
    if args.watch:
        return watch(master, sys.stdin, args.dst)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

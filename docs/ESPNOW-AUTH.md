# ESP-NOW link: authenticated, not encrypted

The firmware spec for the SSR node and its remotes. **Nothing here is implemented
yet** — this is the design of record, so the first line of code has a target.

The one-sentence premise: **messages are readable by anyone; each frame proves
which device sent it and that it is current, and nothing more.**

## Threat model — what this does and does not stop

Assumed: an attacker can receive every frame in the air, transmit frames of their
own, and replay anything they captured.

| Attack | Outcome |
|---|---|
| An outsider with an ESP32 sends `ON` | Rejected: no valid tag |
| An outsider replays a captured `ON` | Rejected: counter not greater than the last accepted |
| An outsider alters a byte in flight | Rejected: tag covers the whole frame |
| An outsider reflects A's frame back to A | Rejected: direction-separated keys |
| An outsider re-sends a command to a different device | Rejected: destination ID is in the tag's input |
| Reading the traffic | **Succeeds, by design.** No confidentiality is claimed |
| Extracting the key from flash | **Succeeds.** Readout protection is deliberately NOT enabled |
| Jamming, or a stolen remote | Not addressed |

The flash point is a stated assumption, not an oversight: this is an experiment,
**no eFuse is burned** — no secure boot, no flash encryption, no readout
protection. The design assumes the firmware cannot be inspected; anyone with
physical access can break that assumption, and that is accepted.

ESP-NOW's own encryption (LMK / CCMP) is deliberately **not** used. It would give
confidentiality and integrity for free; the spec declines the first and builds
the second.

## Decisions

| # | Decision | Made by |
|---|---|---|
| 1 | Authentication with a shared-secret MAC (HMAC-SHA-256), not signatures | spec: firmware is secret, so symmetric is the standard case |
| 2 | No encryption; ESP-NOW runs unencrypted (no LMK) | user |
| 3 | No eFuse, no secure boot, no flash encryption | user |
| 4 | One commander, fewer than ten remotes | user |
| 5 | Fixed-width struct + HMAC; no COSE, no CBOR | user: least code wins |
| 6 | Keys derived with HKDF-SHA-256 from one master held by the commander | spec §"Keys" |
| 7 | Strict anti-replay: accept only a counter greater than the last accepted (W = 1) | spec: the RFC 6479 window at its smallest, and the least code |
| 8 | Automatic resync after 3 consecutive rejects, by nonce challenge | user |
| 9 | Heartbeat 15 min, and the lease is also 15 min | user |
| 10 | Unicast only, with ack and retry; no broadcast | spec §"Delivery" |
| 11 | No on/off buttons in v1; remotes are commanded over USB serial | user |
| 12 | Relay is a documented future option, not code | user |

## Roles

- **Commander** — the XIAO on the SSR board. Drives `GATE_DRV` (D1 / GPIO3). Owns
  the load state and the master secret. `id = 0`.
- **Remote** — a XIAO that issues `ON` / `OFF`. `id = 1..9`. Holds only its own two
  keys.
- Both use the same source tree; the role is a build flag and an `id` in the
  gitignored header. Two PlatformIO environments, one codebase.

## Frame

Fixed width, big-endian, no optional fields:

| offset | size | field |
|---|---|---|
| 0 | 1 | magic `0xA5` |
| 1 | 1 | version `0x01` |
| 2 | 1 | source id |
| 3 | 1 | destination id |
| 4 | 1 | type |
| 5 | 1 | flags (reserved, `0`) |
| 6 | 2 | payload length, `0..32` |
| 8 | 4 | counter |
| 12 | n | payload |
| 12+n | 16 | tag = HMAC-SHA-256 truncated to 128 bits |

Minimum frame 28 bytes, maximum 60 — well inside ESP-NOW's 250-byte limit on the
C3. The tag covers a fixed context string followed by bytes `0 .. 12+n`, so a
frame cannot be reinterpreted in another protocol, and the length field means
trailing bytes cannot be appended silently.

Truncating to 128 bits is the documented choice: RFC 4868 §2.3 requires exactly
half the hash output for HMAC-SHA-256 in IPsec, i.e. HMAC-SHA-256-128, and §3.1
notes that at that length the attacker's odds are 1 in 2^128 regardless of which
SHA-2 variant is under it. Below 64 bits the forgery resistance stops being worth
claiming.

Types: `0x01` CMD_ON, `0x02` CMD_OFF, `0x03` HEARTBEAT, `0x04` STATE,
`0x05` RESYNC_REQ, `0x06` RESYNC_ACK.

## Keys

One 32-byte **master** on the commander only, in `include/secrets.h` (gitignored).
Per device and per direction, derived with HKDF-SHA-256 (RFC 5869):

```
salt = "ssr/v1"
K_up(i) = HKDF(master, salt, info = "remote->cmd|id=" + i, L = 32)   # remote signs
K_dn(i) = HKDF(master, salt, info = "cmd->remote|id=" + i, L = 32)   # commander signs
```

Remote `i` holds `K_up(i)` and `K_dn(i)` and nothing else. Two different labels
mean a remote cannot impersonate another remote, and neither end can reflect the
other's frame back at it. The commander derives a key when it needs it, so adding
a remote is a table entry, not a re-key of everything.

**The repository is public.** A master in a committed file is a published master.
`include/secrets.h` is in `.gitignore`; the spec, the README and the commit
messages must never contain it.

## Anti-replay

Each device keeps one counter, starting at 0, incremented for every frame it
sends (including retries — see "Delivery"), and one `last_accepted[peer]`.

A frame is accepted only if `counter > last_accepted[src]`. Nothing else: no
window, no tolerance for out-of-order, because ESP-NOW commands cannot arrive out
of order — a retry reuses the same counter and is therefore *identical*, and a
duplicate is exactly what must be dropped.

**Persistence, and why a reboot cannot rewind it:** the counter lives in NVS and
is written **once per 256 frames**, not per frame. On boot the device loads the
last written value, jumps forward 256, and writes again. A reboot therefore always
moves the counter *forward*, a crash costs at most 255 unused values, and flash
writes are one per boot plus one per 256 messages. At a 15-minute heartbeat plus
button presses, that is nothing. 2^32 values is 16 million such blocks — not a
constraint anyone will reach.

## Resync

Desync fails **closed**: the receiver rejects and the remote stops working. That
is an outage, not a compromise. Recovery must not weaken the guarantee, so it uses
a fresh challenge rather than a tolerance window:

1. A receiver that rejects **3 consecutive** frames from a known peer — tags
   valid, counters stale — sends `RESYNC_REQ` carrying an 8-byte random nonce.
2. The peer replies `RESYNC_ACK`: the nonce echoed, plus the counter it will use
   next.
3. The receiver sets `last_accepted[src] = next_counter - 1` and accepts from
   there.

A recorded `RESYNC_ACK` is useless because its nonce is old, and the receiver keeps
the last nonce it issued per peer. Resync requests are rate-limited (one per peer
per 60 s) so a replay flood cannot turn recovery into a denial of service.

## Delivery

Unicast only. ESP-NOW gives a delivery ack and a send callback on unicast and
neither on broadcast; unicast also keeps each command signed with that remote's
own key, where a broadcast would need a shared downstream key that lets any remote
forge the commander.

Send with up to **3 attempts**, 50 ms apart, **same counter each time** — the
receiver's strict counter makes the retries idempotent and free. Report the failure
on the serial console (v1 has no other UI).

## Heartbeat and lease

- A remote sends `HEARTBEAT` every **15 minutes**. The commander answers with
  `STATE` (its own signed frame, its own counter), so both directions stay warm
  and each side's counter advances.
- The commander drives the load **OFF** when it has accepted no fresh frame from
  the remote that last commanded it for **15 minutes**. A replayed heartbeat
  cannot renew the lease: renewal requires a counter that advances.
- Known cost of one number for both: a controller that dies with the load on
  leaves it on for up to 15 minutes, and "remote gone" is indistinguishable from
  "remote idle" for that long. Accepted deliberately — fewer moving parts.

Fail-safe at boot: `GATE_DRV` is driven LOW before anything else runs, as
`firmware/bringupB` already does.

## Arbitration

Several remotes, one load. **Last valid fresh command wins** — decided, with the
intent to change it if it feels wrong in use. The commander reports `STATE` to
every known peer after any change, so a remote sees the load's actual state rather
than assuming its own command stuck.

Consequence worth knowing: the lease is defined against "the remote that last
commanded", so an ON from remote B followed by silence from B takes the load down
even if remote A is still heartbeating. That is the intended reading of
"last writer wins", but it is the first thing to reconsider if it surprises you.

## Non-goals for v1

Encryption, confidentiality, OTA (ESP-NOW carries no IP), repeaters, buttons,
multiple SSR channels, and persistence of the *load* state across a commander
reboot (it comes up OFF).

## Implementation notes (from the bench)

The firmware is in `firmware/espnow/`; four rules came out of building it, and
each one cost a bench run to find.

- **Never send from inside the receive callback.** `esp_now_send` is asynchronous
  and its send callback is delivered by the same task that runs the receive
  callback, so waiting for delivery there always times out. The frame still goes
  out — so the symptom is not "nothing sent", it is three copies of every reply
  and `FAILED after 3 attempts` in the log. Replies are queued and sent from
  `loop()`.
- **A duplicate is not a replay.** A retry of the frame just accepted has
  `counter == last_accepted`; it is dropped silently and must not increment the
  reject counter, or a healthy link resyncs itself every time an ack is slow.
  Only `counter < last_accepted` is stale, and only that feeds the resync trigger.
- **Addressing is persisted, identity is not.** A learned MAC goes in NVS so a
  commander reboot can still speak; it is stored under `m<id>` and written only
  when it changes. The key is derived, never stored.
- **A known-answer vector is not optional.** The first bench comparison "failed"
  because `hexdump` truncated the tag to 15 bytes on a 33-byte buffer — a
  printing bug that looked exactly like a crypto mismatch. Without the KAT, the
  next tempting move is to change the crypto.

## Test plan — before any hardware

The protocol is host-testable, and the test that matters most is **two independent
implementations agreeing**:

1. **Known-answer vectors.** Fixed master, fixed ids, fixed payload, fixed counter
   → a fixed tag, checked in from a host-side Python implementation. The device
   must produce the same bytes. This is the interop test; without it, two
   implementations can each be self-consistent and wrong.
2. **Replay:** the same frame twice → second rejected; `counter - 1` → rejected;
   `counter + 1` → accepted.
3. **Resync:** stale counter ×3 → `RESYNC_REQ` emitted; the correct nonce-acK
   accepted; the same ACK replayed → rejected.
4. **Lease:** no fresh frame for 15 min → `GATE_DRV` low.
5. **Frame bounds:** payload 32 accepted, 33 rejected; 27-byte frame rejected;
   wrong magic, wrong version, unknown type rejected.
6. **Counter persistence:** simulate 300 sends, reboot, confirm the first counter
   after boot exceeds every value sent before it.

Run 1–3 and 5–6 on the host with no radio at all; 4 needs either a shortened
timeout build flag or a unit-testable state machine.

## Open items

- **Arbitration policy** (§ above) — the one unresolved behaviour.
- Relay: with unicast and a source ID inside the tag, a relay can forward bytes it
  cannot forge and the commander still knows the true sender. No code yet; noted
  so the frame does not need to change later.
- Gerbers/board: unrelated to this spec; the board is green at 1.5 mm mains
  copper.

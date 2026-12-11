# espnow — the authenticated link, built and on the bench

Two roles, one source tree:

| env | board | what it does |
|---|---|---|
| `commander` | the XIAO on the SSR board | owns the load, holds the master key, drives `GATE_DRV` |
| `remote` | a XIAO on a breadboard | issues `ON` / `OFF` from its serial console |

Design and threat model: [`docs/ESPNOW-AUTH.md`](../../docs/ESPNOW-AUTH.md).
No encryption and no eFuse — the traffic is readable and that is the point. Every frame carries a 128-bit HMAC-SHA-256 tag and a counter; the
receiver keeps the highest counter it has accepted per sender.

## Provisioning

`include/secrets.h` is **gitignored** (see the top-level `.gitignore`). Copy
`include/secrets.example.h` and fill in:

- `MASTER_KEY` — 32 random bytes, the same on every board
- `MY_ID` — commander `0`, each remote `1..15` (the default is role-based: 0 for
  the commander, 1 for a remote)
- `PEER_MAC` — remotes only: the commander's MAC, which it prints at boot

Losing or changing the master means reflashing every board. Publishing it means
every frame's authenticity is worthless — the repository is public.

## Build and flash

`pio` lives at `~/.local/venvs/platformio/bin/pio` on the MacBook (not on
`PATH`), and at `~/.local/bin/pio` on the laptop.

```bash
pio run -e commander -t upload      # the SSR board
pio run -e remote    -t upload      # a remote
```

Pinned to `platform = espressif32@8.0.0` / Arduino-ESP32 3.3.12, the same as
`bringupB`, so one toolchain builds both.

## Talking to it

Interactive, on the machine the board is plugged into:

```bash
~/.local/venvs/platformio/bin/python -m serial.tools.miniterm /dev/ttyACM0 115200
# quit: Ctrl+]
```

or from inside this project (it picks up the port and baud from the ini):

```bash
cd firmware/espnow && ~/.local/venvs/platformio/bin/pio device monitor
# quit: Ctrl+C
```

Scripted — a test, a cron job, or an agent — with `tools/espnow_console.py`:

```bash
~/.local/venvs/platformio/bin/python tools/espnow_console.py --cmd "status" --read 2
~/.local/venvs/platformio/bin/python tools/espnow_console.py --host laptop --cmd "on"
```

Four things that look like faults and are not:

- **115200 8N1, one reader at a time.** A second opener gets silence rather than an
  error, so close the first one.
- **No banner on connect.** It printed one at boot; type `help`.
- **Silence is normal.** It prints on events (a frame, a state change), not on a tick.
- **`pio device monitor` refuses piped input.** That is why the script exists.

## Console

115200 on the USB port; one command per line.

| command | role | what it does |
|---|---|---|
| `on` / `off` | both | commander: drive the load. remote: send `COMMAND` |
| `hb` | remote | send a heartbeat now instead of waiting 15 min |
| `state` | both | local state, counters, peer table |
| `id` | both | role, id, MAC, channel, counter block |
| `peers` | both | per-peer MAC, last accepted counter, rejects, nonce |
| `resync <id>` | commander | send a `RESYNC_REQ` to that peer |
| `list` | commander | the fleet table: id, enabled, MAC, last seen, last counter |
| `status` | commander | the load, its owner, the lease left, then `list` |
| `status <id>` | commander | one remote's detail |
| `toggle` | commander | flip the load (console only — never a wire message) |
| `enable <id>` / `disable <id>` | commander | revoke a remote's commands without reflashing |
| `forget <id>` | commander | drop the row; it reappears on its next heartbeat |
| `test` | both | print the known-answer tag (`tools/espnow_check.py --kat`) |
| `again` | both | re-send the last frame unchanged — a duplicate |
| `older` | both | re-send the previous frame — now stale, must be rejected |
| `corrupt` | both | re-send the last frame with one payload bit flipped |

The last three exist so the security properties are *demonstrated* on hardware
rather than asserted in a document.

## What was verified on the bench (2026-12-10)

Commander on the MacBook (`/dev/ttyACM0`, `1C:DB:D4:EA:CD:1C`), remote on the
laptop (`1C:DB:D4:ED:18:88`), both on channel 6.

- **Known answer:** device prints `d3414cc3b044381ce3191eb18d0eef28`;
  `python3 tools/espnow_check.py --kat` prints the same. The two implementations
  agree on the frame layout and the HMAC, which is the only test that catches a
  self-consistent-but-wrong pair.
- **Interop:** every frame in both directions was re-verified by the Python
  implementation from its hex on the console — 5 commander→remote `STATE`
  frames and 2 remote→commander `COMMAND` frames, `0 bad`.
- **Command path:** remote `on` → commander `STATE ON (commanded by id=1)`;
  `off` → `STATE OFF`. The load pin follows.
- **Replay of an older genuine frame** (`older`): the receiver logs
  `RX reject: stale (src=1 type=1 ctr=771, last=772)` and does not act.
- **Modified frame** (`corrupt`): `RX reject: bad tag (src=1 type=3 ctr=773)`.
- **Duplicate** (a retry of the frame just accepted): dropped silently, and it
  does not count towards a resync.
- **Resync:** commander `resync 1` → `RESYNC_REQ` with an 8-byte nonce →
  remote replies `RESYNC_ACK(nonce, next counter)` → commander logs
  `resync: id=1 accepted, will accept counters > 1542`. A recorded ACK would
  fail the nonce check.
- **Counter persistence:** across reboots the counter advances by a 256 block
  each time (256 → 512 → … → 2816), so a reboot can never rewind freshness.
- **Peer persistence:** after a commander reboot the boot banner shows
  `restored peer id=1 mac=1C:DB:D4:ED:18:88`, so it can speak before the remote
  next calls.

### Fleet management, verified the same way

- `list` shows the one remote: id 1, enabled, MAC, last seen, last counter.
- `disable 1`, then a fresh `on` from the remote: the load stays OFF, `owner=none`,
  and the counter still advances — the frame was authentic and fresh, it was
  simply not acted on.
- `enable 1`, then `on`: `load=ON owner=remote lease=896s`.
- `forget 1` → `list` empty; the remote's next heartbeat recreates the row,
  enabled by default, with the MAC learned again.

## Three defects the bench found, all fixed here

1. **A reply sent from inside the receive callback never acks.** `esp_now_send`
   is asynchronous and its send callback is delivered by the same task that is
   running the receive callback, so waiting for it there always timed out: the
   frame still went out, and the retry logic sent it three times. Replies are now
   queued and sent from `loop()`.
2. **A duplicate must not count towards a resync.** The first version counted
   any frame with `counter <= last_accepted` as a replay, so every retry pushed a
   healthy link towards a pointless resync. Equal-to-last is a duplicate of the
   frame just accepted and is dropped silently; only strictly lower is stale.
3. **`hexdump` truncated the tag to 15 bytes** (a `w + 3 < cap` test on a 33-byte
   buffer), which is how the first known-answer comparison looked like a crypto
   mismatch. The KAT caught it before anything was trusted.

And one near-miss worth recording: the nonce was built by shifting one 32-bit
value by `8 * i` for `i` up to 7 — undefined behaviour, and on this hardware it
produced a nonce whose two halves were identical (`627e4a3f627e4a3f`), halving
its entropy. It is now two draws of four bytes.

## Naming: the device has none, on purpose

A remote stores an id and two derived keys. It stores no name, so there is
nothing to rename on it, and no `RENAME` command exists. A label would only ever
be a row about the device, and the commander's `list` already prints the MAC and
the id.

Human names — "the espresso machine", "the fan" — live outside the firmware
entirely (see `map.md` in this directory). That keeps the device untouched when
a load is re-purposed: you change the map, not the hardware.

## Deliberately not here

Buttons, LED feedback, OTA, repeaters, multiple channels, encryption. The lease
is 15 minutes (same as the heartbeat) by request, so a controller that dies with
the load on leaves it on for up to 15 minutes — see the doc's open items.

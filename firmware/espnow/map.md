# Names live here, not in the firmware

The devices carry an id and two derived keys. Nothing else. A remote has no name
to set, so there is no `RENAME` command and nothing to reflash when a load is
repurposed — you edit this file instead.

Two different things get names:

- a **node** — a commander with a load on it (id 0 on the wire)
- a **remote** — a hand-held controller (ids 1..15)

`map.local.json` (gitignored, this machine only) is the map. `map.example.json`
is the shape, committed.

```json
{
  "nodes":   [{"id": 0, "name": "hot air gun", "mac": "…", "host": "hermes", "port": "/dev/ttyACM0"}],
  "remotes": [{"id": 1, "name": "bench remote", "mac": "…", "host": "laptop", "port": "/dev/ttyACM0"}]
}
```

Resolution is deliberately boring: a name maps to a node, and a node is reached
over the port on the host that has it plugged in. "Turn on the hot air gun" means
send `on` to that node's console. If a name is `null`, ask — do not guess from the
MAC or the id.

When a device is re-purposed ("I'll use the hot air gun switch as the ultrasonic
cleaner switch"), the physical device, its id and its keys do not change. Only
the `name` in this file does, with a `since` date. That is the whole point of
keeping names out of the hardware.

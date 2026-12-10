# PCB status — complete, and honest about what that means

The board is **generated**, not drawn: `tools/gen_pcb.py` places the parts,
`tools/route.py` routes them, `tools/check_board.py` gates the result. Nets come
from the schematic netlist export, so the board cannot disagree with the
schematic about connectivity.

## What works

- 18 footprints on a 150 × 45 mm outline: **12 parts placed by the zone packer**
  (mains / barrier / logic), the **XIAO socket block** (J1 + J2, one locked
  group — see "The XIAO socket" below), and the **4 M3 mounting holes**. No
  courtyard overlaps. The outline is sized to the packed parts — see "Board
  size" below.
- **11 of 11 nets routed** from `kicad-cli sch export netlist`: 131 track
  segments, 5 vias, 817 mm of copper (the longest net is GND at 170 mm).
  106 segments on F.Cu, 25 on B.Cu; widths used are 1.5 mm (mains), 0.6 mm
  (5 V/GND) and 0.4 mm (signal).
- `xiao-ac-ssr.kicad_dru` carries the isolation barrier as a machine-checked
  rule: **3 mm clearance between mains nets and everything else**, and a
  **1.5 mm minimum mains track width**. Both are DRC rules, not conventions —
  eroding either one fails the gate.
- DRC: **0 errors, 0 warnings.**
- Every footprint id carries its **library nickname** (`Resistor_THT:R_Axial_…`,
  not `R_Axial_…`), so "update footprint from library" works — the workflow a
  part swap needs. `FootprintLoad()` was dropping it on placement. See
  "The nickname defect this board inherited".
- **The committed board is the generated board**: `tools/check_regen.py`, the
  fifth gate, regenerates in a throwaway copy of `tools/` and compares every
  footprint and copper item against `xiao-ac-ssr.kicad_pcb` (18 and 136 today).
- **The socket rows say which pin is which.** `J1`/`J2` have their own symbol
  whose pins carry the module's names, and `tools/check_netlist.py` asserts
  they reach the netlist — so `J1.2 = D1/GPIO3 = GATE_DRV` is in the artifact,
  not in a comment. See "The socket symbol" below.
- **The board says which terminal is which, in words.** `MAINS IN` over J3,
  `LOAD OUT` under J4, `L` and `N` at each terminal's own pad, and a three-line
  legend saying which conductor is switched. `tools/check_board.py` asserts both
  the wording and the placement — see "What the silkscreen says" below.

## What the silkscreen says

Nine board texts, all on F.Silkscreen, from one table (`gen_pcb.SILK`):

| Text | Where | Why |
|---|---|---|
| `MAINS IN` | above `J3` | the cord end |
| `L` / `N` | under `J3.1` / `J3.2` | pole identity at the pad |
| `LOAD OUT` | below `J4` | the load end |
| `L` / `N` | under `J4.1` / `J4.2` | pole identity at the pad |
| `L = HOT (LINE)` | legend | what the letters mean |
| `N = NEUTRAL` | legend | what the letters mean |
| `N PASSES THROUGH` | legend | **only L is switched** |

The last line is the one that carries weight. This is a **single-pole** switch in
the line conductor: `N_AC` runs from `J3.2` straight to `J4.2` and is never
broken. Wire the two blocks the other way round and the triac ends up switching
neutral — the load then sits at line potential while the board believes it is
off, which is the classic way a two-wire appliance kills somebody. The blocks
are identical parts and the board is symmetric enough to invite the mistake, so
the labels are not decoration; they are the only thing distinguishing the two
ends at assembly time.

Two assertions in `check_board.py`, because DRC sees silkscreen as geometry
only — it will object to silk over a pad and say nothing about a board that
letters the hot terminal N:

1. **every string in the table is on the board where the table puts it** —
   deleting or moving a label is a gate failure, not a cosmetic edit. (This is
   also the one thing `check_regen.py` cannot see: it compares placement and
   copper, not text.)
2. **each pole letter is the nearest silk text to a pad on the net it claims** —
   an existence check passes a swapped pair; a proximity check does not. The
   limit is 8 mm, so a letter dragged away from its pad also fails.

`tools/tests/test_board_gate.py` breaks all of it: a swapped `L`/`N` pair, a
deleted terminal name, and a letter moved off its pad. The letters sit 0.6 mm
below each block's pin-1 triangle and 1.2 mm below its body outline (measured on
the ink: the `L` glyph's top edge is at y = 20.73 and 34.38 mm against triangles
ending at 20.12 and 33.75), and DRC reports no silk violation.


## The XIAO socket (the defect this board inherited)

`J1`/`J2` were two *independent* generic 1×7 sockets, and the packer chose their
separation: **6.10 mm** (x = 131.825 and 137.925). Pitch ✓, 7 + 7 = 14 pins ✓,
netlist right, ERC clean, DRC clean, 11/11 nets routed — and **the module cannot
physically seat**, because a XIAO needs the two rows **15.24 mm** apart. This
board was copied from `xiao-ac-dimmer`, so it inherited the defect rather than
making it; it was measured here (pads at x = 131.825 / 137.925) before anything
was changed, not assumed from the sibling.

Nothing in the pipeline was wrong. Every footprint was individually valid and
the nets were correct; **the mating interface only exists in the pair**, and no
ERC or DRC rule looks at a pair. A generic 1×7 socket has no idea it is half of
a module socket. Assertion against the mating part's own numbers is the only
defence, which is why `check_board.py` now measures the pair.

**The number, and where it comes from.** Not from the report: from the mating
part's own KiCad footprint — `OPL_Kicad_Library`,
`Seeed Studio XIAO Series Library/XIAO-ESP32-C3-DIP.kicad_mod`
(github.com/Seeed-Studio/OPL_Kicad_Library). Its two rows put their pads at
**y = ±7.620 mm → 15.24 mm** apart, 7 pads per row on 2.54 mm, module body
**17.8 mm** across the rows and 21.0 mm along them — the wiki's 21 × 17.5 mm
drawing agrees to the tenth of a millimetre. `XIAO["row_sep"]` carries the
number with the source in a comment.

What the fix changes in `tools/gen_pcb.py`:

- **`XIAO`** is the module's geometry in one table (`row1_x`, `pin1_y`, `pitch`,
  `per_row`, `row_sep`, `width`, the module's overhangs at each end, the
  socket's own drill and Seeed's pin drill).
- **`place_xiao()`** places *both* rows from that one entry and locks them. It
  moves each row's **pad 1** onto the wanted point rather than setting the
  footprint's position, which would silently assume the footprint's origin is
  its pad 1 — true for KiCad's `PinSocket_1x07` today, and exactly the kind of
  assumption this change exists to stop making.
- The two rows are **one `XIAO_SOCKET` PCB_GROUP**: one part, 14 holes, one
  placement. They are out of the packing strips, so the packer cannot choose
  their separation again.
- **`xiao_envelope()`** is the 17.8 × 20.955 mm area the module body occupies
  over the sockets, drawn on **F.CrtYd**. It is a keepout both ways: the gate
  fails if any other footprint reaches into it, and the packer refuses to place
  a part there.

**Which physical side is which.** Both rows' pad 1 is at the **USB-C end**
(y = 13 mm, towards the top edge), because the module's pin 1 is at its USB-C
end. From the top with the USB-C connector up: **J1 (x = 130 mm) is the module's
left column, D0…D6** top to bottom, nearest the mains section, and **J2
(x = 145.24 mm) is its right column — 5V, GND, 3V3, D10, D9, D8, D7**. The pins
this board uses are **J1 pad 2 = D1/GPIO3 = `GATE_DRV`** (the opto's trigger) and
**J2 pad 1 / pad 2 = `+5V_XIAO` / `GND`** — i.e. the first two of the right-hand
column. A row reversed 180° puts the trigger on the wrong pin and swaps 5 V and
GND, with every net still "correct"; both are now gate failures. The schematic
says the same thing in the symbol itself now, not only in a `val` field — see
"The socket symbol" below.

**Board area: it fitted without growing.** The block sits where the two loose
sockets were (x 128.72 → 146.52, 3.48 mm from the right edge) — the same
coordinates the dimmer ended up with, because the module's envelope is what
decides the block's size, not the packing. The board stayed **150 × 45 mm**; only
`J2` moved, 9.14 mm to the right, which is a **new routing**, not the old one
carried over: 131 track segments and 5 vias instead of 137 and 6, 817 mm of
copper instead of 794. 11/11 nets and 0 errors / 0 warnings are re-measured
claims, and `tools/check_regen.py` re-derives the board from the generator to
prove the committed file is that result.

## The socket symbol (the same defect, one layer up)

`J1`/`J2` were generic `Conn_01x07` symbols as well, so the *schematic* said
`Pin_2` where the board meant `D1`, and the only thing joining the two was a
comment — the same shape of defect as the rows 6.10 mm apart: every tool
passed, and a reviewer had to take the pinout on trust. ERC cannot see it
either; a renamed pin moves no net. This is the dimmer's pass
(`xiao-ac-dimmer` `5f3ee7f`) applied here one generation later, with this
board's own two wired pins — `J1.2 = GATE_DRV`, `J2.1`/`J2.2 = +5V_XIAO`/`GND`.

Each row now has its own symbol whose 7 pins carry the module's own names:
`D0..D6` on J1, `VBUS, GND, 3V3_OUT, D10, D9/BOOT, D8, D7` on J2, pin 1 at the
USB-C end on both. The exported netlist carries them
(`(node (ref "J1") (pin "2") (pinfunction "D1") ...)`), and
`tools/check_netlist.py` asserts all 14 against `gen_sch.XIAO_ROWS`.
`tools/tests/test_pin_names.py` breaks that three ways and requires the report:
a pin renamed (nothing else in the pipeline notices), the rows put back to
`Pin_1..Pin_7`, and a row renumbered (both this check and the net membership
check fire). Each case calls the netlist gate on a *doctored copy* of the
schematic on purpose: `ci.sh`'s first check regenerates the committed file, so
a hand-edit there is caught as staleness before the netlist gate sees it.

**Where the symbol lives.** `symbols/xiao-ac.kicad_sym`, written by
`gen_sch.py` from `XIAO_ROWS` and read back through `kicadlib` exactly like a
stock library — so the file and the copy the schematic caches in `lib_symbols`
are the one definition. `sym-lib-table` points at it through `${KIPRJMOD}`,
`tools/ci.sh` hashes it together with the schematic (a stale copy fails the
gate), and ERC's "library symbol issues" check compares cache against library
as a second line of defence.

**Why not Seeed's own symbol?** They publish one for the C3 in
`OPL_Kicad_Library`, and it is the *SMD* variant: 22 pins — the 14 side pins
plus 8 castellated pads (`EN`, `VBAT`, `MTDI/MTDO/MTMS/MTCK`) — numbered 1..14
continuously across the two columns, ascending from the far end on the second
one. This board carries the module's *DIP* socket: 14 holes, two `1x07`
footprints each numbered 1..7 with pin 1 at the USB-C end. Their symbol would
put eight pins in the netlist with no hole to go into and renumber both rows;
and their DIP symbols (RP2350, nRF54LM20A) number the columns the same 1..14
way, so there is no per-row-numbered 14-pin symbol to borrow. The **names** are
theirs; the symbol is this project's.

The mapping, for anyone who has to convert between the two numberings. The
module's own numbers are Seeed's: the D0..D6 column is 1..7 from the USB-C end,
the other column is 14..8 from that end — which is what both their DIP and SMD
footprints for the C3 do, checked pad by pad against each other:

| socket | module pin | name |
| --- | --- | --- |
| J1.1 | 1 | D0 |
| J1.2 | 2 | D1 (GPIO3) — `GATE_DRV`, the opto's trigger |
| J1.3 .. J1.7 | 3..7 | D2 .. D6 (unused on this board) |
| J2.1 | 14 | VBUS (the 5 V feed) |
| J2.2 | 13 | GND |
| J2.3 | 12 | 3V3_OUT (unused) |
| J2.4 | 11 | D10 |
| J2.5 | 10 | D9/BOOT |
| J2.6 | 9 | D8 |
| J2.7 | 8 | D7 |

The symbol is drawn to the module's geometry where that is meaningful: 2.54 mm
pin pitch (Seeed's symbol spreads the same 7 pins over 3.81 mm to buy label
room) and a body as long as the module — 20.955 mm, i.e. 2.921 mm past pin 1
and 2.794 mm past pin 7, the overhangs `gen_pcb.XIAO` measures the courtyard
with — with the pin-1 end marked `USB-C end` at the top of both. It is 10.16 mm
*across*, which is not the module's 17.8 mm: the symbol is one row of holes,
not the module, and the description property says so.

**The board did not change.** Regenerated and compared item by item against the
committed board: 18 footprints, 136 copper items, 5 drawings, one group —
identical apart from J1/J2's value field, which now names the module
(`XIAO-ESP32C3 left D0..D6`); `tools/check_regen.py` says the same thing from
the other direction. 11/11 nets routed, ERC 0 violations, DRC 0 errors /
0 warnings.

## Mounting holes

Four M3 clearance holes, one per corner, 5 mm inset from both edges:
`MountingHole:MountingHole_3.2mm_M3`, a non-plated 3.2 mm hole with no pad and
no net. Each owns a **6 mm-diameter copper-free disc** — no track, via or pad
edge within 3 mm of the hole centre — because an M3 screw head sits over it.
They carry `exclude_from_bom` / `exclude_from_pos_files`. The pass is the
dimmer's `a32a414` applied to this board, one generation later.

Measured on the committed board (the gate prints this):

| hole | position | nearest board edge | closest copper to the centre |
| --- | --- | --- | --- |
| H1 | (5, 5) | 5.00 mm | 6.051 mm (`L_IN`, 1.5 mm track) |
| H2 | (145, 5) | 5.00 mm | 7.969 mm (`J2.1`) |
| H3 | (5, 40) | 5.00 mm | 10.067 mm (`N_AC`) |
| H4 | (145, 40) | 5.00 mm | 14.778 mm (`J2.7`) |

What fell out of adding them:

1. **The corner courtyards forced the packing in.** Each hole's courtyard
   reaches 3.45 mm back from its centre, so the packing strips start 9 mm from
   the top edge instead of hugging the outline. **Nothing else about the routing
   changed**: all 143 copper items on the new board are the old routing
   translated **+3.0 mm** in y, item for item (measured by comparing the two
   boards' copper sets). Still 11/11, still 0 errors and 0 warnings.
2. **The outline did not grow.** The holes sit at y = 5 and y = 40, and the only
   parts deep enough to reach the bottom pair's courtyards (y 36.55 … 43.45) are
   Q1/J4 in the mains strip and PS1 across the barrier — all between x = 19 and
   x = 99.4, clear of both corners. 150 × 45 mm stands. The corner-copper
   question in the card that requested this pass — "the SSR's copper spans
   nearly the full outline and I have not measured the corner clearance" —
   measured **empty**: the nearest copper to any hole is 6.05 mm from its centre,
   twice the 3 mm spec radius.
3. **The keepout is inflated by the copper that has to pass it.** Blocking cell
   *centres* at the 3 mm spec radius is not enough: a 1.5 mm mains track laid on
   the last free cell still puts its edge 0.75 mm inside the disc.
   `MOUNT_BLOCK_R` is the spec radius plus half the widest track plus the
   half-cell diagonal. On the dimmer this was measured as a real violation
   (LOAD_L's edge 2.86 mm from H1); on **this** board the corners were already
   clear, so the keepout never bound — it is carried because the placement is
   free to move again, not because it was needed here. A pure-function test pins
   the inflation so it cannot be quietly dropped.

## The nickname defect this board inherited

`xiao-ac-ssr` was generated from the dimmer's tools *before* the dimmer's
`a32a414`, so it inherited that board's footprint-library defect: **every one of
its 14 footprint ids had no `Lib:` prefix** (`TO-220-3_Vertical`, not
`Package_TO_SOT_THRU:TO-220-3_Vertical`). The geometry is embedded in the board
and fab is unaffected, but "update footprint from library" can never work
without the link — and that is the whole workflow for swapping a part.

This is what the new gate found on the *unmodified* board, before anything was
fixed — 19 failures, all real:

```
0 error(s), 0 warning(s)
19 board problem(s) DRC cannot see:
  FAIL  C1: footprint id 'CP_Radial_D8.0mm_P3.50mm' carries no library nickname, so 'update footprint from library' cannot work
  ...
  FAIL  0 mounting hole footprint(s) on the board, 4 in gen_pcb.MOUNTING
```

So the answer to the card's question — "check whether the library-nickname
defect was inherited too" — is **yes**, measured rather than assumed, and DRC
had said 0 errors and 0 warnings about it both times.


## Board size

**150 × 45 mm = 67.5 cm²**, down from **150 × 95 mm = 142.5 cm²**.

The board was built as the dimmer's sibling, so it inherited the dimmer's
outline — and with it the dimmer's dead band. Its 14 parts span **33.8 mm**
vertically (then y 6 → 39.8 mm; y 9 → 42.8 mm now that the mounting holes pushed
the packing down 3 mm), so 95 mm was carrying **55 mm of empty board** below the
last row (plus the router's unused corridors above and below it). Nothing had
flagged it, because the outline is an input to the pipeline, not a result of it.

The height is now sized around the packed parts (`BOARD_H` in
`tools/gen_pcb.py` carries the reasoning), by the same rule the dimmer's 57 mm
came from:

- **Height 45 mm.** 9 mm above the first row, 33.8 mm of parts, 2.2 mm below the
  last row. The **9 mm at the top** is what the mounting holes cost: their
  courtyards reach 3.45 mm back from y = 5, so the packing had to move down from
  y = 6 (see "Mounting holes"). It cost no copper — the routing is the old
  routing translated 3 mm.
- **Width stays 150 mm.** The parts span 135.7 mm, already ~10% over.
- **The floor is 40 mm.** Shrinking removes the router's spare corridors, so a
  smaller board is a *new* routing claim: 40, 41, 42, 43, 44 and 45 mm were each
  regenerated end-to-end and each reported **11/11 nets** with 0 DRC errors and
  0 warnings. 39 mm is where it starts warning. 45 is used rather than 40 —
  five spare millimetres are not worth chasing the minimum. (The 40 mm floor was
  measured *before* the mounting holes; 45 mm is re-measured *with* them and is
  unchanged, so it still stands as the shipped height.)
- **Nothing else changed:** the placement, the 3 mm barrier rule, the 137 track
  segments and 6 vias are the same as at 95 mm, and `check_regen.py` still finds
  the committed board identical to the generated one.

## Reproducibility — what is and is not exact

| artifact | reproducible? | how it is checked |
| --- | --- | --- |
| `xiao-ac-ssr.kicad_sch` | **byte-identical** | `ci.sh` regenerates and compares hashes |
| `symbols/xiao-ac.kicad_sym` | **byte-identical** | hashed with the schematic by `ci.sh` |
| `xiao-ac-ssr.kicad_dru` | **byte-identical** | measured stable; regenerated by `gen_pcb.py`, not gated |
| `xiao-ac-ssr.kicad_pcb` | **geometry only** | `tools/check_regen.py` |

The board file is not byte-reproducible and cannot be made so cheaply: pcbnew
stamps a fresh UUID on every footprint, pad, track and text it creates, and
KiCad writes those items back in its own order. What *is* reproducible is the
board itself — measured: **18/18 footprints and 143/143 tracks+vias identical**
between two consecutive runs *and* identical to the committed board. So the gate
compares the geometry, which is the part a person would have had to edit to fake
something.

The gate has teeth: nudging `MOV1` 0.5 mm by hand in the committed
`xiao-ac-ssr.kicad_pcb` makes it exit 1 and name the part —

```
FAIL: footprints differ -- the committed board is not what the generator produces
  only in the committed board: ('MOV1', 'S14K150', 7.025, 24.25, 0.0, 0)
  only in the generated board: ('MOV1', 'S14K150', 6.525, 24.25, 0.0, 0)
```

…and so does moving a **mounting hole** 0.5 mm, which is the other half of the
same question (a hand-moved hole is caught here *and* by the geometry gate in
`check_board.py`, by two independent measurements):

```
FAIL: footprints differ -- the committed board is not what the generator produces
  only in the committed board: ('H1', 'MountingHole_3.2mm_M3', 5.5, 5.0, 0.0, 0)
  only in the generated board: ('H1', 'MountingHole_3.2mm_M3', 5.0, 5.0, 0.0, 0)
```

One more piece of churn, for the record: `gen_sch.py` writes a minimal
`.kicad_pro`, and KiCad rewrites it with its full set of board defaults whenever
a netlist export runs (i.e. on `gen_pcb.py`, not on `ci.sh`). The committed file
is the generator's minimal one, so the **gate** leaves a clean tree; a routing
run can leave `xiao-ac-ssr.kicad_pro` modified, and that diff is KiCad's
bookkeeping rather than anything the design depends on.

## The two router bugs this board found

Both were found by measuring, not by guessing, and both were real modelling
faults in the code copied from the dimmer:

1. **Net ordering.** The router ordered nets by the *shortest* pad-to-pad hop,
   with 2-pad nets first. That put `TRIAC_G` (whose far hop is 20 mm) ahead of
   `LOAD_L` (41 mm across, but only a 16 mm local hop) — and TRIAC_G's 1.5 mm
   trace up the side of the triac then sealed `LOAD_L`'s only escape from
   Q1.2. Now ordered by the **longest** hop: a net with one tight pair and one
   far pad still has to reach the far pad, and that is what blocks other pads.
2. **Pad keepouts were discs sized for a signal track.** `_pad_disc` used
   `max(pad size)/2` as a radius and assumed the routing track's half-width was
   `WIDTH_SIGNAL/2` = 0.2 mm, whatever the net. A TO-220 pad is a
   1.905 × 2.0 mm **rectangle** whose corner is 1.38 mm from the centre, not
   1.0 mm, and a mains trace is 1.5 mm wide, not 0.4 mm — about 0.9 mm of
   unmodelled metal per side. Measured consequence on this board: `LOAD_L` ran
   within **0.02 mm** of Q1.1's pad (4 clearance errors; 28 shorts and 26
   solder-mask bridges in the 2.8 mm experiment). Pads now block as
   **bounding boxes** inflated by the board clearance *plus the routing net's
   own half-width* plus the grid's half-diagonal, and the same box model is used
   when opening a pad for its own net. Bounding boxes also handle rotated pads
   (a resistor on its side) for free.

The dimmer's board can pick both fixes up by copying `tools/route.py`; nothing
in them is specific to this circuit.

## The mains-width experiments (measured)

The trace has to reach the triac's **middle** pad, and its two neighbours sit one
2.54 mm pitch either side: 3.175 mm edge to edge. Tried, end to end:

| mains width | IPC-2221 carry (1 oz, 10 °C) | result |
| --- | --- | --- |
| 1.5 mm | 3.21 A | **11/11 routed, DRC 0/0** — this is what shipped |
| 2.0 mm | 3.95 A | 10/11: `no path J4.1 -> Q1.2, pad-veto 132/144, free 12 cells, no path` |
| 2.8 mm | 5.05 A | 10/11, plus 28 shorts and 26 mask bridges from the pad-entry modelling above |

Pure DRC geometry would allow 2.775 mm there; the 0.5 mm grid plus its safety
slack caps the model at 2.067 mm; reality caps it lower still, because the
neighbours' copper and the already-routed neighbours close the approach. The
ceiling is therefore copper- and geometry-bound at the family's 3.15 A, not
triac-bound: the BTA16 is a 16 A part. See DESIGN.md decision 9 and
`docs/ninny-brief.md` for what it would take to lift it.

## What does not work yet

- **The corner keepouts have never bound here.** They are carried for the next
  placement, not for this one: on this board the corners were already clear
  (nearest copper 6.05 mm from a hole centre) and the routing is the pre-hole
  routing translated 3 mm. The *dimmer* is where the inflation was measured
  against a real violation. See "Mounting holes".
- **No copper pour on either layer.** Deliberate: the 3 mm barrier is easier to
  guarantee without one and this board has no thermal need for it.
- **The approach into Q1.2 is a one-cell corridor** in the router's grid, i.e.
  the trace arrives straight down the pad's own column. That is the correct
  geometry for a middle pad in a pin row, and it is stable *for this placement*
  — but it is the thing to re-check first if the placement ever changes.
- **Routing quality**: 137 segments for 11 nets, with several short zig-zags
  where the maze router steps around a via or a pad. Not beautiful; DRC-clean,
  and the generator reproduces it exactly.
- **Silkscreen**: reference designators are placed by `AutoPlaceFields()` and it
  does not clear every overlap. `check_board.py` reports 0 warnings here, but
  the silkscreen was never *designed*, only auto-placed.

## Gerbers

```sh
./tools/gerbers.sh        # build/gerbers/ (27 files) + build/xiao-ac-ssr-gerbers.zip
```

Exported and present, 52 KB zipped. **Not yet opened in a gerber viewer, and not
DFM-checked against any fab's rules.** Do that before ordering; a clean DRC is
not a fab's design-rule check.

## Safety status (unchanged, and not affected by any of the above)

DRC clean is still not a safety certificate. The barrier is geometry the tool
checks; the parts, the creepage standard, the enclosure, the GFCI test and the
500 V insulation test are what make it survivable. And a triac fails **short**:
put a mechanical switch in the cord. See DESIGN.md.

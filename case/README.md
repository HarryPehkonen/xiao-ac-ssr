# Case for the xiao-ac-ssr board

A two-part, screw-closed enclosure for the SSR board, modelled in build123d from the board's own
coordinates. Nothing here is transcribed by hand: the pillar positions are the mounting holes in
`../xiao-ac-ssr.kicad_pcb`, shifted by one wall thickness into case coordinates.

## Build it

```bash
~/.venvs/cad/bin/python case.py     # 5 s: writes out/case_base.{step,stl}, out/case_lid.{step,stl}
~/.venvs/cad/bin/python render.py   # a three-view PNG, to look at without a slicer
~/.venvs/cad/bin/python verify.py   # checks the features against the board; exit 1 on failure
```

STEP and STL are both written — STEP for a slicer that imports it, STL for one that does not.

## The shape, and why

| | |
|---|---|
| outside | 157.8 × 60.8 × 38.9 mm |
| cavity | 153.0 × 56.0 × 33.5 mm |
| cavity height | floor 2.4 + standoff 9.0 + board 1.6 + tallest part 20.4 + air 2.5 |
| pillars | Ø 9 × 9 mm, extruded from the floor, at the board's four holes |
| pilot | Ø 2.6, 10.5 mm deep — takes a #5 sheet-metal screw or a thread-forming M3 |
| cord holes | Ø 8, one in each end wall |
| fasteners | four, shared: through the lid, through the board, into the pillars |

Decisions that came from answers rather than from the board:

- **The load cord runs internally to the far end.** J4 is at the same end as J3, so the load
  cord enters an 8 mm channel along the y=45 wall and leaves through the far end wall. One cord
  hole at each end, as asked.
- **Printed cord grips** — a tie-down arch just inside each cord hole, so a cable tie loops the
  cord and the arch. That takes a pull without extra hardware.
- **Vents in the lid, intakes in the floor**, aligned over Q1's end: 3–5 W in a closed box needs
  a chimney, and DESIGN.md says the board needs no heatsink in open air.
- **The USB-C opening is in the back wall**, on the port's axis: 2.2 mm above the PCB, centred
  between the socket rows at x 130.00 and 145.24. The socket rows span y 13 → 28.24, so the
  module's pin-1 end — the USB-C end — faces the y=0 wall.

## Two things to check against the real board

1. Which edge the module's USB-C faces. The model says y=0, derived from the socket placement
   and the repo's note that pin 1 is the USB-C end.
2. The mains cord's outside diameter. The model uses Ø 8 mm.

## Clearances

1.5 mm between the board and the walls, 2.5 mm of air above the tallest part, 9 mm of standoff —
   deliberately generous, because it is also the room the load cord has.

Chamfers: 1 mm on the base's four corners and its mouth rim, 1 mm around the lid's perimeter,
0.6 mm on the cord-hole rims. `case.py` applies them edge by edge and prints how many took,
because a blanket chamfer over every vertical edge silently catches the cord-hole rims and then
fails outright.

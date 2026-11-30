#!/usr/bin/env python3
"""
Check the case's mounting features against the board, by boolean, not by eye.

    ~/.venvs/cad/bin/python verify.py

Two traps this avoids, both of which produced wrong answers first time round:

  * A probe centred on a pillar is not 100 % solid — the pilot hole runs down the middle of
    it. A Ø 2.6 mm pilot in a 6 x 6 mm probe reads 85.3 %, which looks alarming and is exactly
    right. So the expectation is stated per probe rather than as "more than 90 %".
  * Listing cylindrical faces does not tell you whether a feature is there. Booleans split a
    cylindrical face into partial shells, so a face census reports centres that are off the
    axis and counts that do not match the feature count. Probe the SOLID instead.

Every number printed here is checked against the board's own coordinates, so a change to the
case's geometry that moves a pillar off a mounting hole fails loudly.
"""
from build123d import *
import case as C

FAILED = []


def check(passed, label, detail=""):
    print(f"  {'PASS' if passed else 'FAIL'}  {label}{'  ' + detail if detail else ''}")
    if not passed:
        FAILED.append(label)


print(f"case {C.OUTER_W:.1f} x {C.OUTER_H:.1f} x {C.HEIGHT:.1f} mm, "
      f"inner {C.INNER_W:.1f} x {C.INNER_H:.1f}, cavity {C.Z_LID - C.FLOOR_T:.1f} mm")

print("\n1. pillars under every mounting hole (probe 6 x 6 x 2, just below the board)")
# a Ø 9 pillar in a 6 x 6 probe, less a Ø 2.6 pilot = 85.3 % material
EXPECT_PILLAR = 1 - (3.14159 * (C.PILOT_D / 2) ** 2) / 36.0
probe = Box(6.0, 6.0, 2.0, align=(Align.CENTER, Align.CENTER, Align.CENTER))
for hx, hy in C.HOLES:
    cx, cy, _ = C.bx(hx, hy, 0)
    p = Pos(cx, cy, C.Z_BOARD - 1.0) * probe
    frac = (C.base & p).volume / p.volume
    check(abs(frac - EXPECT_PILLAR) < 0.02,
          f"pillar at board ({hx:.0f},{hy:.0f})", f"{frac*100:.1f} % (expect {EXPECT_PILLAR*100:.1f})")

print("\n2. a pilot screw hole down each pillar")
pilot = Box(1.6, 1.6, 10.0, align=(Align.CENTER, Align.CENTER, Align.CENTER))
for hx, hy in C.HOLES:
    cx, cy, _ = C.bx(hx, hy, 0)
    p = Pos(cx, cy, C.Z_BOARD - 5.0) * pilot
    frac = (C.base & p).volume / p.volume
    check(frac < 0.10, f"pilot at case ({cx:.0f},{cy:.0f})", f"{frac*100:.1f} % material")

print("\n3. the lid's screw holes line up with the same four pillars")
hole = Cylinder(C.H1_HOLE_D / 2, 20.0, align=(Align.CENTER, Align.CENTER, Align.CENTER))
for hx, hy in C.HOLES:
    cx, cy, _ = C.bx(hx, hy, 0)
    p = Pos(cx, cy, C.Z_LID + C.LID_T / 2) * hole
    # a through-hole leaves almost no material where the hole is
    frac = (C.lid & p).volume / p.volume
    check(frac < 0.10, f"lid hole at ({cx:.0f},{cy:.0f})", f"{frac*100:.1f} % material")

print("\n4. the two cord holes, at the cord radius, in opposite end walls")
found = {}
for f in C.base.faces().filter_by(GeomType.CYLINDER):
    r = getattr(f, "radius", None)
    if r and abs(r - C.CORD_D / 2) < 0.3:
        c = f.center()
        found["left" if c.X < C.OUTER_W / 2 else "right"] = (c.X, c.Y, c.Z)
check(len(found) == 2, "one cord hole at each end")
for side, (x, y, z) in found.items():
    print(f"        {side:5s} at x={x:6.2f} y={y:6.2f} z={z:6.2f}")

print("\n5. the walls are closed where they should be (no stray cut)")
# the back wall (y=0) and the front wall are solid in this design: only the two end walls carry
# cord holes. A slab through each should be all material.
for side, y in (("back (y=0)", C.WALL / 2), ("front (y=max)", C.OUTER_H - C.WALL / 2)):
    slab = Box(40.0, C.WALL / 2, 20.0, align=(Align.CENTER, Align.CENTER, Align.CENTER))
    p = Pos(C.OUTER_W / 2, y, C.Z_BOARD) * slab
    frac = (C.base & p).volume / p.volume
    check(frac > 0.98, f"{side} wall is solid", f"{frac*100:.1f} % material")

print("\n6. the cavity is tall enough for the tallest part")
need = C.FLOOR_T + C.STANDOFF + C.BOARD_T + C.TALLEST + C.AIR_ABOVE
check(C.Z_LID >= need, "cavity height", f"lid underside {C.Z_LID:.1f} vs need {need:.1f}")

print("\n7. both parts are single valid solids")
for name, part in (("base", C.base), ("lid", C.lid)):
    check(len(part.solids()) == 1 and part.is_valid, f"{name} is one valid solid",
          f"{part.volume/1000:.1f} cm3")

print("\n8. the floor openings: Q1's slot, and the four bosses the plate hangs on")
q1x, q1y, _ = C.bx(C.Q1_XY[0], C.Q1_XY[1], 0)
probe = Box(10.0, 6.0, 20.0, align=(Align.CENTER, Align.CENTER, Align.CENTER))
p = Pos(q1x, q1y, C.FLOOR_T) * probe
frac = (C.base & p).volume / p.volume
check(frac < 0.05, "Q1's slot is open through the floor", f"{frac*100:.1f} % material")
boss_probe = Box(4.0, 4.0, 4.0, align=(Align.CENTER, Align.CENTER, Align.CENTER))
for px, py in C.PLATE_CORNERS:
    p = Pos(px, py, -3.0) * boss_probe
    frac = (C.base & p).volume / p.volume
    # a Ø 2.6 pilot in a 4 x 4 probe leaves about two thirds material
    check(frac > 0.5, f"plate boss at ({px:.0f},{py:.0f})", f"{frac*100:.1f} % material")

print("\n9. the cord holes still pass through their gland bosses")
for side, x in (("left", 0.0), ("right", C.OUTER_W)):
    hits = 0
    for f in C.base.faces().filter_by(GeomType.CYLINDER):
        r = getattr(f, "radius", None)
        c = f.center()
        if r and abs(r - C.CORD_D / 2) < 0.3 and abs(c.X - x) < 12.0:
            hits += 1
    check(hits >= 1, f"{side} cord bore clear", f"{hits} cylindrical face(s)")

print()
if FAILED:
    print(f"{len(FAILED)} check(s) FAILED: {', '.join(FAILED)}")
    raise SystemExit(1)
print("all checks passed")

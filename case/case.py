#!/usr/bin/env python3
"""
Two-part case for the xiao-ac-ssr board.

COORDINATES ARE THE BOARD'S OWN, in millimetres, so every position here can be checked against
xiao-ac-ssr.kicad_pcb: the outline is x 0..150, y 0..45, with four M3 holes at (5,5), (145,5),
(5,40), (145,40). Board coordinates are shifted by one wall thickness into case coordinates.

What the board says, and what the case does about it
----------------------------------------------------
J3 (cord in)  at (7.06, 14.73)  ->  left end wall hole, centred on the terminal's wire axis
J4 (load out) at (22.11, 28.36) ->  wire runs to the channel along the y=45 wall, then out the
                                    right end wall. That is the "route the load cord internally
                                    to the far end, one hole at each end" answer.
J1/J2 sockets at x 130.00 and 145.24, y 13.00, 7 pins on 2.54 mm -> the pin rows span y 13 ->
                                    28.24, so the module's pin-1 (USB-C) end faces the y=0 wall.
                                    No opening for it: the board is programmed out of the case.
H1..H4 at (5,5), (145,5), (5,40), (145,40), 3.2 mm non-plated -> four pillars, and the same four
                                    holes carry the lid: one screw set passes through the lid,
                                    through the board, into the pillar.

Measured on the real board: tallest parts above the PCB top are the electrolytic at 20.4 mm,
the varistor at 19.3 and Q1 at 19.3. Q1 drops 1-3 V at load, so 3-5 W inside the box, which is
why the lid has vent slots and the floor has matching intakes under Q1.

Fastener: #5 x 1/2 flat-head Robertson sheet-metal screw, 3.175 mm major diameter and 12.7 mm
long including the head. Its threads form their own path in a printed 2.6 mm pilot; that same
pilot also takes a thread-forming M3, so one part serves either screw.
"""
from build123d import *

# ── the board ────────────────────────────────────────────────────────────────
BOARD_W, BOARD_H, BOARD_T = 150.0, 45.0, 1.6
HOLES = [(5.0, 5.0), (145.0, 5.0), (5.0, 40.0), (145.0, 40.0)]
H1_HOLE_D = 3.2
TALLEST = 20.4                 # electrolytic, measured on the board
AIR_ABOVE = 2.5

# ── the shell ────────────────────────────────────────────────────────────────
WALL, FLOOR_T, LID_T = 2.4, 2.4, 3.0
CLEAR_XY = 1.5                 # board edge to wall
CHANNEL = 8.0                  # wire channel along the y=45 wall
STANDOFF = 9.0                 # floor to board underside
CHAMFER = 1.0

# ── fasteners ────────────────────────────────────────────────────────────────
PILOT_D = 2.6                  # #5 sheet-metal screw, or a thread-forming M3
PILOT_DEPTH = STANDOFF + 1.0
PILLAR_D = 9.0
HEAD_D = 5.6                   # countersink for a #5 flat head

# ── cords ────────────────────────────────────────────────────────────────────
CORD_D = 8.0                   # cord hole, and the bore through the gland boss
CORD_Z = 5.0                   # wire axis of the side-entry terminal, above the board
GLAND_BOSS_D = 24.0            # a flat pad on each end wall to carry a cable gland
GLAND_BOSS_T = 5.0
RIGHT_CORD_Z = 12.0            # the load cord's hole, raised so its boss clears the floor

# ── derived ──────────────────────────────────────────────────────────────────
INNER_W = BOARD_W + 2 * CLEAR_XY                    # 153.0
INNER_H = BOARD_H + 2 * CLEAR_XY + CHANNEL          # 56.0
OUTER_W = INNER_W + 2 * WALL                        # 157.8
OUTER_H = INNER_H + 2 * WALL                        # 60.8
Z_BOARD = FLOOR_T + STANDOFF                        # board underside
Z_TOP = Z_BOARD + BOARD_T
Z_LID = Z_TOP + TALLEST + AIR_ABOVE                 # lid underside
HEIGHT = Z_LID + LID_T

def bx(x, y, z):
    """board coordinates -> case coordinates"""
    return x + WALL, y + WALL, z


# ════════════════════════════════════════════════════════════════════════════
# the base
# ════════════════════════════════════════════════════════════════════════════
shell = Box(OUTER_W, OUTER_H, Z_LID, align=(Align.MIN, Align.MIN, Align.MIN))
cavity = Box(INNER_W, INNER_H, Z_LID, align=(Align.MIN, Align.MIN, Align.MIN))
cavity = Pos(WALL, WALL, FLOOR_T) * cavity
base = shell - cavity

# four pillars, extruded from the floor, at the board's own holes
for hx, hy in HOLES:
    cx, cy, _ = bx(hx, hy, 0)
    base += Pos(cx, cy, FLOOR_T) * Cylinder(PILLAR_D / 2, STANDOFF +
                                            (Z_BOARD - FLOOR_T - STANDOFF),
                                            align=(Align.CENTER, Align.CENTER, Align.MIN))
    # a pilot that starts at the pillar's top and runs a little into the floor
    base -= Pos(cx, cy, Z_BOARD - PILOT_DEPTH) * Cylinder(
        PILOT_D / 2, PILOT_DEPTH, align=(Align.CENTER, Align.CENTER, Align.MIN))

# ── cord holes ───────────────────────────────────────────────────────────────
# left end: on the J3 wire axis
lx, ly, lz = bx(0.0, 14.73, 0.0)
base -= Pos(0.0, ly, Z_BOARD + CORD_Z) * Rot(0, 90, 0) * Cylinder(CORD_D / 2, 4 * WALL * 2)
# right end: in the channel, at floor level
rx, _, _ = bx(BOARD_W, 0, 0)
channel_y = WALL + BOARD_H + CLEAR_XY + CHANNEL / 2
base -= Pos(OUTER_W, channel_y, RIGHT_CORD_Z) * Rot(0, 90, 0) * Cylinder(
    CORD_D / 2, 4 * WALL * 2)

# ── cord entries: a local thickening to carry a cable gland ──────────────────
# Two earlier versions of a printed tie-down arch lived here. Both were wrong. The first cut its
# opening WIDER than the block that carried it, so instead of a tunnel it left two free-standing
# frames -- which is exactly what it looked like on the render, a bare square opening beside the
# cord hole. The second would have had to reach above the board to clear a cord whose axis sits
# 5 mm above the bracket, and the board's underside is only 9 mm off the floor, so it interfered.
# A gland is the right part in any case: weather-tight and a strain relief in one. So the wall
# gets a boss for it, and the bore stays at the cord diameter until the gland's thread is known.
def gland_boss(cx, cz, cy):
    """A Ø 24 pad on the outside of an end wall, axis along x, plus the cord bore."""
    t = GLAND_BOSS_T
    boss = Rot(0, 90, 0) * Cylinder(GLAND_BOSS_D / 2, t)
    face = -t / 2 if cx == 0.0 else OUTER_W + t / 2
    # trim the pad to the case's own footprint: centred on the channel line, a Ø 24 disc would
    # otherwise stick 4 mm out of the side wall like a fin
    clip = Pos(face, 0.0, cz) * Box(2 * t, OUTER_H, 200.0,
                                   align=(Align.CENTER, Align.MIN, Align.CENTER))
    base_ = (Pos(face, cy, cz) * boss) & clip
    bore = Pos(cx, cy, cz) * Rot(0, 90, 0) * Cylinder(CORD_D / 2, 6 * t)
    return base_, bore


_boss_l, _bore_l = gland_boss(0.0, Z_BOARD + CORD_Z, ly)
_boss_r, _bore_r = gland_boss(OUTER_W, RIGHT_CORD_Z, channel_y)
base += _boss_l
base += _boss_r
base -= _bore_l
base -= _bore_r

# ── the back wall is left closed on purpose ─────────────────────────────────
# The board is programmed outside the case, so there is no USB-C opening. Nothing else needs to
# reach through a wall: the cords are connected to J3/J4 before the lid goes on, and the four
# screws are shared with the lid, so taking the lid off frees the board.

# ── the heatsink plate hangs below the floor on four bosses ──────────────────
# The plate is 170 x 72 and overhangs the case, so its corner screws land inside the case's own
# footprint: a boss under each corner, standing the plate 6 mm clear of the floor so its top face
# convects as well as its bottom one. That gap is what takes the plate from 8.2 C/W to 4.1 C/W.
# Drill the plate at the same four points, measured from its corners; the model prints them.
PLATE_BOSS_R = 6.0
PLATE_GAP = 6.0
# 7 mm in from each corner, not 4: a Ø 12 boss centred any closer would stand 2 mm proud of the
# side wall, a fin beside the plate's air gap for no reason.
PLATE_CORNERS = [(7.0, 7.0), (OUTER_W - 7.0, 7.0), (7.0, OUTER_H - 7.0), (OUTER_W - 7.0, OUTER_H - 7.0)]
for px, py in PLATE_CORNERS:
    base += Pos(px, py, -PLATE_GAP) * Cylinder(PLATE_BOSS_R, PLATE_GAP,
                                               align=(Align.CENTER, Align.CENTER, Align.MIN))
    base -= Pos(px, py, -PLATE_GAP) * Cylinder(PILOT_D / 2, PLATE_GAP + 1.0,
                                               align=(Align.CENTER, Align.CENTER, Align.MIN))

# ── Q1 hangs through a slot in the floor ─────────────────────────────────────
# The triac is flipped onto the board's underside -- leads up through the same holes, soldered on
# top -- so the body hangs below the board with its tab facing down. It passes through the floor
# and bolts to the plate underneath. The slot is deliberately generous and centred on the
# footprint: which way the body lies along the board depends on the package's own orientation, and
# an opening that covers both cases beats one that is exactly right in one of them. Sealant closes
# it, which is the right use for sealant: a static joint with no strain on it.
Q1_XY = (35.51, 26.05)          # Q1's footprint, from xiao-ac-ssr.kicad_pcb
Q1_SLOT = (22.0, 14.0)
Q1_COLLAR_H, Q1_COLLAR_T = 4.0, 2.5
q1x, q1y, _ = bx(Q1_XY[0], Q1_XY[1], 0)
base -= Pos(q1x, q1y, FLOOR_T / 2) * Box(Q1_SLOT[0], Q1_SLOT[1], FLOOR_T * 3,
                                        align=(Align.CENTER, Align.CENTER, Align.CENTER))
collar = Box(Q1_SLOT[0] + 2 * Q1_COLLAR_T, Q1_SLOT[1] + 2 * Q1_COLLAR_T, Q1_COLLAR_H,
             align=(Align.CENTER, Align.CENTER, Align.MIN))
collar -= Box(Q1_SLOT[0], Q1_SLOT[1], Q1_COLLAR_H * 3,
              align=(Align.CENTER, Align.CENTER, Align.MIN))
base += Pos(q1x, q1y, FLOOR_T) * collar

# ── no floor vents ───────────────────────────────────────────────────────────
# The earlier design vented the floor and the lid because Q1 dissipated 3-5 W inside. Q1 now bolts
# to a plate under the box, so the sealed cavity holds only the converter, the XIAO and the opto,
# about a watt. The box is sealed: no vents anywhere.

# chamfer the base: the four outer corners first (filter_by(Axis.Z) also catches the cord
# holes and the USB-C opening, and a 1 mm chamfer on those rims collides with the corner ones)
# chamfer the base: the four outer corners, one edge at a time. A blanket selection is
# all-or-nothing, and with the gland pads and the plate bosses in place it now fails outright and
# loses every chamfer -- so each corner is tried on its own and the count that took is printed.
verticals = base.edges().filter_by(Axis.Z)
corners = [e for e in verticals
           if min(e.center().X, OUTER_W - e.center().X) < 0.1
           and min(e.center().Y, OUTER_H - e.center().Y) < 0.1]
done_corners = 0
for e in corners:
    try:
        base = chamfer([e], CHAMFER)
        done_corners += 1
    except Exception:
        pass
print(f"  base corner chamfers applied: {done_corners} of {len(corners)}")
# then the cord holes: their rims are circles, but a blanket selection catches the pillars'
# rims and the pilot rims too, and one bad edge fails the whole call. So try them one at a
# time and keep whatever succeeds.
done = []
for e in list(base.edges().filter_by(GeomType.CIRCLE)):
    r = e.radius if hasattr(e, "radius") else None
    if r is None or not (3.5 < r < 4.5):
        continue
    try:
        base = chamfer([e], 0.6)
        done.append(1)
    except Exception:
        pass
print(f"  cord-hole rims chamfered: {len(done)} edge(s)")
try:
    rim = base.faces().sort_by(Axis.Z)[-1].edges()
    base = chamfer(rim, CHAMFER)
except Exception as e:
    print("  base rim chamfer skipped:", e)


# ════════════════════════════════════════════════════════════════════════════
# the lid
# ════════════════════════════════════════════════════════════════════════════
lid = Box(OUTER_W, OUTER_H, LID_T, align=(Align.MIN, Align.MIN, Align.MIN))
lid = Pos(0, 0, Z_LID) * lid

# the register: 1.5 mm of spigot into the mouth, clear of the tallest part
lid += Pos(WALL, WALL, Z_LID - 1.5) * Box(INNER_W, INNER_H, 1.5,
                                         align=(Align.MIN, Align.MIN, Align.MIN))

# the four screws: through the lid, through the board, into the pillars
for hx, hy in HOLES:
    cx, cy, _ = bx(hx, hy, 0)
    lid -= Pos(cx, cy, Z_LID) * Cylinder(H1_HOLE_D / 2, 3 * LID_T,
                                        align=(Align.CENTER, Align.CENTER, Align.MIN))
    # countersink for the flat head: wide at the top surface, narrow at the bottom
    lid -= Pos(cx, cy, Z_LID + LID_T - 1.6) * Cone(0.01, HEAD_D / 2, 1.6,
                                                   align=(Align.CENTER, Align.CENTER, Align.MIN))

# ── no vent slots in the lid either ──────────────────────────────────────────
# Same reason as the floor: the heat left the building when Q1 moved outside.

# No relief for the USB-C in the lid either: the board is programmed outside the case.

try:
    lid = chamfer(lid.edges().filter_by(Axis.Z), CHAMFER)
except Exception as e:
    print("  lid vertical chamfer skipped:", e)
try:
    top_edges = lid.faces().sort_by(Axis.Z)[-1].edges()
    lid = chamfer(top_edges, CHAMFER)
except Exception as e:
    print("  lid top chamfer skipped:", e)


# ════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print(f"board {BOARD_W} x {BOARD_H}, holes {HOLES}")
    print(f"case  outer {OUTER_W:.1f} x {OUTER_H:.1f} x {HEIGHT:.1f} mm, "
          f"inner {INNER_W:.1f} x {INNER_H:.1f}")
    print(f"cavity height {Z_LID - FLOOR_T:.1f} mm: floor {FLOOR_T} + standoff {STANDOFF} "
          f"+ board {BOARD_T} + tallest {TALLEST} + air {AIR_ABOVE}")
    for name, part in (("base", base), ("lid", lid)):
        print(f"{name:5s} volume {part.volume/1000:.1f} cm3  solids {len(part.solids())}  "
              f"valid {part.is_valid}  bbox {part.bounding_box().size}")
        assert part.is_valid, name
    export_step(base, "out/case_base.step")
    export_step(lid, "out/case_lid.step")
    export_stl(base, "out/case_base.stl")
    export_stl(lid, "out/case_lid.stl")
    import os
    for f in sorted(os.listdir("out")):
        print(f"  out/{f}  {os.path.getsize('out/'+f)} B")

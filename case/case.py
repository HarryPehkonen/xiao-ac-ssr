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
J1/J2 sockets at x 130.00 and 145.24, y 13.00, 7 pins on 2.54 mm -> the pin rows run y 13 ->
                                    28.24, so the module's pin-1 (USB-C) end faces the y=0 wall.
                                    The USB-C opening goes there, in the back wall.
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
CORD_D = 8.0                   # cord hole
CORD_Z = 5.0                   # wire axis of the side-entry terminal, above the board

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
base -= Pos(OUTER_W, channel_y, FLOOR_T + CORD_D / 2) * Rot(0, 90, 0) * Cylinder(
    CORD_D / 2, 4 * WALL * 2)

# ── strain relief: an arch just inside each hole, to pass a cable tie under ──
def tie_arch(x, y, z_floor, along_x=True):
    """A printed tie-down: the cord runs under it, a cable tie loops the cord and the arch."""
    span, wide, thick, open_h = 12.0, 14.0, 3.0, 9.0
    arch = Box(span, wide, open_h + thick, align=(Align.CENTER, Align.CENTER, Align.MIN))
    arch -= Box(span - 2 * thick, wide + 2, open_h,
                align=(Align.CENTER, Align.CENTER, Align.MIN))
    if not along_x:
        arch = Rot(0, 0, 90) * arch
    return Pos(x, y, z_floor) * arch

base += tie_arch(WALL + 12.0, channel_y, FLOOR_T)          # inside the right hole
base += tie_arch(WALL + 14.0, ly, FLOOR_T, along_x=False)  # inside the left hole

# ── back wall: the USB-C opening, at the module's pin-1 end ──────────────────
# The port sits on the module's end face, its centre about 2.2 mm above the PCB and on the
# module's width centreline (midway between the socket rows at x 130.00 and 145.24).
usb_cx = WALL + (130.00 + 145.24) / 2      # 137.62 in board coordinates
usb_z = Z_BOARD + BOARD_T + 2.2            # the receptacle's axis
usb_w, usb_h = 12.0, 4.5
base -= Pos(usb_cx, 0.0, usb_z) * Box(usb_w, 4 * WALL * 2, usb_h,
                                     align=(Align.CENTER, Align.CENTER, Align.CENTER))

# ── vents: intakes in the floor under Q1, so the lid's slots have a chimney ──
for i in range(4):
    vx = WALL + 20.0 + i * 7.0
    base -= Pos(vx, WALL + BOARD_H / 2, FLOOR_T / 2) * Box(4.0, 30.0, FLOOR_T * 3,
                                                           align=(Align.CENTER, Align.CENTER,
                                                                  Align.CENTER))

# chamfer the base: the four outer corners first (filter_by(Axis.Z) also catches the cord
# holes and the USB-C opening, and a 1 mm chamfer on those rims collides with the corner ones)
try:
    verticals = base.edges().filter_by(Axis.Z)
    corners = [e for e in verticals
               if min(e.center().X, OUTER_W - e.center().X) < 0.1
               and min(e.center().Y, OUTER_H - e.center().Y) < 0.1]
    base = chamfer(corners, CHAMFER)
except Exception as e:
    print("  base corner chamfer skipped:", e)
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

# vent slots above Q1 and the dissipating parts
for i in range(4):
    vx = WALL + 20.0 + i * 7.0
    lid -= Pos(vx, WALL + BOARD_H / 2, Z_LID - 1) * Box(4.0, 30.0, LID_T * 3,
                                                        align=(Align.CENTER, Align.CENTER,
                                                               Align.CENTER))

# USB-C relief in the lid, so a plug can enter at the wall: not needed, the wall opening is
# on the port's axis and the plug passes over the pillar top.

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

#!/usr/bin/env python3
"""
Render the case as a PNG, so it can be looked at without a slicer.

    ~/.venvs/cad/bin/python render.py       ->  out/case.png

Imports case.py to rebuild the two parts in memory, tessellates them, and draws three panels:
the base from above, the base with the lid on, and an end view showing the cord holes and the
USB-C opening. Board coordinates are marked so the drawing can be checked against the PCB.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np

import case as C


def tris(part, tol=0.4):
    verts, faces = part.tessellate(tol)
    v = np.array([[p.X, p.Y, p.Z] for p in verts])
    return v, np.array(faces)


def draw(ax, part, title, elev, azim, tol=0.4, alpha=0.92):
    v, f = tris(part, tol)
    polys = v[f]
    # shade by height so the form reads
    zmin, zmax = v[:, 2].min(), v[:, 2].max()
    zc = polys[:, :, 2].mean(axis=1)
    shade = 0.42 + 0.5 * (zc - zmin) / max(zmax - zmin, 1e-9)
    face = Poly3DCollection(polys, facecolor=[(0.30, 0.52, 0.72, alpha)] * len(polys),
                            edgecolor=(0.05, 0.08, 0.12, 0.35), linewidths=0.25)
    # per-face shade
    cols = np.zeros((len(polys), 4))
    cols[:, 0] = 0.18 + 0.42 * shade
    cols[:, 1] = 0.34 + 0.44 * shade
    cols[:, 2] = 0.52 + 0.42 * shade
    cols[:, 3] = alpha
    face.set_facecolor(cols)
    ax.add_collection3d(face)
    # limit on the part's real bounding box, not its size: the plate bosses hang below z=0, and
    # setting the floor of the axis at -5 clipped and shifted them
    bb = part.bounding_box()
    mn, mx = bb.min, bb.max
    pad = 3.0
    ax.set_xlim(mn.X - pad, mx.X + pad)
    ax.set_ylim(mn.Y - pad, mx.Y + pad)
    ax.set_zlim(mn.Z - pad, mx.Z + pad)
    ax.set_box_aspect((mx.X - mn.X, mx.Y - mn.Y, max(mx.Z - mn.Z, 12)))
    ax.set_title(title, fontsize=10)
    ax.set_xlabel("x (board mm)", fontsize=7)
    ax.set_ylabel("y (board mm)", fontsize=7)
    ax.set_zlabel("z", fontsize=7)
    ax.tick_params(labelsize=6)
    ax.view_init(elev=elev, azim=azim)


fig = plt.figure(figsize=(20, 5.4))
ax1 = fig.add_subplot(141, projection="3d")
draw(ax1, C.base, f"base, open side up\n{C.OUTER_W:.0f} x {C.OUTER_H:.0f} x {C.HEIGHT:.0f} mm,\n"
                  f"cavity {C.Z_LID - C.FLOOR_T:.0f} mm", 22, -58)
ax2 = fig.add_subplot(142, projection="3d")
draw(ax2, C.base, "base from BELOW\nthe four plate bosses\nand Q1's slot", -28, -62)
ax3 = fig.add_subplot(143, projection="3d")
draw(ax3, C.base + C.lid, "base + lid", 22, -58)
ax4 = fig.add_subplot(144, projection="3d")
draw(ax4, C.base + C.lid, "from the cord end\nthe gland pad", 8, -2)
fig.tight_layout()
fig.savefig("out/case.png", dpi=130)
print("wrote out/case.png")

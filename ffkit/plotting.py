"""
Step 04: map of fuels, prescribed wind, and fire perimeters for one case.

Everything is drawn in the LOCAL domain frame (km east / km north of the
domain's south-west corner). This is exactly the frame ForeFire computes in,
so fuel cells, wind and perimeters line up with no map-projection fudging.
The lon/lat of the domain corners is printed in the figure footer.

Output: cases/<case_name>/output/fire_map.png (or fire_map_zoom.png)
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch

from . import config as cfgmod
from . import fuels, geo
from .case_builder import FBFM40_BAND
from .runner import read_perimeter

MS_TO_KT = 1.943844


def make_fuel_cmap(codes, styles):
    """Discrete colormap with one color per FBFM40 code present."""
    colors = [styles[c][1] for c in codes]
    cmap = ListedColormap(colors)
    norm = BoundaryNorm(list(codes) + [codes[-1] + 1], cmap.N)
    return cmap, norm


def plot_case(cfg, zoom=False, fuel_alpha=0.5, barbs_per_side=9):
    case = cfgmod.case_dir(cfg)
    summary_path = case / "run_summary.json"
    if not summary_path.exists():
        raise FileNotFoundError(f"{summary_path} not found -- run `ffkit-run` first")
    summary = json.loads(summary_path.read_text())
    domain = geo.load_domain(case / "domain.json")
    Lx_km, Ly_km = domain["Lx"] / 1000, domain["Ly"] / 1000

    with rasterio.open(domain["tif"]) as src:
        fbfm = np.flipud(src.read(FBFM40_BAND))   # row 0 = south, like ForeFire
    styles = fuels.read_fuel_styles()
    codes = sorted(int(c) for c in np.unique(fbfm))
    cmap, norm = make_fuel_cmap(codes, styles)

    perims = []
    for step in summary["steps"]:
        xy = read_perimeter(case / "output" / f"perimeter_t{step['t_s']:05d}.geojson", domain)
        perims.append((step["t_s"], xy / 1000))

    fig, ax = plt.subplots(figsize=(9, 9.6), dpi=140)
    ax.imshow(fbfm, extent=[0, Lx_km, 0, Ly_km], origin="lower", cmap=cmap, norm=norm,
              interpolation="nearest", alpha=fuel_alpha, zorder=1)

    # Uniform wind field: the same barb everywhere (wind is spatially constant).
    w = summary["wind"]
    gx = np.linspace(0, Lx_km, barbs_per_side + 2)[1:-1]
    gy = np.linspace(0, Ly_km, barbs_per_side + 2)[1:-1]
    GX, GY = np.meshgrid(gx, gy)
    ax.barbs(GX, GY, np.full_like(GX, w["u_ms"] * MS_TO_KT), np.full_like(GY, w["v_ms"] * MS_TO_KT),
             length=6, linewidth=0.7, color="#1a2f4a", zorder=3)

    tcmap = plt.get_cmap("Oranges")
    n = len(perims)
    for i, (t_s, xy) in enumerate(perims):
        ax.plot(xy[:, 0], xy[:, 1], "-", color=tcmap(0.35 + 0.6 * i / max(n - 1, 1)),
                lw=1.6, zorder=4, label=f"{t_s / 3600:g} h")
    ign = summary["ignition"]
    ax.plot(ign["x_m"] / 1000, ign["y_m"] / 1000, "k*", ms=13, zorder=5, label="ignition")

    if zoom and perims:
        allxy = np.vstack([xy for _, xy in perims])
        pad = max(0.5, 0.15 * np.ptp(allxy, axis=0).max())
        ax.set_xlim(max(0, allxy[:, 0].min() - pad), min(Lx_km, allxy[:, 0].max() + pad))
        ax.set_ylim(max(0, allxy[:, 1].min() - pad), min(Ly_km, allxy[:, 1].max() + pad))
    else:
        ax.set_xlim(0, Lx_km)
        ax.set_ylim(0, Ly_km)
    ax.set_aspect("equal")
    ax.set_xlabel("km east of domain SW corner")
    ax.set_ylabel("km north of domain SW corner")
    ax.legend(loc="upper left", fontsize=7.5, ncol=2, framealpha=0.9, title="Time since ignition")

    title = (f"{summary['case_name']}: wind {w['speed_ms']:.1f} m/s "
             f"({w['speed_ms'] * MS_TO_KT:.0f} kt) from {w['direction_deg']:.0f}°, "
             f"status {summary['status']}")
    if summary["steps"]:
        last = summary["steps"][-1]
        title += f"\nt+{last['t_s'] / 3600:g} h: {last['area_ha']:.0f} ha burned, head run {last['head_run_km']:.1f} km"
    ax.set_title(title, fontsize=11)

    W, S, E, N = domain["bbox_wsen"]
    fig.text(0.5, 0.005, f"Domain SW corner {S:.4f}°N {W:.4f}°E, NE corner {N:.4f}°N {E:.4f}°E. "
             "Wind barbs in knots (full barb = 10 kt).", ha="center", fontsize=7.5, color="#444")
    handles = [Patch(facecolor=styles[c][1], alpha=fuel_alpha, label=styles[c][0]) for c in codes]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=8.5, frameon=False,
               bbox_to_anchor=(0.5, 0.02))
    plt.tight_layout(rect=[0, 0.11, 1, 1])

    out = case / "output" / ("fire_map_zoom.png" if zoom else "fire_map.png")
    plt.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {out}")
    return out

"""
Step 04: map of fuels, prescribed wind, and fire perimeters for one case.

Everything is drawn in the LOCAL domain frame (km east / km north of the
domain's south-west corner). This is exactly the frame ForeFire computes in,
so fuel cells, wind and perimeters line up with no map-projection fudging.
The lon/lat of the domain corners is printed in the figure footer.

Output: cases/<case_name>/output/fire_map.png (or fire_map_zoom.png)
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch

from . import config as cfgmod
from . import fuels, geo
from .overlap import overlap_stats
from .case_builder import FBFM40_BAND
from .runner import read_perimeter
from .wind import schedule_table

MS_TO_KT = 1.943844


def make_fuel_cmap(codes, styles):
    """Discrete colormap with one color per FBFM40 code present."""
    colors = [styles[c][1] for c in codes]
    cmap = ListedColormap(colors)
    norm = BoundaryNorm(list(codes) + [codes[-1] + 1], cmap.N)
    return cmap, norm


def read_overlay_rings(path, domain):
    """Every outer ring of every polygon in a GeoJSON file (e.g. an observed
    fire perimeter), as a list of (n, 2) arrays in LOCAL km. Holes are not
    drawn."""
    gj = json.loads(Path(path).read_text())
    feats = gj["features"] if gj.get("type") == "FeatureCollection" else [gj]
    rings = []
    for f in feats:
        g = f.get("geometry", f)
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            ring = np.array(poly[0], dtype=float)[:, :2]
            x, y = geo.lonlat_to_local(domain, ring[:, 0], ring[:, 1])
            rings.append(np.column_stack([x, y]) / 1000)
    return rings


def write_overlay_stats(case, summary, perims, obs_rings_km, overlay, label, cell_m):
    """Score every saved perimeter against the overlay (ffkit/overlap.py),
    print a table and write output/overlay_stats.json. Returns the rows."""
    obs_m = [r * 1000 for r in obs_rings_km]
    rows = [{"t_s": t_s, **overlap_stats([xy * 1000], obs_m, cell_m)} for t_s, xy in perims]
    out = case / "output" / "overlay_stats.json"
    out.write_text(json.dumps({"case_name": summary["case_name"], "overlay": str(overlay),
                               "overlay_label": label, "cell_m": cell_m, "steps": rows}, indent=2))
    print(f"agreement with {label} ({cell_m:g} m grid):")
    print(f"{'time':>6} {'sim (ha)':>9} {'obs (ha)':>9} {'overlap':>9} {'sim in obs':>11} "
          f"{'obs covered':>12} {'Jaccard':>8}")
    for r in rows:
        print(f"{r['t_s'] / 3600:5.1f}h {r['sim_ha']:9.0f} {r['obs_ha']:9.0f} {r['overlap_ha']:9.0f} "
              f"{r['pct_sim_in_obs']:10.1f}% {r['pct_obs_covered']:11.1f}% {r['jaccard']:8.3f}")
    print(f"wrote {out}")
    return rows


def add_wind_table(fig, schedule, run, rect):
    """Table of the wind this run used at every whole hour: speed (m/s, kt),
    direction, and whether the hour is a schedule entry or held. Between
    hours the wind changes linearly in u/v (wind.schedule_uv)."""
    from datetime import datetime, timedelta

    rows = [r for r in schedule_table(schedule, run["duration_hr"], run.get("start_time_utc"))
            if float(r["t_hr"]).is_integer()]
    local = run.get("local_time")
    start = run.get("start_time_utc")
    t0 = datetime.fromisoformat(start.replace("Z", "+00:00")) if start else None
    header = []
    for r in rows:
        if t0:
            utc = t0 + timedelta(hours=r["t_hr"])
            lab = utc.strftime("%HZ")
            if local:
                lab += "\n" + (utc + timedelta(hours=local["utc_offset_hr"])).strftime("%-I %p").lower()
        else:
            lab = f"t+{r['t_hr']:g} h"
        header.append(lab)
    how = {"schedule entry": "hodograph", "held": "held", "between entries": "blend"}
    body = [[f"{r['speed_ms']:.1f}" for r in rows],
            [f"{r['speed_kt']:.0f}" for r in rows],
            [f"{r['direction_deg']:03d}" for r in rows],
            [how[r["how"]] for r in rows]]
    ax = fig.add_axes(rect)
    ax.axis("off")
    tab = ax.table(cellText=body, colLabels=header, loc="center", cellLoc="center",
                   rowLabels=["speed (m/s)", "speed (kt)", "from (°)", "source"])
    tab.auto_set_font_size(False)
    tab.set_fontsize(7.5)
    tab.scale(1, 1.25)
    for (i, j), cell in tab.get_celld().items():
        cell.set_edgecolor("#d6d5d0")
        cell.set_linewidth(0.6)
        if i == 0:
            cell.set_height(cell.get_height() * 1.7)          # two-line time header
            cell.set_facecolor("#f1f0ec")
        if j == -1:
            cell.set_facecolor("#f1f0ec")
        cell.get_text().set_color("#0b0b0b" if i > 0 and j >= 0 and i < 4 else "#52514e")
    ax.set_title("Wind used by this run (between hours it changes linearly in u/v; "
                 "held = before the first / after the last hodograph)",
                 fontsize=7.5, color="#52514e", pad=2)


def plot_case(cfg, zoom=False, fuel_alpha=0.5, barbs_per_side=9, overlay=None,
              overlay_label="observed perimeter", overlay_stats=True):
    case = cfgmod.case_dir(cfg)
    summary_path = case / "run_summary.json"
    if not summary_path.exists():
        raise FileNotFoundError(f"{summary_path} not found -- run `ffkit-run` first")
    summary = json.loads(summary_path.read_text())
    domain = geo.load_domain(case / "domain.json")
    Lx_km, Ly_km = domain["Lx"] / 1000, domain["Ly"] / 1000

    with rasterio.open(domain["tif"]) as src:
        fbfm = np.flipud(src.read(FBFM40_BAND))   # row 0 = south, like ForeFire
    if cfg["fuel"].get("nonburnable_fill"):        # show the fuels ForeFire actually used
        fbfm, _, slowed = fuels.apply_nonburnable_fill(fbfm, cfg["fuel"]["nonburnable_fill"],
                                                       domain["res_m"][0])
    else:
        slowed = {}
    styles = fuels.styles_with_slowed(fuels.read_fuel_styles(), slowed)
    codes = sorted(int(c) for c in np.unique(fbfm))
    cmap, norm = make_fuel_cmap(codes, styles)

    perims = []
    for step in summary["steps"]:
        xy = read_perimeter(case / "output" / f"perimeter_t{step['t_s']:05d}.geojson", domain)
        perims.append((step["t_s"], xy / 1000))

    run_perims = list(perims)        # the run's own perimeters, before extras are added
    stats_line = None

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
    if summary.get("start_perimeter"):
        start = geo.resolve_perimeter(cfg, domain) / 1000
        ax.fill(start[:, 0], start[:, 1], fc="0.2", alpha=0.35, ec="k", lw=1.2, zorder=5,
                label="start perimeter")
        perims.insert(0, (0, start))      # include it in the zoomed extent
    else:
        ax.plot(ign["x_m"] / 1000, ign["y_m"] / 1000, "k*", ms=13, zorder=5, label="ignition")

    if overlay:
        obs_rings = read_overlay_rings(overlay, domain)
        for i, ring in enumerate(obs_rings):
            ax.plot(ring[:, 0], ring[:, 1], "-", color="#7b2cbf", lw=1.6, zorder=6,
                    label=overlay_label if i == 0 else None)
            perims.append((None, ring))      # include it in the zoomed extent
        if overlay_stats and run_perims:
            rows = write_overlay_stats(case, summary, run_perims, obs_rings, overlay,
                                       overlay_label, domain["res_m"][0])
            r = rows[-1]
            # Shown under the title, outside the map, so it never hides a perimeter.
            stats_line = (f"vs {overlay_label}: overlap {r['overlap_ha']:,.0f} ha, "
                          f"{r['pct_sim_in_obs']:.0f}% of simulated inside observed, "
                          f"{r['pct_obs_covered']:.0f}% of observed reached, "
                          f"Jaccard {r['jaccard']:.2f}")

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
    # outside the map (right), so it never hides a perimeter
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1), borderaxespad=0, fontsize=7.5,
              ncol=1 if len(perims) <= 12 else 2, framealpha=0.9,
              title="Time since start" if summary.get("start_perimeter") else "Time since ignition")

    title = (f"{summary['case_name']}: {'time-varying wind, mean ' if w.get('schedule') else 'wind '}"
             f"{w['speed_ms']:.1f} m/s ({w['speed_ms'] * MS_TO_KT:.0f} kt) from "
             f"{w['direction_deg']:.0f}°, status {summary['status']}")
    if summary["steps"]:
        last = summary["steps"][-1]
        title += f"\nt+{last['t_s'] / 3600:g} h: {last['area_ha']:.0f} ha burned, head run {last['head_run_km']:.1f} km"
    ax.set_title(title, fontsize=11, pad=22 if stats_line else 6)
    if stats_line:
        ax.text(0.5, 1.008, stats_line, transform=ax.transAxes, ha="center", va="bottom",
                fontsize=8, color="#7b2cbf")

    W, S, E, N = domain["bbox_wsen"]
    barb_note = ("Wind barbs show the time-mean wind, in knots (full barb = 10 kt)."
                 if w.get("schedule") else "Wind barbs in knots (full barb = 10 kt).")
    fig.text(0.5, 0.005, f"Domain SW corner {S:.4f}°N {W:.4f}°E, NE corner {N:.4f}°N {E:.4f}°E. "
             + barb_note, ha="center", fontsize=7.5, color="#444")
    # A time-varying wind gets a table at the bottom of the figure.
    table_h = 0.16 if w.get("schedule") else 0.0
    handles = [Patch(facecolor=styles[c][1], alpha=fuel_alpha, label=styles[c][0]) for c in codes]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=8.5, frameon=False,
               bbox_to_anchor=(0.5, 0.02 + table_h))
    # Leave room below the map for the fuel legend: one line per 4 fuel codes.
    legend_rows = -(-len(handles) // 4)
    plt.tight_layout(rect=[0, 0.05 + 0.024 * legend_rows + table_h, 1, 1])
    if w.get("schedule"):
        add_wind_table(fig, w["schedule"], cfg["run"], [0.14, 0.03, 0.8, table_h - 0.04])

    out = case / "output" / (("fire_map_zoom" if zoom else "fire_map")
                             + ("_overlay" if overlay else "") + ".png")
    plt.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {out}")
    return out

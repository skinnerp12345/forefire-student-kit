"""
Spread maps: the fire's perimeter coloured by how fast each part of it is
moving, on a Census background map, plus an animation (config
`plot.spread_maps: true`; made by ffkit-all and ffkit-plot).

Outputs, in cases/<case_name>/output/:
  t{H}h_spread.png        every whole hour (and the last step): the
                          perimeter coloured by LOCAL SPREAD RATE, i.e. for
                          every point the distance to the previous output's
                          perimeter divided by the time between them
                          (black = not moving -> red = fastest), the start
                          perimeter (dashed), plot.reference_perimeter (wide
                          pale band, e.g. an observed perimeter) and wind barbs
  spread_animation.gif    the same map at EVERY output step (plot.animation),
                          earlier hourly perimeters in grey

Use a short run.output_interval_min (e.g. 5) for meaningful spread rates and
a smooth animation. The background is plot.background: basemap (Census
state/county lines, towns, roads, water; needs plot.basemap_dir, made once
with `python -m ffkit.basemap`), fuels, or none. Titles: plot.title (bold),
plot.subtitle, then the time and the run's parameters.

This is the same map style as forefire-wofs's ensemble spread maps.
"""
import json
import textwrap
from datetime import timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.colors import LinearSegmentedColormap, Normalize

from . import config as cfgmod
from . import fuels, geo
from .case_builder import FBFM40_BAND, parse_utc
from .runner import read_perimeter
from .wind import schedule_uv

MS_TO_KT = 1.943844
ANIMATION_DPI = 100      # every GIF frame must have the SAME pixel size
SPREAD_CMAP = LinearSegmentedColormap.from_list(
    "black_red", ["#000000", "#3b0000", "#870000", "#cc0000", "#ff2b1a"])
REFERENCE_COLOR = "#6a3d9a"
# Plain names of the non-burnable FBFM40 codes, for the parameter line of the titles.
NB_NAMES = {91: "roads/towns", 92: "snow/ice", 93: "farmland", 98: "water", 99: "bare ground"}


def _closed(xy):
    return np.vstack([xy, xy[:1]]).T


# ------------------------------------------------------------- map pieces

def view(all_xy_km, Lx_km, Ly_km, clamp=True):
    """Map limits around the drawn shapes plus a margin. A view taller than
    wide is widened to a square (a thin strip on the landscape figure would
    put the legend and inset map over the fire). With clamp=False (map
    backgrounds) the view may extend past the domain."""
    if not len(all_xy_km):
        return (0, Lx_km), (0, Ly_km)
    allxy = np.vstack(all_xy_km)
    pad = max(1.0, 0.15 * np.ptp(allxy, axis=0).max())
    lo, hi = allxy.min(axis=0) - pad, allxy.max(axis=0) + pad
    if hi[1] - lo[1] > hi[0] - lo[0]:
        extra = 0.5 * ((hi[1] - lo[1]) - (hi[0] - lo[0]))
        lo[0], hi[0] = lo[0] - extra, hi[0] + extra
    if clamp:
        lo, hi = np.maximum(lo, 0), np.minimum(hi, [Lx_km, Ly_km])
    return (lo[0], hi[0]), (lo[1], hi[1])


def load_background(cfg, domain):
    """('fuels', (fbfm, cmap, norm)) | ('basemap', layers) | ('none', None)."""
    kind = cfg["plot"]["background"]
    if kind == "basemap":
        from . import basemap
        return "basemap", basemap.load(cfgmod.resolve_path(cfg["plot"]["basemap_dir"]))
    if kind == "none":
        return "none", None
    from .plotting import make_fuel_cmap
    with rasterio.open(domain["tif"]) as src:
        fbfm = np.flipud(src.read(FBFM40_BAND))
    slowed = {}
    if cfg["fuel"].get("nonburnable_fill"):        # show the fuels ForeFire actually used
        fbfm, _, slowed = fuels.apply_nonburnable_fill(fbfm, cfg["fuel"]["nonburnable_fill"],
                                                       domain["res_m"][0])
    codes = sorted(int(c) for c in np.unique(fbfm))
    cmap, norm = make_fuel_cmap(codes, fuels.styles_with_slowed(fuels.read_fuel_styles(), slowed))
    return "fuels", (fbfm, cmap, norm)


def draw_background(ax, bg, domain, xlim, ylim, fuel_alpha=0.5):
    kind, data = bg
    if kind == "fuels":
        fbfm, cmap, norm = data
        ax.imshow(fbfm, extent=[0, domain["Lx"] / 1000, 0, domain["Ly"] / 1000], origin="lower",
                  cmap=cmap, norm=norm, interpolation="nearest", alpha=fuel_alpha, zorder=1)
    elif kind == "basemap":
        from . import basemap
        basemap.draw(ax, data, domain, xlim, ylim)


def finish_map(ax, bg, domain, xlim, ylim):
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.set_xlabel("km east of domain SW corner")
    ax.set_ylabel("km north of domain SW corner")
    if bg[0] == "basemap":
        from . import basemap
        basemap.scale_bar(ax, xlim, ylim)
        basemap.locator(ax.figure, ax, bg[1], domain, xlim, ylim)


def reference_rings_km(cfg, domain):
    """Outer rings of plot.reference_perimeter in local km, or []."""
    path = cfg["plot"].get("reference_perimeter")
    if not path:
        return []
    from .plotting import read_overlay_rings
    return read_overlay_rings(cfgmod.resolve_path(path), domain)


def draw_reference(ax, rings, cfg):
    """A wide, pale band BEHIND the fire line."""
    label = cfg["plot"].get("reference_label") or "reference perimeter"
    for j, xy in enumerate(rings):
        ax.plot(*_closed(xy), "-", color=REFERENCE_COLOR, lw=4.0, alpha=0.4, zorder=3,
                solid_capstyle="round", label=label if j == 0 else None)


def spread_rates_kmh(curr_rings, prev_rings, dt_s):
    """Local spread rate at every vertex of the current perimeter: the
    distance (along the shortest line) from the vertex to the PREVIOUS
    perimeter, divided by the time between them. Rings in km; result in km/h,
    one array per current ring. A vertex that has not moved gets ~0."""
    import shapely
    segs = []
    for xy in prev_rings:
        closed = np.vstack([xy, xy[:1]])
        segs.append(np.stack([closed[:-1], closed[1:]], axis=1))
    tree = shapely.STRtree(shapely.linestrings(np.concatenate(segs)))
    out = []
    for xy in curr_rings:
        _, d = tree.query_nearest(shapely.points(xy), return_distance=True, all_matches=False)
        out.append(d / (dt_s / 3600.0))
    return out


def spread_norm(cfg, rates):
    """(values to colour, Normalize, colourbar label) for the spread colours."""
    if cfg["plot"]["spread_scale"] == "percentile":
        allr = np.concatenate(rates) if rates else np.zeros(1)
        ranks = np.argsort(np.argsort(allr))
        pct = 100.0 * ranks / max(len(allr) - 1, 1)
        split = np.cumsum([len(r) for r in rates])[:-1]
        return (np.split(pct, split), Normalize(0, 100),
                "spread rate, percentile within this perimeter (red = fastest)")
    vmax = float(cfg["plot"]["spread_max_kmh"])
    return rates, Normalize(0, vmax), f"local spread rate (km/h; red = {vmax:g} or more)"


def draw_gradient(ax, rings, values, norm, lw=2.0):
    from matplotlib.collections import LineCollection
    lc = None
    for xy, v in zip(rings, values):
        closed = np.vstack([xy, xy[:1]])
        vv = np.append(v, v[:1])
        segs = np.stack([closed[:-1], closed[1:]], axis=1)
        lc = LineCollection(segs, cmap=SPREAD_CMAP, norm=norm, linewidths=lw, zorder=6.5,
                            capstyle="round")
        lc.set_array(0.5 * (vv[:-1] + vv[1:]))
        ax.add_collection(lc)
    return lc


def wind_uv_at(summary, t_s):
    """(u, v) the run used at t_s: the schedule's wind then, or the constant wind."""
    w = summary["wind"]
    if w.get("schedule"):
        u, v = schedule_uv(w["schedule"], t_s)
        return float(u), float(v)
    return w["u_ms"], w["v_ms"]


def draw_barbs(ax, cfg, summary, t_s, xlim, ylim):
    """Uniform wind barbs (the wind is the same everywhere), about every
    plot.barb_spacing_km, light and behind the fire. Returns True if drawn."""
    if not cfg["plot"]["wind_barbs"]:
        return False
    u, v = wind_uv_at(summary, t_s)
    s = cfg["plot"]["barb_spacing_km"]
    xs = np.arange(xlim[0] + s / 2, xlim[1], s)
    ys = np.arange(ylim[0] + s / 2, ylim[1], s)
    X, Y = np.meshgrid(xs, ys)
    ax.barbs(X, Y, np.full_like(X, u * MS_TO_KT), np.full_like(Y, v * MS_TO_KT), length=5.5,
             linewidth=0.7, color="#5b6b7d", alpha=0.6, zorder=2)
    return True


# ------------------------------------------------------------------ titles

def elapsed(t_s):
    """'t+5 h' on the hour, else 't+5:05' (hours:minutes since the start)."""
    t_s = int(round(t_s))
    h, m = divmod(t_s // 60, 60)
    return f"t+{h} h" if m == 0 else f"t+{h}:{m:02d}"


def time_label(cfg, t_s):
    t = parse_utc(cfg["run"]["start_time_utc"]) + timedelta(seconds=int(t_s))
    lab = t.strftime("%H:%M UTC")
    lt = cfg["run"].get("local_time")
    if lt:
        lab += (t + timedelta(hours=lt["utc_offset_hr"])).strftime(f" (%-I:%M %p {lt['name']})")
    return lab


def param_line(cfg):
    """'spread factor 0.2 · dead fuel moisture 3% · non-burnables burn slowed: ...'"""
    ff, fuel = cfg.get("forefire") or {}, cfg.get("fuel") or {}
    parts = []
    if "propagationSpeedAdjustmentFactor" in ff:
        parts.append(f"spread factor {ff['propagationSpeedAdjustmentFactor']:g}")
    md = fuel.get("dead_fuel_moisture")
    if md is not None:
        parts.append(f"dead fuel moisture {md * 100:g}%")
    by_factor = {}
    for rule in fuel.get("nonburnable_fill") or []:
        names = [NB_NAMES.get(c, f"NB {c}") for c in rule["codes"]]
        if rule.get("max_width_m"):
            names = [f"narrow {n}" for n in names]
        by_factor.setdefault(rule.get("spread_factor", 1), []).extend(names)
    if by_factor:
        groups = [f"{', '.join(n)} {f:g}×" for f, n in sorted(by_factor.items(), reverse=True)]
        parts.append("non-burnables burn slowed: " + "; ".join(groups))
    return " · ".join(parts)


def _wrap(text, ax, fontsize, bold=False):
    """Wrap text to (about) the map's width, so titles never stick out past
    the map (fixed-size GIF frames would cut them off)."""
    ax.apply_aspect()
    width_pt = ax.get_position().width * ax.figure.get_figwidth() * 72
    chars = max(40, int(width_pt / (fontsize * (0.62 if bold else 0.53))))
    return textwrap.wrap(text, chars)


def title(ax, cfg, t_s, note=""):
    """plot.title (default case_name) in bold, then plot.subtitle, the time,
    the run's parameters and `note`, wrapped to the map's width. Call after
    the map limits are set."""
    p = cfg["plot"]
    parts = [p.get("subtitle"), f"{elapsed(t_s)} · {time_label(cfg, t_s)}", param_line(cfg), note]
    lines = [ln for part in parts if part for ln in _wrap(part, ax, 8.5)]
    ax.text(0, 1.012, "\n".join(lines), transform=ax.transAxes, ha="left", va="bottom",
            fontsize=8.5, linespacing=1.4)
    ax.set_title("\n".join(_wrap(p.get("title") or cfg["case_name"], ax, 12.5, bold=True)),
                 fontsize=12.5, fontweight="bold", loc="left", pad=8 + 12.5 * len(lines))


# ------------------------------------------------------------------- figure

def spread_frame(cfg, summary, domain, bg, xlim, ylim, initial, reference, rings, rates, t_s,
                 history=(), dpi=140):
    """One spread map (also one animation frame, with dpi=ANIMATION_DPI)."""
    fig, ax = plt.subplots(figsize=(11, 7.6), dpi=dpi)
    draw_background(ax, bg, domain, xlim, ylim)
    barbs = draw_barbs(ax, cfg, summary, t_s, xlim, ylim)
    for j, xy in enumerate(history):                       # earlier hourly perimeters (animation)
        ax.plot(*_closed(xy), "-", color="#8c8c8c", lw=0.6, zorder=4,
                label="earlier perimeters (hourly)" if j == 0 else None)
    draw_reference(ax, reference, cfg)
    for j, xy in enumerate(initial):
        ax.plot(*_closed(xy), "--", color="#555555", lw=0.9, zorder=6,
                label="start perimeter" if j == 0 else None)
    if rates is not None:
        values, norm, cb_label = spread_norm(cfg, rates)
        lc = draw_gradient(ax, rings, values, norm)
        cb = fig.colorbar(lc, ax=ax, orientation="horizontal", fraction=0.045, pad=0.1,
                          extend="max" if cfg["plot"]["spread_scale"] == "fixed" else "neither")
        cb.set_label(cb_label)
    else:
        for xy in rings:
            ax.plot(*_closed(xy), "-", color="k", lw=2.0, zorder=6.5)
    finish_map(ax, bg, domain, xlim, ylim)
    ax.legend(loc="upper left", fontsize=8, framealpha=0.9)
    note = f"barbs: wind (kt), every ~{cfg['plot']['barb_spacing_km']:g} km" if barbs else ""
    title(ax, cfg, t_s, note)
    return fig, ax


def _key_colors():
    """Colours the GIF palette must contain EXACTLY: black/white/greys, the
    spread ramp and the reference band."""
    cols = [(0, 0, 0), (255, 255, 255), (85, 85, 85), (140, 140, 140)]
    cols += [tuple(int(round(255 * c)) for c in SPREAD_CMAP(x)[:3]) for x in np.linspace(0, 1, 16)]
    ref = matplotlib.colors.to_rgb(REFERENCE_COLOR)
    cols += [tuple(int(round(255 * c)) for c in ref),
             tuple(int(round(255 * (0.4 * c + 0.6 * 0.97))) for c in ref)]   # band over the map
    return list(dict.fromkeys(cols))


class GifWriter:
    """Collects animation frames with ONE fixed size and ONE palette: the key
    colours exactly, the rest chosen from the first frame."""

    def __init__(self):
        self.frames, self.size, self.palette = [], None, None
        self.key = _key_colors()

    def add(self, fig):
        import io
        from PIL import Image
        buf = io.BytesIO()
        plt.tight_layout()
        fig.savefig(buf, format="png", dpi=ANIMATION_DPI)   # fixed size: no bbox_inches="tight"
        plt.close(fig)
        buf.seek(0)
        img = Image.open(buf).convert("RGB")
        if self.size is None:
            self.size = img.size
            n_free = 256 - len(self.key)
            free = img.quantize(colors=n_free, method=Image.Quantize.MEDIANCUT).getpalette()[:3 * n_free]
            free += [0, 0, 0] * (n_free - len(free) // 3)
            self.palette = Image.new("P", (1, 1))
            self.palette.putpalette(free + [v for c in self.key for v in c])
        elif img.size != self.size:                        # safety net: equal-size frames
            img = img.resize(self.size)
        self.frames.append(img.quantize(palette=self.palette, dither=Image.Dither.NONE))

    def write(self, out, frame_ms):
        durations = [frame_ms] * (len(self.frames) - 1) + [max(frame_ms, 2000)]   # hold the last
        self.frames[0].save(out, save_all=True, append_images=self.frames[1:], duration=durations,
                            loop=0, optimize=False)
        return out


def plot_spread(cfg):
    """Hourly spread maps and (plot.animation) the GIF for one finished run.
    Returns the files written."""
    case = cfgmod.case_dir(cfg)
    summary_path = case / "run_summary.json"
    if not summary_path.exists():
        raise FileNotFoundError(f"{summary_path} not found -- run `ffkit-run` first")
    summary = json.loads(summary_path.read_text())
    domain = geo.load_domain(case / "domain.json")
    bg = load_background(cfg, domain)
    initial = ([geo.resolve_perimeter(cfg, domain) / 1000] if summary.get("start_perimeter") else [])
    reference = reference_rings_km(cfg, domain)

    rings = {}
    for s in summary["steps"]:
        xy = read_perimeter(case / "output" / f"perimeter_t{s['t_s']:05d}.geojson", domain)
        if xy is not None:
            rings[s["t_s"]] = [xy / 1000]
    times = sorted(rings)
    if not times:
        print("no perimeters to plot")
        return []

    def rates(t):
        k = times.index(t)
        prev, t_prev = (rings[times[k - 1]], times[k - 1]) if k else (initial, 0)
        return spread_rates_kmh(rings[t], prev, t - t_prev) if prev else None

    xlim, ylim = view([xy for rr in rings.values() for xy in rr] + initial + reference,
                      domain["Lx"] / 1000, domain["Ly"] / 1000, clamp=bg[0] == "fuels")
    out_dir = case / "output"
    written = []
    for t in times:
        if t % 3600 == 0 or t == times[-1]:
            fig, ax = spread_frame(cfg, summary, domain, bg, xlim, ylim, initial, reference,
                                   rings[t], rates(t), t)
            out = out_dir / f"t{t / 3600:g}h_spread.png"
            plt.tight_layout()
            plt.savefig(out, bbox_inches="tight")
            plt.close(fig)
            written.append(out)
    if cfg["plot"]["animation"]:
        gif, history = GifWriter(), []
        for t in times:
            fig, ax = spread_frame(cfg, summary, domain, bg, xlim, ylim, initial, reference,
                                   rings[t], rates(t), t, history=list(history), dpi=ANIMATION_DPI)
            gif.add(fig)
            if t % 3600 == 0:
                history.extend(rings[t])
        written.append(gif.write(out_dir / "spread_animation.gif", int(cfg["plot"]["animation_frame_ms"])))
    for p in written:
        print(f"wrote {p}")
    return written

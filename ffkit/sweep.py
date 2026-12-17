"""
Wind-mixing sweep: many runs from ONE base config, differing only in wind.

For each alpha in the sweep file the wind schedule is

    wind(t) = low(t) + alpha * (high(t) - low(t))        (blended in u, v)

so alpha = 0 is the `wind_low` schedule (e.g. surface winds), alpha = 1 is
`wind_high` (e.g. the 0.5 km low-level-jet winds), and alpha in between is
"that fraction of the jet's momentum mixed down". Speed AND direction move
together, hour by hour. No config file is written per run by you: the sweep
writes them itself into cases/<sweep_name>/_configs/.

Usage:
    python -m ffkit.sweep SWEEP.yaml [--jobs N]
    python -m ffkit.sweep SWEEP.yaml --report-only   # redo tables/figures/maps
                                                     # from finished runs
    python -m ffkit.sweep SWEEP.yaml --only 0.1 0.3  # (re)run just these alphas,
                                                     # then rebuild the full report

If ForeFire crashes during a run (docs/06_known_issues.md, issue 8), that run
is retried once with perimeterResolution + 1 m; the results table says so in
its `note` column.

Sweep file (YAML):
    sweep_name: ross_alpha_8h                  # runs go in cases/<sweep_name>/
    base_config: config/ross_fire/....yaml     # everything except the wind
    alpha: [0.0, 0.1, 0.2]                     # values to run
    wind_low:  [{t_hr: 3, speed_ms: 6.9, direction_deg: 185}, ...]
    wind_high: [{t_hr: 3, speed_ms: 17.9, direction_deg: 194}, ...]   # same t_hr list
    jobs: 4                                    # runs at the same time (optional)
    local_time: {name: CDT, utc_offset_hr: -5} # optional, labels the wind figure
    targets:                                   # optional, for scoring
      area_acres: 50000                        # observed size at the END of the run
      perimeter: config/ross_fire/perimeter_6am_fox4.geojson
      perimeter_label: "6 am perimeter (FOX 4)"

Outputs in cases/<sweep_name>/:
    <run>/...                  each run's usual outputs; maps have the target
                               perimeter overlaid (fire_map_zoom_overlay.png)
    <run>/log.txt              that run's console output
    sweep_results.csv          one row per alpha: size, error vs target, overlap scores
    sweep_results.png          size and agreement vs alpha
    sweep_winds.csv            every run's wind every 30 min (speed, direction,
                               and whether it is a schedule entry, blended, or held)
    sweep_winds.png            those winds through the run, one line per alpha
"""
import argparse
import contextlib
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import yaml

from . import ROOT
from .config import resolve_path
from .wind import schedule_table, schedule_uv, speed_dir_to_uv, uv_to_speed_dir

HA_PER_ACRE = 0.40468564224


def mixed_schedule(low, high, alpha):
    """Blend two schedules with the same t_hr list: low + alpha * (high - low),
    in u and v."""
    if [e["t_hr"] for e in low] != [e["t_hr"] for e in high]:
        raise ValueError("wind_low and wind_high must list the same t_hr values")
    out = []
    for lo, hi in zip(low, high):
        ul, vl = speed_dir_to_uv(lo["speed_ms"], lo["direction_deg"])
        uh, vh = speed_dir_to_uv(hi["speed_ms"], hi["direction_deg"])
        speed, direction = uv_to_speed_dir(ul + alpha * (uh - ul), vl + alpha * (vh - vl))
        out.append({"t_hr": lo["t_hr"], "speed_ms": round(speed, 3),
                    "direction_deg": round(direction, 2)})
    return out


def run_name(alpha):
    return f"alpha_{alpha:.2f}"


def write_run_configs(sweep):
    """One config per alpha in cases/<sweep_name>/_configs/; returns
    [(alpha, path)]."""
    base = yaml.safe_load(resolve_path(sweep["base_config"]).read_text())
    out_dir = ROOT / "cases" / sweep["sweep_name"] / "_configs"
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for alpha in sweep["alpha"]:
        cfg = dict(base, case_name=run_name(alpha), case_group=sweep["sweep_name"],
                   wind={"schedule": mixed_schedule(sweep["wind_low"], sweep["wind_high"], alpha)})
        p = out_dir / f"{run_name(alpha)}.yaml"
        p.write_text(f"# written by ffkit.sweep for alpha = {alpha}\n" + yaml.safe_dump(cfg, sort_keys=False))
        paths.append((alpha, p))
    return paths


def run_one(alpha, cfg_path, targets):
    """Build, run and plot one sweep member (in its own process); its console
    output goes to <case>/log.txt. Returns one results row."""
    from .case_builder import build_case
    from .config import case_dir, load_config
    from .plotting import plot_case
    from .runner import run_case

    case = Path(cfg_path).parent.parent / run_name(alpha)
    case.mkdir(parents=True, exist_ok=True)
    overlay = targets.get("perimeter")
    label = targets.get("perimeter_label", "target perimeter")
    if overlay:
        overlay = str(resolve_path(overlay))
    with open(case / "log.txt", "w") as log, contextlib.redirect_stdout(log), \
            contextlib.redirect_stderr(log):
        cfg = load_config(cfg_path)
        assert case_dir(cfg) == case
        build_case(cfg)
        note_file = case / "sweep_note.txt"
        note_file.unlink(missing_ok=True)
        summary = run_case(cfg)
        if summary["status"].startswith("CRASHED"):
            # ForeFire crashes depend on the exact numbers: nudge the marker
            # spacing by 1 m and try once more (issue 8).
            old = cfg["forefire"]["perimeterResolution"]
            cfg["forefire"]["perimeterResolution"] = old + 1
            note = (f"first try {summary['status']}; retried with perimeterResolution "
                    f"{old:g} -> {old + 1:g}")
            print(note)
            note_file.write_text(note)
            run_case(cfg)
        try:
            plot_case(cfg, zoom=True, overlay=overlay, overlay_label=label)
        except Exception as exc:                 # a failed map must not lose the run
            print(f"plotting failed: {exc}")
    return results_row(alpha, case, targets, overlay)


def report_one(alpha, cfg_path, targets):
    """--report-only: redraw one finished run's map and return its row."""
    from .config import load_config
    from .plotting import plot_case

    case = Path(cfg_path).parent.parent / run_name(alpha)
    overlay = targets.get("perimeter")
    if overlay:
        overlay = str(resolve_path(overlay))
    with open(case / "replot_log.txt", "w") as log, contextlib.redirect_stdout(log), \
            contextlib.redirect_stderr(log):
        plot_case(load_config(cfg_path), zoom=True, overlay=overlay,
                  overlay_label=targets.get("perimeter_label", "target perimeter"))
    return results_row(alpha, case, targets, overlay)


def collect_one(alpha, cfg_path, targets):
    """--only: a row for a run that is NOT being rerun (read from its files)."""
    overlay = targets.get("perimeter")
    return results_row(alpha, Path(cfg_path).parent.parent / run_name(alpha), targets,
                       str(resolve_path(overlay)) if overlay else None)


def results_row(alpha, case, targets, overlay):
    """One results row from a finished run's run_summary.json (+ overlay_stats.json)."""
    if not (case / "run_summary.json").exists():
        return {"alpha": alpha, "case": case.name, "status": "NO SUMMARY (not run, or failed)"}
    summary = json.loads((case / "run_summary.json").read_text())
    row = {"alpha": alpha, "case": case.name, "status": summary["status"]}
    if (case / "sweep_note.txt").exists():
        row["note"] = (case / "sweep_note.txt").read_text().strip()
    if summary["steps"]:
        last = summary["steps"][-1]
        row.update(t_end_h=last["t_s"] / 3600, area_ha=last["area_ha"],
                   area_acres=last["area_ha"] / HA_PER_ACRE, head_run_km=last["head_run_km"])
        if targets.get("area_acres"):
            row["area_error_pct"] = 100 * (row["area_acres"] / targets["area_acres"] - 1)
        stats_path = case / "output" / "overlay_stats.json"
        if overlay and stats_path.exists():
            final = json.loads(stats_path.read_text())["steps"][-1]
            row.update({k: final[k] for k in ("overlap_ha", "pct_sim_in_obs", "pct_obs_covered", "jaccard")})
    return row


COLUMNS = ["alpha", "case", "status", "t_end_h", "area_ha", "area_acres", "area_error_pct",
           "head_run_km", "overlap_ha", "pct_sim_in_obs", "pct_obs_covered", "jaccard", "note"]


def finished(row):
    """True if the run reached its full duration (CLEAN). Runs that stopped
    early (e.g. the fire hit the domain edge) report the area at an EARLIER
    time, so they are never used to pick the best alpha."""
    return row.get("status") == "CLEAN" and "area_acres" in row


def alpha_matching_area(rows, target_acres):
    """Alpha where the final area crosses the target, by linear interpolation
    between neighbouring FINISHED runs (None if it never crosses)."""
    pts = [(r["alpha"], r["area_acres"]) for r in rows if finished(r)]
    for (a0, s0), (a1, s1) in zip(pts, pts[1:]):
        if (s0 - target_acres) * (s1 - target_acres) <= 0 and s1 != s0:
            return a0 + (target_acres - s0) * (a1 - a0) / (s1 - s0)
    return None


def plot_results(rows, targets, path, title):
    """Two panels sharing the alpha axis: size (with the target line), and the
    three agreement scores in % (one unit, one axis)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, ink2, grid = "#0b0b0b", "#52514e", "#e4e3df"
    blue, orange, aqua = "#2a78d6", "#eb6834", "#1baf7a"     # categorical slots 1-3, fixed order
    ok = [r for r in rows if finished(r)]           # runs that stopped early are left out
    a = [r["alpha"] for r in ok]
    dropped = [r for r in rows if not finished(r)]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.5, 7), sharex=True, dpi=140)
    for ax in (ax1, ax2):
        ax.set_facecolor("#fcfcfb")
        ax.grid(True, color=grid, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.spines["left"].set_color(ink2)
        ax.spines["bottom"].set_color(ink2)
        ax.tick_params(colors=ink2, labelsize=9)

    ax1.plot(a, [r["area_acres"] for r in ok], "-o", color=blue, lw=2, ms=6,
             mec="#fcfcfb", mew=1.5, label="simulated size at end of run")
    if targets.get("area_acres"):
        ax1.axhline(targets["area_acres"], color=ink2, lw=1.2, ls="--",
                    label=f"observed: {targets['area_acres']:,.0f} acres")
        a_star = alpha_matching_area(ok, targets["area_acres"])
        if a_star is not None:
            ax1.axvline(a_star, color=ink2, lw=0.8, ls=":")
            ax1.annotate(f"size matches at α ≈ {a_star:.2f}", (a_star, targets["area_acres"]),
                         xytext=(6, 8), textcoords="offset points", fontsize=9, color=ink)
    ax1.set_ylabel("burned area (acres)", color=ink, fontsize=10)
    ax1.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax1.legend(loc="best", fontsize=8.5, framealpha=0.9, edgecolor="none", labelcolor=ink)
    ax1.set_title(title, fontsize=11, color=ink, loc="left")

    scored = [r for r in ok if "jaccard" in r]
    if scored:
        sa = [r["alpha"] for r in scored]
        series = [("jaccard", 100, "Jaccard × 100", blue),
                  ("pct_sim_in_obs", 1, "% of simulated inside observed", orange),
                  ("pct_obs_covered", 1, "% of observed reached", aqua)]
        ends = []
        for key, mult, label, color in series:
            ys = [r[key] * mult for r in scored]
            ax2.plot(sa, ys, "-o", color=color, lw=2, ms=6, mec="#fcfcfb", mew=1.5, label=label)
            ends.append([ys[-1], label])
        # direct labels at the line ends, nudged apart so they never overlap
        ends.sort()
        for i in range(1, len(ends)):
            ends[i][0] = max(ends[i][0], ends[i - 1][0] + 6)
        for y, label in ends:
            ax2.annotate(label, (sa[-1], y), xytext=(8, 0), textcoords="offset points",
                         va="center", fontsize=8, color=ink2, annotation_clip=False)
        ax2.set_ylim(0, 100)
        ax2.set_ylabel(f"agreement with {targets.get('perimeter_label', 'target')} (%)",
                       color=ink, fontsize=10)
        ax2.legend(loc="best", fontsize=8.5, framealpha=0.9, edgecolor="none", labelcolor=ink)
    ax2.set_xlabel("α  (0 = low/surface wind, 1 = high/jet wind)", color=ink, fontsize=10)
    if dropped:
        ax2.text(0, -0.28, "not shown (stopped early, e.g. fire reached the domain edge): α = "
                 + ", ".join(f"{r['alpha']:.2f}" for r in dropped), transform=ax2.transAxes,
                 fontsize=8, color=ink2)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def write_wind_outputs(sweep, group):
    """sweep_winds.csv (every 30 min, every alpha), a printed hourly table,
    and sweep_winds.png."""
    base = yaml.safe_load(resolve_path(sweep["base_config"]).read_text())
    run = base.get("run", {})
    duration = run.get("duration_hr", 5.0)
    start = run.get("start_time_utc")
    scheds = {a: mixed_schedule(sweep["wind_low"], sweep["wind_high"], a) for a in sweep["alpha"]}

    with open(group / "sweep_winds.csv", "w", newline="") as f:
        cols = ["alpha", "t_hr", "utc", "speed_ms", "speed_kt", "direction_deg", "how"]
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for a, s in scheds.items():
            for r in schedule_table(s, duration, start):
                w.writerow({"alpha": a, **r})

    hourly = {a: [r for r in schedule_table(s, duration, start) if float(r["t_hr"]).is_integer()]
              for a, s in scheds.items()}
    hdr = hourly[sweep["alpha"][0]]
    print("\nwind by hour, m/s from deg (blended linearly between schedule entries; "
          "'h' = held before the first / after the last entry):")
    print("alpha " + " ".join(f"{(r['utc'][:2] + 'Z') if r['utc'] else ('t+' + str(int(r['t_hr']))):>9}"
                              for r in hdr))
    for a, rows in hourly.items():
        print(f"{a:5.2f} " + " ".join(
            f"{r['speed_ms']:4.1f}/{r['direction_deg']:03d}{'h' if r['how'] == 'held' else ' '}"
            for r in rows))
    plot_winds(scheds, duration, start, sweep.get("local_time"), group / "sweep_winds.png",
               sweep["sweep_name"])


def plot_winds(scheds, duration, start, local_time, path, title):
    """Speed and direction through the run, one line per alpha (sequential
    blue: light = low alpha, dark = high), hodograph times marked, held
    stretches shaded."""
    from datetime import datetime, timedelta

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap, Normalize

    ink, ink2, grid = "#0b0b0b", "#52514e", "#e4e3df"
    cmap = LinearSegmentedColormap.from_list(
        "blue_seq", ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281", "#0d366b"])
    alphas = sorted(scheds)
    norm = Normalize(min(alphas), max(alphas) if max(alphas) > min(alphas) else min(alphas) + 1)
    t = np.linspace(0, duration * 3600, int(duration * 12) + 1)          # every 5 min
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.5, 7), sharex=True, dpi=140)
    for ax in (ax1, ax2):
        ax.set_facecolor("#fcfcfb")
        ax.grid(True, color=grid, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(ink2)
        ax.tick_params(colors=ink2, labelsize=9)
    for a in alphas:
        u, v = schedule_uv(scheds[a], t)
        speed = np.hypot(u, v)
        direction = (270.0 - np.degrees(np.arctan2(v, u))) % 360.0
        ax1.plot(t / 3600, speed, color=cmap(norm(a)), lw=2)
        ax2.plot(t / 3600, direction, color=cmap(norm(a)), lw=2)

    entries = [e["t_hr"] for e in scheds[alphas[0]]]
    t0 = datetime.fromisoformat(start.replace("Z", "+00:00")) if start else None
    for ax in (ax1, ax2):
        if entries[0] > 0:
            ax.axvspan(0, entries[0], color=grid, alpha=0.6, lw=0)
        if entries[-1] < duration:
            ax.axvspan(entries[-1], duration, color=grid, alpha=0.6, lw=0)
        for e in entries:
            ax.axvline(e, color=ink2, lw=0.8, ls=":")
    # labels sit just ABOVE the speed panel, so they never cover a line
    top = ax1.get_xaxis_transform()            # x in data, y in axes fraction
    for e in entries:
        lab = (t0 + timedelta(hours=e)).strftime("%HZ") if t0 else f"t+{e:g} h"
        ax1.text(e, 1.01, lab + "\nhodograph" if t0 else lab, transform=top, ha="center",
                 va="bottom", fontsize=7.5, color=ink2)
    if entries[0] > 0:
        ax1.text(entries[0] / 2, 1.01, "held at first entry", transform=top, ha="center",
                 va="bottom", fontsize=8, color=ink2)
    if entries[-1] < duration:
        ax1.text((entries[-1] + duration) / 2, 1.01, "held at last entry", transform=top,
                 ha="center", va="bottom", fontsize=8, color=ink2)

    ax1.set_ylabel("wind speed (m/s)", color=ink, fontsize=10)
    ax1.secondary_yaxis("right", functions=(lambda ms: ms * 1.943844, lambda kt: kt / 1.943844)) \
        .set_ylabel("knots", color=ink2, fontsize=9)
    ax2.set_ylabel("direction wind blows FROM (°)", color=ink, fontsize=10)
    hours = np.arange(0, duration + 0.01, 1)
    ax2.set_xticks(hours)
    if t0:
        labels = []
        for h in hours:
            utc = t0 + timedelta(hours=float(h))
            lab = utc.strftime("%HZ")
            if local_time:
                loc = utc + timedelta(hours=local_time["utc_offset_hr"])
                lab += "\n" + loc.strftime("%-I %p").lower()
            labels.append(lab)
        ax2.set_xticklabels(labels)
        ax2.set_xlabel("time (UTC" + (f" / {local_time['name']}" if local_time else "") + ")",
                       color=ink, fontsize=10)
    else:
        ax2.set_xlabel("hours since start", color=ink, fontsize=10)
    ax2.set_xlim(0, duration)
    ax1.set_title(f"{title}: wind given to ForeFire (blended linearly between hodographs)",
                  fontsize=11, color=ink, loc="left", pad=30)
    sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
    cb = fig.colorbar(sm, ax=(ax1, ax2), pad=0.1, fraction=0.04)
    cb.set_label("α  (0 = low/surface, 1 = high/jet)", color=ink, fontsize=9)
    cb.ax.tick_params(labelsize=8, colors=ink2)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def run_sweep(sweep_path, jobs=None, report_only=False, only=None):
    sweep = yaml.safe_load(Path(sweep_path).read_text())
    for key in ("sweep_name", "base_config", "alpha", "wind_low", "wind_high"):
        if key not in sweep:
            sys.exit(f"sweep file is missing '{key}'")
    targets = sweep.get("targets") or {}
    jobs = jobs or sweep.get("jobs", 4)
    group = ROOT / "cases" / sweep["sweep_name"]
    configs = write_run_configs(sweep)
    if only:
        unknown = [o for o in only if not any(abs(o - a) < 1e-9 for a, _ in configs)]
        if unknown:
            sys.exit(f"--only {unknown}: not in this sweep's alpha list {sweep['alpha']}")
    def task_for(alpha):
        if report_only:
            return report_one
        if only and not any(abs(alpha - o) < 1e-9 for o in only):
            return collect_one                      # keep the existing result
        return run_one
    n_run = len(configs) if not only else len(only)
    verb = "re-plotting" if report_only else "running"
    print(f"sweep {sweep['sweep_name']}: {verb} {n_run} of {len(configs)} runs, "
          f"{jobs} at a time -> {group}")

    rows = []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(task_for(a), a, p, targets): a for a, p in configs}
        for fut in as_completed(futures):
            alpha = futures[fut]
            try:
                row = fut.result()
            except Exception as exc:                       # keep going; record the failure
                row = {"alpha": alpha, "case": run_name(alpha), "status": f"ERROR: {exc}"}
            rows.append(row)
            size = f"{row['area_acres']:,.0f} acres" if "area_acres" in row else "no perimeter"
            note = f"  ({row['note']})" if row.get("note") else ""
            print(f"  [{len(rows)}/{len(configs)}] alpha {alpha:.2f}: {row['status']}, {size}{note}")
    rows.sort(key=lambda r: r["alpha"])

    with open(group / "sweep_results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    plot_results(rows, targets, group / "sweep_results.png", f"{sweep['sweep_name']}")

    print(f"\n{'alpha':>5} {'status':>8} {'acres':>8} {'vs target':>9} {'Jaccard':>8} "
          f"{'sim in obs':>10} {'obs reached':>11}")
    for r in rows:
        print(f"{r['alpha']:5.2f} {r['status'][:8]:>8} {r.get('area_acres', float('nan')):8,.0f} "
              f"{r.get('area_error_pct', float('nan')):+8.1f}% {r.get('jaccard', float('nan')):8.3f} "
              f"{r.get('pct_sim_in_obs', float('nan')):9.1f}% {r.get('pct_obs_covered', float('nan')):10.1f}%")
    if targets.get("area_acres"):
        a_star = alpha_matching_area(rows, targets["area_acres"])
        print(f"\nsize matches {targets['area_acres']:,} acres at alpha ≈ "
              + (f"{a_star:.2f}" if a_star is not None else "(not crossed in this range)"))
    unfinished = [r for r in rows if not finished(r)]
    if unfinished:
        print(f"\nnot used for the best-alpha picks (stopped early or failed): "
              + ", ".join(f"{r['alpha']:.2f} ({r['status']})" for r in unfinished))
    scored = [r for r in rows if "jaccard" in r and finished(r)]
    if scored:
        best = max(scored, key=lambda r: r["jaccard"])
        print(f"best shape match (Jaccard {best['jaccard']:.3f}) at alpha = {best['alpha']:.2f}")
    write_wind_outputs(sweep, group)
    for name in ("sweep_results.csv", "sweep_results.png", "sweep_winds.csv", "sweep_winds.png"):
        print(f"wrote {group / name}")
    return rows


def main():
    p = argparse.ArgumentParser(description="Run a wind-mixing (alpha) sweep from one base config.")
    p.add_argument("sweep", help="sweep YAML file")
    p.add_argument("--jobs", type=int, help="runs at the same time (default: sweep file, else 4)")
    p.add_argument("--report-only", action="store_true",
                   help="don't run ForeFire: rebuild tables, figures and maps from finished runs")
    p.add_argument("--only", type=float, nargs="+", metavar="ALPHA",
                   help="(re)run only these alpha values, then rebuild the full report")
    a = p.parse_args()
    run_sweep(a.sweep, a.jobs, a.report_only, a.only)


if __name__ == "__main__":
    main()

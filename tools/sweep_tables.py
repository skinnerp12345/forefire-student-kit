"""
One results table per sweep, side by side in a Markdown file.

Usage:
    python tools/sweep_tables.py [SWEEP.yaml ...] [--out FILE]

With no sweep files, uses the four Ross fire 8-hour alpha sweeps. Reads each
run's own files (run_summary.json, overlay_stats.json), so it works while a
sweep is still running: runs without results show as "pending". Writes
cases/sweep_tables.md (or --out) and prints it.

Columns:
  wind 06Z / 08Z    the wind the run used at 06Z and 08Z (kt, from deg)
  acres at 6 am     final burned area (end of the run)
  vs target         % difference from the target size (e.g. 50,000 acres)
  % of obs burned   % of the observed (6 am) perimeter's area the run reached
  % of sim inside   % of the run's burned area that lies inside the observed perimeter
  Jaccard           overlap / union (0 = no overlap, 1 = identical shape)
  head run          farthest advance downwind from the start perimeter (km)
Rows marked "size" / "shape" are the finished runs closest to the target size
and with the highest Jaccard. Runs that did not finish (TIMEOUT, FAILED, ...)
show the values at the time they stopped, in brackets, and are never marked.
"""
import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ffkit.sweep import collect_one, finished, mixed_schedule, run_name  # noqa: E402
from ffkit.wind import schedule_table  # noqa: E402

DEFAULT = ["ross_8h_alpha_sweep", "ross_8h_alpha_sweep_noroads",
           "ross_8h_alpha_sweep_psaf0p6", "ross_8h_alpha_sweep_noroads_psaf0p6"]


def describe(sweep):
    base = yaml.safe_load((ROOT / sweep["base_config"]).read_text())
    factor = base["forefire"]["propagationSpeedAdjustmentFactor"]
    roads = "roads removed" if base.get("fuel", {}).get("nonburnable_fill") else "roads kept"
    return f"{roads}, spread factor {factor:g}", base


def wind_at(sched, base, utc):
    rows = schedule_table(sched, base["run"]["duration_hr"], base["run"].get("start_time_utc"), 60)
    r = next(r for r in rows if r["utc"].startswith(utc))
    return f"{r['speed_kt']:.0f} kt/{r['direction_deg']:03d}°"


def table(sweep_path):
    sweep = yaml.safe_load(Path(sweep_path).read_text())
    title, base = describe(sweep)
    targets = sweep.get("targets") or {}
    rows = []
    cfg_dir = ROOT / "cases" / sweep["sweep_name"] / "_configs"   # read only: a sweep may be running
    for alpha in sweep["alpha"]:
        r = collect_one(alpha, cfg_dir / f"{run_name(alpha)}.yaml", targets)
        r["sched"] = mixed_schedule(sweep["wind_low"], sweep["wind_high"], alpha)
        rows.append(r)
    done = [r for r in rows if finished(r) and "jaccard" in r]
    best_size = min(done, key=lambda r: abs(r["area_error_pct"]), default=None)
    best_shape = max(done, key=lambda r: r["jaccard"], default=None)

    out = [f"### {sweep['sweep_name']} ({title})", "",
           f"Target: {targets.get('area_acres', 0):,} acres and "
           f"{targets.get('perimeter_label', 'the observed perimeter')} at 6 am; observed head run ~23.5 km.",
           "",
           "| α | wind 06Z | wind 08Z | status | acres at 6 am | vs target | % of obs burned "
           "| % of sim inside | Jaccard | head run (km) | best |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        w6, w8 = wind_at(r["sched"], base, "06"), wind_at(r["sched"], base, "08")
        if "area_acres" not in r:
            out.append(f"| {r['alpha']:.1f} | {w6} | {w8} | pending | | | | | | | |")
            continue
        ok = finished(r)
        def fmt(v, spec, unit=""):
            s = format(v, spec) + unit
            return s if ok else f"({s})"
        status = "CLEAN" if ok else f"{r['status'].split('(')[0]} at {r['t_end_h']:g} h"
        if r.get("note"):
            status += " †"
        best = " ".join(x for x, b in (("size", best_size), ("shape", best_shape)) if b is r)
        out.append(
            f"| {r['alpha']:.1f} | {w6} | {w8} | {status} | {fmt(r['area_acres'], ',.0f')} "
            f"| {fmt(r['area_error_pct'], '+.0f', '%')} | {fmt(r.get('pct_obs_covered', float('nan')), '.0f', '%')} "
            f"| {fmt(r.get('pct_sim_in_obs', float('nan')), '.0f', '%')} "
            f"| {fmt(r.get('jaccard', float('nan')), '.2f')} | {fmt(r['head_run_km'], '.1f')} | {best} |")
    if any(r.get("note") for r in rows):
        out += ["", "† ForeFire crashed on the first try; rerun with perimeterResolution + 1 m "
                "(docs/06_known_issues.md, issue 8)."]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("sweeps", nargs="*", help="sweep YAML files (default: the four Ross sweeps)")
    p.add_argument("--out", default=str(ROOT / "cases" / "sweep_tables.md"))
    a = p.parse_args()
    paths = a.sweeps or [ROOT / "config" / "ross_fire" / f"{s}.yaml" for s in DEFAULT]
    text = "# Sweep results\n\n" + "\n\n".join(table(s) for s in paths) + "\n"
    Path(a.out).write_text(text)
    print(text)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()

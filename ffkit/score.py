"""
Score finished runs against an observed perimeter (plot.reference_perimeter).

Each config's LAST perimeter is compared with its plot.reference_perimeter
(overlap.py), e.g. the Ross fire's 6 am perimeter, observed at the end of
the run. (ffkit-plot --overlay scores every output step instead.)

Usage:
    python -m ffkit.score CONFIG.yaml [CONFIG.yaml ...] [--target-acres 50000]

Prints one row per config and writes cases/<case_name>/score.json:
  acres          burned area at the end of the run
  vs target      % difference from --target-acres (if given)
  % obs burned   share of the observed area the run reached
  % sim inside   share of the run's area inside the observed perimeter
  Jaccard        overlap / union (0 = no overlap, 1 = identical)
"""
import argparse
import json

from . import config as cfgmod
from . import geo
from .overlap import overlap_stats
from .plotting import read_overlay_rings
from .runner import read_perimeter

HA_PER_ACRE = 0.40468564224


def score_case(cfg, target_acres=None):
    """Scores of one finished case (dict); also written to score.json."""
    case = cfgmod.case_dir(cfg)
    ref = cfg["plot"].get("reference_perimeter")
    if not ref:
        raise ValueError(f"{cfg['case_name']}: plot.reference_perimeter is not set")
    summary = json.loads((case / "run_summary.json").read_text())
    if not summary["steps"]:
        return {"case": cfg["case_name"], "status": summary["status"]}
    last = summary["steps"][-1]
    domain = geo.load_domain(case / "domain.json")
    sim = read_perimeter(case / "output" / f"perimeter_t{last['t_s']:05d}.geojson", domain)
    obs = [r * 1000 for r in read_overlay_rings(ref, domain)]
    stats = overlap_stats([sim], obs, cell=domain["res_m"][0])
    row = {"case": cfg["case_name"], "status": summary["status"], "t_end_h": last["t_s"] / 3600,
           "acres": last["area_ha"] / HA_PER_ACRE, "obs_acres": stats["obs_ha"] / HA_PER_ACRE,
           "reference": str(ref), **{k: stats[k] for k in
                                     ("overlap_ha", "pct_obs_covered", "pct_sim_in_obs", "jaccard")}}
    if target_acres:
        row["target_acres"] = target_acres
        row["vs_target_pct"] = 100 * (row["acres"] / target_acres - 1)
    (case / "score.json").write_text(json.dumps(row, indent=2))
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("configs", nargs="+")
    p.add_argument("--target-acres", type=float, help="observed size at the end of the run")
    a = p.parse_args()
    print(f"{'case':<34} {'status':>10} {'acres':>9} {'vs target':>9} {'% obs burned':>12} "
          f"{'% sim inside':>12} {'Jaccard':>7}")
    for path in a.configs:
        r = score_case(cfgmod.load_config(path), a.target_acres)
        if "acres" not in r:
            print(f"{r['case']:<34} {r['status']:>10}  (no perimeter)")
            continue
        vs = f"{r['vs_target_pct']:+.0f}%" if "vs_target_pct" in r else ""
        print(f"{r['case']:<34} {r['status'][:10]:>10} {r['acres']:9,.0f} {vs:>9} "
              f"{r['pct_obs_covered']:11.0f}% {r['pct_sim_in_obs']:11.0f}% {r['jaccard']:7.2f}")


if __name__ == "__main__":
    main()

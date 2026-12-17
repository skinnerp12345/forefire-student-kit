"""
Copy the final perimeter of a finished run into its own GeoJSON file, so a
later run can start from it with `ignition: perimeter: <that file>`.

Usage:
    python tools/final_perimeter.py CASE_NAME OUT.geojson

Reads cases/CASE_NAME/output/perimeters.geojson (true lon/lat, written by
ffkit-run) and writes its last time step as a one-feature FeatureCollection.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(case_name, out_path):
    src = ROOT / "cases" / case_name / "output" / "perimeters.geojson"
    if not src.exists():
        sys.exit(f"{src} not found -- run ffkit-run (or ffkit-all) for {case_name} first")
    summary = json.loads((ROOT / "cases" / case_name / "run_summary.json").read_text())
    features = json.loads(src.read_text())["features"]
    if not features:
        sys.exit(f"{src} has no perimeters (run status {summary['status']})")
    last = max(features, key=lambda f: f["properties"]["t_s"])
    t_s = last["properties"]["t_s"]
    last["properties"] = {
        "source_run": case_name,
        "t_s": t_s,
        "area_ha": round(last["properties"]["area_ha"], 1),
        "run_status": summary["status"],
    }
    out = Path(out_path)
    out.write_text(json.dumps({"type": "FeatureCollection", "features": [last]}))
    print(f"wrote {out}: {case_name} at t = {t_s / 3600:g} h, "
          f"{last['properties']['area_ha']:.0f} ha (run status {summary['status']})")
    if summary["status"] != "CLEAN":
        print("WARNING: that run did not finish cleanly; this is the last good perimeter.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])

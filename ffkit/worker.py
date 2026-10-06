"""
The process that actually runs ForeFire. Students normally never call this
directly -- `ffkit-run` (runner.py) launches it as a separate OS process.

Why a separate process? Two pyforefire.ForeFire() objects in one Python
process silently share/corrupt state (docs/06_known_issues.md, issue 3), and
ForeFire can occasionally hang forever (issue 5), which only a process-level
timeout can stop.

Usage:  python -m ffkit.worker <case_dir>
Reads   <case_dir>/run_request.json  (written by runner.py)
Writes  <case_dir>/output/perimeter_tSSSSS.geojson  (one per output step)
Prints  one JSON line on stdout: {"status": ..., "wall_clock_s": ...}
"""
import json
import sys
import time
from pathlib import Path

import pyforefire


def main(case_dir):
    case_dir = Path(case_dir).resolve()
    req = json.loads((case_dir / "run_request.json").read_text())
    out_dir = case_dir / "output"

    t0 = time.perf_counter()
    ff = pyforefire.ForeFire()
    # ForeFire builds input paths as caseDirectory/ForeFireDataDirectory/file
    # and caseDirectory defaults to the $PWD environment variable, NOT the
    # real working directory; if data.nc isn't found it segfaults. So set
    # caseDirectory explicitly (docs/06_known_issues.md, issue 6).
    ff.setString("caseDirectory", str(case_dir))
    ff.setString("ForeFireDataDirectory", ".")
    ff.setString("fuelsTableFile", "fuels.csv")
    ff.setString("propagationModel", "Rothermel")
    ff.setString("dumpMode", "geojson")
    for name, value in req["forefire"].items():
        ff.setDouble(name, float(value))

    # Wind MUST be set as the plain windU/windV parameters. The documented
    # `trigger[wind;...]` command is silently ignored by the Rothermel model
    # (docs/06_known_issues.md, issue 1).
    ff.setDouble("windU", req["wind_u"])
    ff.setDouble("windV", req["wind_v"])

    ff.execute(f"loadData[data.nc;{req['start_time_utc']}]")
    # Ignite with LOCAL meters. `startFire[lonlat=...]` creates an empty
    # front (issue 2).
    ff.execute(f"startFire[loc=({req['ign_x']},{req['ign_y']},0);t=0]")

    status = "CLEAN"
    for t_target in req["output_times_s"]:
        ff.execute(f"goTo[t={t_target}]")
        outpath = out_dir / f"perimeter_t{t_target:05d}.geojson"
        ff.execute(f"print[{outpath}]")
        raw = outpath.read_text()
        if "nan" in raw.lower():
            status = f"FAILED@t={t_target}s(NaN)"
        elif not json.loads(raw)["features"]:
            status = f"FAILED@t={t_target}s(EMPTY)"
        if status != "CLEAN":
            # A collapsed front can make further goTo[] calls spin forever
            # (issue 5): stop immediately.
            break
    print(json.dumps({"status": status, "wall_clock_s": time.perf_counter() - t0}))


if __name__ == "__main__":
    main(sys.argv[1])

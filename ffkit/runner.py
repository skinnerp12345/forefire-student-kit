"""
Step 03: run ForeFire for one case with a constant prescribed wind.

What it does:
  1. converts the config's wind (speed + direction FROM) into u/v (wind.py)
  2. converts the ignition (lat/lon, local x/y, or a starting perimeter
     polygon) to local meters (geo.py)
     and warns if the fire could reach the downwind domain edge
  3. writes cases/<case_name>/run_request.json and launches worker.py in a
     NEW OS process with a hard timeout (docs/06_known_issues.md, issues 3 + 5)
  4. reads the perimeter files back and writes run_summary.json with
     per-step burned area and spread distance, plus output/perimeters.geojson
     (all perimeters, correctly projected lon/lat, for GIS use)

Status values in run_summary.json:
  CLEAN               every requested output step finished
  FAILED@t=...(NaN)   front hit the domain edge / became invalid at that time
  FAILED@t=...(EMPTY) front collapsed to zero nodes at that time
  TIMEOUT             worker hung and was killed; steps already on disk are kept
  CRASHED(signal N)   ForeFire itself crashed (e.g. a segmentation fault while
                      merging fronts, docs/06_known_issues.md issue 8); steps
                      already on disk are kept. A tiny change to a numerical
                      parameter (e.g. perimeterResolution 10 -> 11) usually avoids it.
"""
import json
import math
import subprocess
import sys
import time
import warnings

import numpy as np

from . import config as cfgmod
from . import geo
from .wind import mean_uv, speed_dir_to_uv, uv_to_speed_dir


def output_times_s(cfg):
    step = int(cfg["run"]["output_interval_min"] * 60)
    n = int(round(cfg["run"]["duration_hr"] * 3600 / step))
    return [step * i for i in range(1, n + 1)]


def read_perimeter(path, domain):
    """Return the perimeter as an (n, 2) array of LOCAL meters, or None if the
    file is empty/invalid. ForeFire writes lon/lat; we invert its linear map.
    Only the first polygon ring is used (one connected fire)."""
    raw = path.read_text()
    if "nan" in raw.lower():
        return None
    d = json.loads(raw)
    if not d["features"]:
        return None
    ring = np.array(d["features"][0]["geometry"]["coordinates"][0][0])[:, :2]
    x, y = geo.forefire_lonlat_to_local(domain, ring[:, 0], ring[:, 1])
    return np.column_stack([x, y])


def polygon_area_m2(xy):
    """Shoelace formula."""
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def step_metrics(xy, ign_x, ign_y, u, v):
    """Burned area (ha), farthest perimeter point from ignition (km), and
    head-fire run = farthest advance in the downwind direction (km)."""
    dx, dy = xy[:, 0] - ign_x, xy[:, 1] - ign_y
    speed = math.hypot(u, v)
    head = float(np.max((dx * u + dy * v) / speed)) if speed > 0 else float("nan")
    return {
        "area_ha": polygon_area_m2(xy) / 1e4,
        "max_dist_km": float(np.max(np.hypot(dx, dy))) / 1000,
        "head_run_km": head / 1000,
    }


def true_lonlat_feature(xy, domain, properties):
    """GeoJSON polygon of a local-meter perimeter in TRUE lon/lat (through the
    raster's map projection). ForeFire's own GeoJSON uses a linear lon/lat
    stretch that is off by up to a few hundred meters (docs/07_outputs.md)."""
    lon, lat = geo.local_to_lonlat(domain, xy[:, 0], xy[:, 1])
    ring = [[round(float(a), 6), round(float(b), 6)] for a, b in zip(lon, lat)]
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    return {"type": "Feature", "properties": properties,
            "geometry": {"type": "Polygon", "coordinates": [ring]}}


def write_gis_geojson(path, features):
    """All perimeters in one GIS-ready file (QGIS, ArcGIS, geopandas...)."""
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}))


def run_case(cfg):
    case = cfgmod.case_dir(cfg)
    if not (case / "data.nc").exists():
        raise FileNotFoundError(f"{case}/data.nc not found -- run `ffkit-build` first")
    domain = geo.load_domain(case / "domain.json")

    schedule = cfg["wind"].get("schedule")
    if schedule:
        # The schedule itself is in data.nc (case_builder). Here: the time-mean
        # wind, used as "downwind" for head-run distance and the edge warning.
        u, v = mean_uv(schedule, cfg["run"]["duration_hr"] * 3600)
        speed, direction = uv_to_speed_dir(u, v)
        top_speed = max(e["speed_ms"] for e in schedule)
    else:
        speed, direction = cfg["wind"]["speed_ms"], cfg["wind"]["direction_deg"]
        u, v = speed_dir_to_uv(speed, direction)
        top_speed = speed
    perimeter = None
    if "perimeter" in cfg["ignition"]:
        perimeter = geo.resolve_perimeter(cfg, domain)
        # Distances are measured from the most downwind point of the start.
        ign_x, ign_y = (float(c) for c in geo.downwind_point(perimeter, u, v))
        ign_lon, ign_lat = geo.local_to_lonlat(domain, ign_x, ign_y)
    else:
        ign_x, ign_y, ign_lon, ign_lat = geo.resolve_ignition(cfg, domain)
    scale = top_speed / speed if speed > 0 else 1.0
    msg = geo.edge_clearance_warning(domain, ign_x, ign_y, u * scale, v * scale,
                                     cfg["run"]["duration_hr"])
    if msg:
        warnings.warn(msg)

    times = output_times_s(cfg)
    out_dir = case / "output"
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("perimeter_t*.geojson"):
        old.unlink()

    request = {
        "wind_u": u, "wind_v": v,
        "ign_x": ign_x, "ign_y": ign_y,
        "perimeter_xy": perimeter.tolist() if perimeter is not None else None,
        "start_time_utc": cfg["run"]["start_time_utc"],
        "output_times_s": times,
        "forefire": cfg["forefire"],
    }
    (case / "run_request.json").write_text(json.dumps(request, indent=2))

    wind_txt = (f"wind schedule ({len(schedule)} entries; mean {speed:.2f} m/s from {direction:.0f} deg)"
                if schedule else f"wind {speed:g} m/s from {direction:g} deg")
    print(f"running {cfg['case_name']}: {wind_txt} "
          f"(u={u:.3f}, v={v:.3f}), ignition lon={ign_lon:.5f} lat={ign_lat:.5f} "
          f"(local x={ign_x:.0f} m, y={ign_y:.0f} m), {cfg['run']['duration_hr']:g} h")
    if perimeter is not None:
        print(f"  starting from perimeter {cfg['ignition']['perimeter']}: {len(perimeter)} nodes, "
              f"{polygon_area_m2(perimeter) / 1e4:.0f} ha; distances measured from its most "
              "downwind point (above)")
    timeout = cfg["run"]["timeout_s"]
    t_start = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-m", "ffkit.worker", str(case)],
                              cwd=case, capture_output=True, text=True, timeout=timeout)
        if proc.returncode < 0:
            # Killed by a signal: ForeFire itself crashed (issue 8). Keep what was saved.
            tail = [ln for ln in proc.stdout.splitlines() if not ln.startswith("Skipping")][-3:]
            print(f"ForeFire crashed (signal {-proc.returncode}); last output:\n  " + "\n  ".join(tail))
            result = {"status": f"CRASHED(signal {-proc.returncode})",
                      "wall_clock_s": time.perf_counter() - t_start}
        elif proc.returncode != 0:
            raise RuntimeError(f"ForeFire worker failed (exit code {proc.returncode}):\n"
                               f"{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
        else:
            result = json.loads([ln for ln in proc.stdout.splitlines() if ln.startswith("{")][-1])
    except subprocess.TimeoutExpired:
        result = {"status": "TIMEOUT", "wall_clock_s": float(timeout)}

    steps, features = [], []
    for t in times:
        path = out_dir / f"perimeter_t{t:05d}.geojson"
        if not path.exists():
            break
        xy = read_perimeter(path, domain)
        if xy is None:
            break
        metrics = {"t_s": t, **step_metrics(xy, ign_x, ign_y, u, v)}
        if perimeter is not None:
            metrics["area_growth_ha"] = metrics["area_ha"] - polygon_area_m2(perimeter) / 1e4
        steps.append(metrics)
        features.append(true_lonlat_feature(xy, domain, metrics))
    write_gis_geojson(out_dir / "perimeters.geojson", features)

    summary = {
        "case_name": cfg["case_name"],
        "status": result["status"],
        "wall_clock_s": result["wall_clock_s"],
        "wind": {"speed_ms": speed, "direction_deg": direction, "u_ms": u, "v_ms": v,
                 **({"schedule": schedule, "note": "speed/direction/u/v are time means"}
                    if schedule else {})},
        "ignition": {"lon": ign_lon, "lat": ign_lat, "x_m": ign_x, "y_m": ign_y},
        "start_perimeter": None if perimeter is None else {
            "file": cfg["ignition"]["perimeter"],
            "area_ha": polygon_area_m2(perimeter) / 1e4,
            "n_nodes": len(perimeter)},
        "dead_fuel_moisture": cfg["fuel"].get("dead_fuel_moisture"),
        "nonburnable_fill": cfg["fuel"].get("nonburnable_fill"),
        "spread_factors": cfg["fuel"].get("spread_factors"),
        "forefire": cfg["forefire"],
        "steps": steps,
    }
    (case / "run_summary.json").write_text(json.dumps(summary, indent=2))

    print(f"status: {summary['status']}   wall clock: {summary['wall_clock_s']:.1f} s")
    print(f"{'time':>8} {'area (ha)':>11} {'head run (km)':>14}")
    for s in steps:
        print(f"{s['t_s'] / 3600:7.2f}h {s['area_ha']:11.1f} {s['head_run_km']:14.2f}")
    print(f"wrote {case / 'run_summary.json'}")
    return summary

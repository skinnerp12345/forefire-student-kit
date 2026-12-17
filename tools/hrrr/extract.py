"""Vertical wind profiles at points from HRRR native-level subsets.
Writes native-level rows (real model data) to a CSV."""
import csv, math, sys, glob, os
import numpy as np, eccodes
RAW, OUT = sys.argv[1], sys.argv[2]
POINTS = {"DFW": (32.90, -97.03), "Ross_fire": (32.76, -98.34)}
def messages(path):
    with open(path, "rb") as f:
        while True:
            h = eccodes.codes_grib_new_from_file(f)
            if h is None: break
            yield h
rows = []; grid = None
for path in sorted(glob.glob(f"{RAW}/hrrr_*z_subset.grib2")):
    hh = os.path.basename(path)[5:7]
    fields = {}
    for h in messages(path):
        name = eccodes.codes_get(h, "shortName"); lev = eccodes.codes_get(h, "typeOfLevel"); k = eccodes.codes_get(h, "level")
        if grid is None:
            lats = eccodes.codes_get_array(h, "latitudes"); lons = eccodes.codes_get_array(h, "longitudes")
            ni, nj = eccodes.codes_get(h, "Nx"), eccodes.codes_get(h, "Ny")
            lov = eccodes.codes_get(h, "LoVInDegrees"); latin1 = eccodes.codes_get(h, "Latin1InDegrees")
            grid = {}
            for p, (la, lo) in POINTS.items():
                lo360 = lo % 360
                i = int(np.argmin((lats - la) ** 2 + ((lons - lo360) * math.cos(math.radians(la))) ** 2))
                grid[p] = (i, float(lats[i]), float(lons[i]) - 360)
            print("grid", ni, "x", nj, "LoV", lov, "Latin1", latin1, {p: (round(g[1], 4), round(g[2], 4)) for p, g in grid.items()})
        rel = eccodes.codes_get(h, "uvRelativeToGrid") if name in ("u", "v", "10u", "10v") else None
        vals = eccodes.codes_get_values(h)
        fields[(name, lev, k)] = ({p: float(vals[g[0]]) for p, g in grid.items()}, rel)
        eccodes.codes_release(h)
    cone = math.sin(math.radians(latin1))
    for p, g in grid.items():
        zsfc = fields[("orog", "surface", 0)][0][p] if ("orog", "surface", 0) in fields else fields[("h", "surface", 0)][0][p]
        alpha = math.radians(cone * ((g[2] % 360) - lov))     # grid-relative -> earth-relative rotation
        def earth(u, v, rel):
            if not rel: return u, v
            return math.cos(alpha) * u + math.sin(alpha) * v, -math.sin(alpha) * u + math.cos(alpha) * v
        levels = [("10 m", 10.0, *earth(fields[("10u", "heightAboveGround", 10)][0][p], fields[("10v", "heightAboveGround", 10)][0][p], fields[("10u", "heightAboveGround", 10)][1]))]
        for k in range(1, 26):
            z = fields[("gh", "hybrid", k)][0][p] - zsfc
            u, v = earth(fields[("u", "hybrid", k)][0][p], fields[("v", "hybrid", k)][0][p], fields[("u", "hybrid", k)][1])
            levels.append((f"native level {k}", z, u, v))
        for lab, z, u, v in levels:
            sp = math.hypot(u, v); d = (270 - math.degrees(math.atan2(v, u))) % 360
            rows.append({"point": p, "grid_lat": round(g[1], 4), "grid_lon": round(g[2], 4), "time_utc": f"2026-08-25T{hh}:00Z",
                         "level": lab, "height_m_agl": round(z, 1), "speed_ms": round(sp, 2), "speed_kt": round(sp * 1.943844, 1),
                         "direction_deg": round(d, 1), "u_ms": round(u, 2), "v_ms": round(v, 2)})
with open(OUT, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print("rows", len(rows))

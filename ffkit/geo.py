"""
Geometry helpers: domain extent, ignition placement, and coordinate
conversions between the three frames used in this kit.

Three coordinate frames (see docs/02_concepts.md, "Coordinate frames"):

1. Projected (e.g. UTM, meters) -- the LANDFIRE GeoTIFF's native CRS.
2. LOCAL domain frame (meters) -- what ForeFire actually computes in.
   Origin (0, 0) is the south-west corner of the raster:
       x_local = x_projected - left,   y_local = y_projected - bottom
3. Geographic lon/lat (WGS84) -- what ForeFire writes in its GeoJSON output.
   ForeFire converts local -> lon/lat with a simple LINEAR map over the
   BBoxWSEN box stored in data.nc (FireDomain / DataBroker.cpp):
       lon = W + x * (E - W) / Lx,   lat = S + y * (N - S) / Ly
   so to turn ForeFire's output back into local meters we use the exact
   inverse of THAT map (`forefire_lonlat_to_local`), not pyproj.
   The linear map is NOT a true projection: over the 25 km example domain
   it is off by 105 m (median) and up to 371 m (worst corner). Use
   `local_to_lonlat` when you need real-world positions.
"""
import json
import math
from pathlib import Path

import pyproj
import rasterio

# Empirical upper bound on fire spread in this setup: across 22 reference
# runs (10-m wind 8.3-13.8 m/s, mostly GR2 grass, 3 % dead fuel moisture) the
# farthest perimeter point moved at most 0.403 km/h per m/s of wind. This is
# the observed maximum, not a guaranteed bound (heavier fuels or drier fuel
# can exceed it). It is only used to WARN about domain edges (issue 4).
SPREAD_KMH_PER_MS = 0.40


def read_domain(tif_path):
    """Return a dict describing the raster domain: CRS, projected bounds,
    size Lx/Ly (m), and the WGS84 BBoxWSEN used by ForeFire."""
    with rasterio.open(tif_path) as src:
        left, bottom, right, top = src.bounds
        crs = src.crs
        res = src.res
        shape = (src.height, src.width)
    to_ll = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    W, S = to_ll.transform(left, bottom)   # SW corner
    E, N = to_ll.transform(right, top)     # NE corner
    return {
        "tif": str(tif_path),
        "crs_wkt": crs.to_wkt(),
        "left": left, "bottom": bottom, "right": right, "top": top,
        "Lx": float(right - left), "Ly": float(top - bottom),
        "res_m": [float(res[0]), float(res[1])],
        "shape": list(shape),
        "bbox_wsen": [W, S, E, N],
    }


def save_domain(domain, path):
    Path(path).write_text(json.dumps(domain, indent=2))


def load_domain(path):
    return json.loads(Path(path).read_text())


def lonlat_to_local(domain, lon, lat):
    """True projection: lon/lat -> local domain meters (via the raster CRS)."""
    to_proj = pyproj.Transformer.from_crs("EPSG:4326", domain["crs_wkt"], always_xy=True)
    x, y = to_proj.transform(lon, lat)
    return x - domain["left"], y - domain["bottom"]


def local_to_lonlat(domain, x, y):
    """True projection: local domain meters -> lon/lat."""
    to_ll = pyproj.Transformer.from_crs(domain["crs_wkt"], "EPSG:4326", always_xy=True)
    return to_ll.transform(x + domain["left"], y + domain["bottom"])


def forefire_lonlat_to_local(domain, lon, lat):
    """Invert ForeFire's own LINEAR local->lon/lat map (works on arrays).
    Use this on ForeFire GeoJSON output so perimeters land exactly where
    ForeFire computed them in the local frame."""
    W, S, E, N = domain["bbox_wsen"]
    x = (lon - W) / (E - W) * domain["Lx"]
    y = (lat - S) / (N - S) * domain["Ly"]
    return x, y


def resolve_ignition(cfg, domain):
    """Return the ignition as (x_local_m, y_local_m, lon, lat).
    Raises ValueError if the point is outside the domain."""
    ign = cfg["ignition"]
    if "lat" in ign:
        lon, lat = float(ign["lon"]), float(ign["lat"])
        x, y = lonlat_to_local(domain, lon, lat)
    else:
        x, y = float(ign["x_m"]), float(ign["y_m"])
        lon, lat = local_to_lonlat(domain, x, y)
    if not (0 < x < domain["Lx"] and 0 < y < domain["Ly"]):
        raise ValueError(
            f"ignition ({x:.0f} m, {y:.0f} m) is outside the domain "
            f"(0..{domain['Lx']:.0f} m, 0..{domain['Ly']:.0f} m)")
    return x, y, lon, lat


def downwind_clearance_m(domain, x, y, u, v):
    """Distance (m) from (x, y) to the domain edge, travelling in the direction
    the wind blows TOWARD. Returns (distance_m, edge_name). With zero wind,
    returns the distance to the nearest edge."""
    edges = {"west": x, "east": domain["Lx"] - x, "south": y, "north": domain["Ly"] - y}
    speed = math.hypot(u, v)
    if speed == 0:
        name = min(edges, key=edges.get)
        return edges[name], name
    dx, dy = u / speed, v / speed
    candidates = []
    if dx > 0:
        candidates.append((edges["east"] / dx, "east"))
    if dx < 0:
        candidates.append((edges["west"] / -dx, "west"))
    if dy > 0:
        candidates.append((edges["north"] / dy, "north"))
    if dy < 0:
        candidates.append((edges["south"] / -dy, "south"))
    return min(candidates)


def edge_clearance_warning(domain, x, y, u, v, duration_hr):
    """Return a warning string if the fire could plausibly reach the
    downwind domain edge within the run (docs/06_known_issues.md, issue 4),
    else None."""
    dist_m, edge = downwind_clearance_m(domain, x, y, u, v)
    reach_km = SPREAD_KMH_PER_MS * math.hypot(u, v) * duration_hr
    if dist_m / 1000 < reach_km:
        return (f"ignition is {dist_m / 1000:.1f} km from the {edge} (downwind) edge, but the "
                f"fire may travel up to ~{reach_km:.1f} km in {duration_hr:g} h at this wind. If the "
                "front reaches the edge, ForeFire produces NaN and the run fails. Consider moving "
                "the ignition upwind, shortening the run, or using a bigger domain.")
    return None

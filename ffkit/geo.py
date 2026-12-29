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

import numpy as np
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


def read_perimeter_lonlat(path):
    """Outer ring of the ONE polygon in a GeoJSON file (FeatureCollection,
    Feature or bare geometry; Polygon or single-part MultiPolygon), as
    (lon, lat) arrays without the closing point."""
    gj = json.loads(Path(path).read_text())
    if gj.get("type") == "FeatureCollection":
        geoms = [f["geometry"] for f in gj["features"]]
    elif gj.get("type") == "Feature":
        geoms = [gj["geometry"]]
    else:
        geoms = [gj]
    polys = []
    for g in geoms:
        if g["type"] == "Polygon":
            polys.append(g["coordinates"])
        elif g["type"] == "MultiPolygon":
            polys.extend(g["coordinates"])
    if len(polys) != 1:
        raise ValueError(f"{path}: expected exactly one polygon, found {len(polys)}. "
                         "A starting perimeter must be one connected fire.")
    ring = np.array(polys[0][0], dtype=float)[:, :2]   # outer ring; holes are ignored
    if np.allclose(ring[0], ring[-1]):
        ring = ring[:-1]
    if len(ring) < 3:
        raise ValueError(f"{path}: the polygon needs at least 3 distinct points")
    return ring[:, 0], ring[:, 1]


def signed_area_m2(xy):
    """Shoelace area; > 0 for a counter-clockwise ring (x east, y north)."""
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def resample_ring(xy, spacing_m):
    """Evenly spaced points (about spacing_m apart) along a closed ring."""
    closed = np.vstack([xy, xy[:1]])
    seg = np.hypot(*np.diff(closed, axis=0).T)
    s = np.concatenate([[0], np.cumsum(seg)])
    n = max(8, int(round(s[-1] / spacing_m)))
    t = np.arange(n) * s[-1] / n
    return np.column_stack([np.interp(t, s, closed[:, 0]), np.interp(t, s, closed[:, 1])])


def resolve_perimeter(cfg, domain):
    """Starting fire front for `ignition.perimeter`, as an (n, 2) array of
    LOCAL meters: evenly spaced (2 x perimeterResolution, as in ForeFire's own
    examples), CLOCKWISE, not closed. ForeFire needs clockwise order: a
    counter-clockwise front spreads inward and collapses (tested on the
    bundled example). Raises ValueError if any point is outside the domain."""
    lon, lat = read_perimeter_lonlat(cfg["ignition"]["perimeter"])
    x, y = lonlat_to_local(domain, lon, lat)
    xy = np.column_stack([x, y])
    outside = ~((xy[:, 0] > 0) & (xy[:, 0] < domain["Lx"]) & (xy[:, 1] > 0) & (xy[:, 1] < domain["Ly"]))
    if outside.any():
        dist = np.maximum.reduce([-xy[:, 0], xy[:, 0] - domain["Lx"], -xy[:, 1], xy[:, 1] - domain["Ly"]])
        raise ValueError(
            f"{outside.sum()} of {len(xy)} perimeter points are outside the LANDFIRE domain "
            f"(up to {dist.max() / 1000:.1f} km). Use a LANDFIRE area that contains the whole "
            "perimeter.")
    if signed_area_m2(xy) > 0:
        xy = xy[::-1]
    return resample_ring(xy, 2 * float(cfg["forefire"]["perimeterResolution"]))


def downwind_point(xy, u, v):
    """The point of a perimeter farthest downwind (the centroid of its
    vertices if there is no wind). Used as the reference for head-run
    distance and the domain-edge warning."""
    speed = math.hypot(u, v)
    if speed == 0:
        return xy.mean(axis=0)
    return xy[np.argmax(xy[:, 0] * u + xy[:, 1] * v)]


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
